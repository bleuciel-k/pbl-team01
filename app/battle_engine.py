"""Battle data loading, asset validation, and battle engine module (DES-005, DES-006)."""

from __future__ import annotations

import copy
import json
import random
from pathlib import Path
from typing import Any

from app.models import (
    AssetLoadError,
    BattleSnapshot,
    Difficulty,
    DodgePrompt,
    EnemyState,
    GamePhase,
    PlayerState,
    PoseId,
)

REQUIRED_SE_FILES: tuple[str, ...] = (
    "attack.wav",
    "skill.wav",
    "heal.wav",
    "buff.wav",
    "dodge_success.wav",
    "damage.wav",
    "victory.wav",
    "defeat.wav",
    "select.wav",
)

EXPECTED_WAVES_PER_PATTERN = 3

_REQUIRED_MONSTER_FIELDS: tuple[str, ...] = (
    "id",
    "name",
    "hp",
    "maxHp",
    "atk",
    "def",
    "spd",
    "skills",
    "image",
)


def _is_int(value: Any) -> bool:
    """Return True if value is an int and not a bool."""
    return isinstance(value, int) and not isinstance(value, bool)


def _is_number(value: Any) -> bool:
    """Return True if value is an int or float and not a bool."""
    return isinstance(value, (int, float)) and not isinstance(value, bool)


class BattleDataLoader:
    """Loads enemy/pattern data and validates required game assets (DES-005)."""

    def __init__(self, data_dir: Path) -> None:
        self.data_dir: Path = Path(data_dir)

    @property
    def _enemy_assets_dir(self) -> Path:
        return self.data_dir / "enemy" / "assets"

    @property
    def _monsters_path(self) -> Path:
        return self._enemy_assets_dir / "monsters.json"

    @property
    def _patterns_path(self) -> Path:
        return self._enemy_assets_dir / "patterns.json"

    @property
    def _pose_templates_path(self) -> Path:
        return self.data_dir / "pose_templates.json"

    def _load_json(self, path: Path) -> Any:
        if not path.is_file():
            raise AssetLoadError(f"Required asset file not found: {path}")
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise AssetLoadError(f"Failed to load JSON asset {path}: {exc}") from exc

    def _check_readable_file(self, path: Path) -> None:
        if not path.is_file():
            raise AssetLoadError(f"Required asset file not found: {path}")
        try:
            with path.open("rb") as fp:
                fp.read(1)
        except OSError as exc:
            raise AssetLoadError(f"Failed to read required asset {path}: {exc}") from exc

    def load_monsters(self) -> dict[str, dict[str, Any]]:
        """Load and validate enemy master definitions keyed by monster_id."""
        path = self._monsters_path
        raw = self._load_json(path)
        if not isinstance(raw, list) or not raw:
            raise AssetLoadError(
                f"Invalid monsters schema in {path}: expected a non-empty list."
            )

        monsters: dict[str, dict[str, Any]] = {}
        for index, entry in enumerate(raw):
            if not isinstance(entry, dict):
                raise AssetLoadError(
                    f"Invalid monster entry at index {index} in {path}: expected object."
                )

            missing_keys = [k for k in _REQUIRED_MONSTER_FIELDS if k not in entry]
            if missing_keys:
                raise AssetLoadError(
                    f"Monster entry at index {index} in {path} is missing keys: {missing_keys}."
                )

            monster_id = entry["id"]
            if not isinstance(monster_id, str) or not monster_id:
                raise AssetLoadError(
                    f"Invalid monster id at index {index} in {path}."
                )
            if monster_id in monsters:
                raise AssetLoadError(
                    f"Duplicate monster id '{monster_id}' in {path}."
                )

            if not isinstance(entry["name"], str) or not entry["name"]:
                raise AssetLoadError(
                    f"Invalid monster name for '{monster_id}' in {path}."
                )
            if not isinstance(entry["image"], str) or not entry["image"]:
                raise AssetLoadError(
                    f"Invalid image path for '{monster_id}' in {path}."
                )

            if not _is_int(entry["hp"]) or entry["hp"] <= 0:
                raise AssetLoadError(
                    f"Invalid hp for '{monster_id}' in {path}."
                )
            if not _is_int(entry["maxHp"]) or entry["maxHp"] <= 0:
                raise AssetLoadError(
                    f"Invalid maxHp for '{monster_id}' in {path}."
                )
            for stat_key in ("atk", "def", "spd"):
                if not _is_int(entry[stat_key]) or entry[stat_key] < 0:
                    raise AssetLoadError(
                        f"Invalid {stat_key} for '{monster_id}' in {path}."
                    )

            skills = entry["skills"]
            if not isinstance(skills, list) or not skills:
                raise AssetLoadError(
                    f"Invalid skills list for '{monster_id}' in {path}."
                )
            for skill_index, skill in enumerate(skills):
                if (
                    not isinstance(skill, dict)
                    or not isinstance(skill.get("name"), str)
                    or not skill["name"]
                    or not _is_number(skill.get("rate"))
                    or not _is_number(skill.get("powerRate"))
                ):
                    raise AssetLoadError(
                        f"Invalid skill at index {skill_index} for '{monster_id}' in {path}."
                    )

            monsters[monster_id] = dict(entry)

        return monsters

    def load_patterns(self) -> dict[Difficulty, list[list[list[str]]]]:
        """Load and validate wave spawn patterns grouped by Difficulty."""
        monsters = self.load_monsters()
        path = self._patterns_path
        raw = self._load_json(path)
        if not isinstance(raw, dict):
            raise AssetLoadError(
                f"Invalid patterns schema in {path}: expected top-level object."
            )

        patterns: dict[Difficulty, list[list[list[str]]]] = {}
        for difficulty in Difficulty:
            entries = raw.get(difficulty.value)
            if not isinstance(entries, list) or not entries:
                raise AssetLoadError(
                    f"Missing or empty pattern list for difficulty '{difficulty.value}' in {path}."
                )

            difficulty_patterns: list[list[list[str]]] = []
            for p_index, entry in enumerate(entries):
                if not isinstance(entry, dict):
                    raise AssetLoadError(
                        f"Invalid pattern entry at {difficulty.value}[{p_index}] in {path}."
                    )
                pattern_id = entry.get("pattern_id")
                if not isinstance(pattern_id, str) or not pattern_id:
                    raise AssetLoadError(
                        f"Invalid pattern_id at {difficulty.value}[{p_index}] in {path}."
                    )

                waves = entry.get("waves")
                if (
                    not isinstance(waves, list)
                    or len(waves) != EXPECTED_WAVES_PER_PATTERN
                ):
                    raise AssetLoadError(
                        f"Pattern '{pattern_id}' in {path} must define exactly "
                        f"{EXPECTED_WAVES_PER_PATTERN} waves."
                    )

                validated_waves: list[list[str]] = []
                for w_index, wave in enumerate(waves):
                    if not isinstance(wave, list) or not wave:
                        raise AssetLoadError(
                            f"Wave {w_index + 1} in pattern '{pattern_id}' ({path}) must be non-empty."
                        )
                    validated_wave: list[str] = []
                    for monster_id in wave:
                        if not isinstance(monster_id, str) or monster_id not in monsters:
                            raise AssetLoadError(
                                f"Undefined monster_id '{monster_id}' in pattern "
                                f"'{pattern_id}' wave {w_index + 1} ({path})."
                            )
                        validated_wave.append(monster_id)
                    validated_waves.append(validated_wave)

                difficulty_patterns.append(validated_waves)

            patterns[difficulty] = difficulty_patterns

        return patterns

    def validate_required_assets(self) -> list[Path]:
        """Validate all required JSON, template, image, and SE assets and return their paths."""
        validated: list[Path] = []
        seen: set[Path] = set()

        def _record(path: Path) -> None:
            if path not in seen:
                seen.add(path)
                validated.append(path)

        monsters = self.load_monsters()
        _record(self._monsters_path)

        self.load_patterns()
        _record(self._patterns_path)

        pose_templates_payload = self._load_json(self._pose_templates_path)
        if not isinstance(pose_templates_payload, dict):
            raise AssetLoadError(
                f"Invalid pose templates schema in {self._pose_templates_path}: expected object."
            )
        _record(self._pose_templates_path)

        asset_paths: list[Path] = []
        for monster in monsters.values():
            asset_paths.append(self._enemy_assets_dir / monster["image"])
        for pose in PoseId:
            asset_paths.append(self.data_dir / "hand_sign" / f"hand_{pose.value}.jpg")
        for se_name in REQUIRED_SE_FILES:
            asset_paths.append(self.data_dir / "se" / se_name)

        missing_paths: list[Path] = []
        for asset_path in asset_paths:
            try:
                self._check_readable_file(asset_path)
            except AssetLoadError:
                missing_paths.append(asset_path)
            else:
                _record(asset_path)

        if missing_paths:
            joined = ", ".join(str(p) for p in missing_paths)
            raise AssetLoadError(f"Missing or unreadable required assets: {joined}")

        return validated


PLAYER_INITIAL_HP = 30
PLAYER_MAX_HP = 30
PLAYER_INITIAL_MP = 0
PLAYER_TURN_START_MP_RECOVERY = 10
PLAYER_MAX_MP = 100
PLAYER_BASE_ATK = 15
PLAYER_BASE_DEF = 5
PLAYER_BASE_SPD = 20


class BattleEngine:
    """Manages battle initialization, difficulty selection, and target control (DES-006)."""

    def __init__(
        self,
        monsters: dict[str, dict[str, Any]],
        patterns: dict[Difficulty, list[list[list[str]]]],
        rng: random.Random | None = None,
    ) -> None:
        self._monsters: dict[str, dict[str, Any]] = copy.deepcopy(monsters)
        self._patterns: dict[Difficulty, list[list[list[str]]]] = copy.deepcopy(patterns)
        self._rng: random.Random = rng if rng is not None else random.Random()

        self._started: bool = False
        self._difficulty: Difficulty = Difficulty.NORMAL
        self._selected_pattern: list[list[str]] = []
        self._wave_index: int = 0
        self._total_waves: int = 0
        self._phase: GamePhase = GamePhase.PLAYER_TURN
        self._player: PlayerState = PlayerState()
        self._enemies: list[EnemyState] = []
        self._selected_target_index: int = 0
        self._dodge_prompt: DodgePrompt | None = None
        self._logs: list[str] = []
        self._sound_events: list[str] = []

    def _require_started(self) -> None:
        if not self._started:
            raise RuntimeError("Battle has not been started. Call start_battle() first.")

    @staticmethod
    def _is_enemy_alive(enemy: EnemyState) -> bool:
        return enemy.alive and enemy.hp > 0

    def _alive_enemy_indices(self) -> list[int]:
        return [
            idx
            for idx, enemy in enumerate(self._enemies)
            if self._is_enemy_alive(enemy)
        ]

    def _spawn_wave(self, monster_ids: list[str], wave_index: int) -> list[EnemyState]:
        enemies: list[EnemyState] = []
        for idx, monster_id in enumerate(monster_ids):
            master = self._monsters.get(monster_id)
            if master is None:
                raise ValueError(f"Unknown monster_id in wave pattern: {monster_id!r}")
            enemies.append(
                EnemyState(
                    instance_id=f"w{wave_index}_{idx}_{monster_id}",
                    monster_id=monster_id,
                    name=master["name"],
                    image_path=master["image"],
                    hp=int(master["hp"]),
                    max_hp=int(master["maxHp"]),
                    atk=int(master["atk"]),
                    def_=int(master["def"]),
                    spd=int(master["spd"]),
                    statuses=[],
                    is_charged=False,
                    endure_used=False,
                    alive=True,
                )
            )
        return enemies

    def start_battle(self, difficulty: Difficulty = Difficulty.NORMAL) -> BattleSnapshot:
        """Initialize a new battle for the selected difficulty and spawn Wave 1."""
        if not isinstance(difficulty, Difficulty):
            raise ValueError(f"Undefined difficulty: {difficulty!r}")

        candidates = self._patterns.get(difficulty)
        if not candidates:
            raise ValueError(f"No wave patterns defined for difficulty: {difficulty!r}")

        chosen_pattern = self._rng.choice(candidates)
        self._selected_pattern = [list(wave) for wave in chosen_pattern]
        self._difficulty = difficulty
        self._wave_index = 1
        self._total_waves = len(self._selected_pattern)
        self._phase = GamePhase.PLAYER_TURN

        initial_mp = min(
            PLAYER_MAX_MP,
            PLAYER_INITIAL_MP + PLAYER_TURN_START_MP_RECOVERY,
        )
        self._player = PlayerState(
            hp=PLAYER_INITIAL_HP,
            max_hp=PLAYER_MAX_HP,
            mp=initial_mp,
            max_mp=PLAYER_MAX_MP,
            atk=PLAYER_BASE_ATK,
            def_=PLAYER_BASE_DEF,
            spd=PLAYER_BASE_SPD,
            statuses=[],
            is_charged=False,
        )
        self._enemies = self._spawn_wave(self._selected_pattern[0], wave_index=1)
        alive_indices = self._alive_enemy_indices()
        self._selected_target_index = alive_indices[0] if alive_indices else 0
        self._dodge_prompt = None
        self._logs = [f"Wave 1/{self._total_waves} 開始！"]
        self._sound_events = []
        self._started = True
        return self.get_snapshot()

    def select_target_relative(self, delta: int) -> BattleSnapshot:
        """Move target selection by delta across alive enemies only."""
        self._require_started()
        if not _is_int(delta):
            self._sound_events = []
            return self.get_snapshot()

        alive_indices = self._alive_enemy_indices()
        if not alive_indices:
            self._sound_events = []
            return self.get_snapshot()

        prev_index = self._selected_target_index
        if prev_index in alive_indices:
            pos = alive_indices.index(prev_index)
            new_pos = (pos + delta) % len(alive_indices)
            self._selected_target_index = alive_indices[new_pos]
        elif delta > 0:
            next_pos = next(
                (i for i, idx in enumerate(alive_indices) if idx > prev_index),
                0,
            )
            new_pos = (next_pos + delta - 1) % len(alive_indices)
            self._selected_target_index = alive_indices[new_pos]
        elif delta < 0:
            prev_positions = [
                i for i, idx in enumerate(alive_indices) if idx < prev_index
            ]
            start_pos = prev_positions[-1] if prev_positions else len(alive_indices) - 1
            new_pos = (start_pos + delta + 1) % len(alive_indices)
            self._selected_target_index = alive_indices[new_pos]
        else:
            self._selected_target_index = alive_indices[0]

        self._sound_events = ["select"] if self._selected_target_index != prev_index else []
        return self.get_snapshot()

    def select_target_index(self, index: int) -> BattleSnapshot:
        """Select an enemy by 0-based index if and only if that enemy is alive."""
        self._require_started()
        if (
            _is_int(index)
            and 0 <= index < len(self._enemies)
            and self._is_enemy_alive(self._enemies[index])
        ):
            prev_index = self._selected_target_index
            self._selected_target_index = index
            self._sound_events = ["select"] if index != prev_index else []
        else:
            self._sound_events = []
        return self.get_snapshot()

    def get_snapshot(self) -> BattleSnapshot:
        """Return a defensive copy of the current BattleSnapshot."""
        self._require_started()
        return BattleSnapshot(
            difficulty=self._difficulty,
            wave_index=self._wave_index,
            total_waves=self._total_waves,
            phase=self._phase,
            player=copy.deepcopy(self._player),
            enemies=copy.deepcopy(self._enemies),
            selected_target_index=self._selected_target_index,
            dodge_prompt=copy.deepcopy(self._dodge_prompt),
            logs=list(self._logs),
            sound_events=list(self._sound_events),
        )
