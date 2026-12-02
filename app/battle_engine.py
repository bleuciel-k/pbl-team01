"""Battle data loading, asset validation, and battle engine module (DES-005, DES-006, DES-007)."""

from __future__ import annotations

import copy
import json
import math
import random
from pathlib import Path
from typing import Any

from app.models import (
    SKILL_POSE_MAP,
    AssetLoadError,
    BattleActionResult,
    BattleSnapshot,
    Difficulty,
    DodgePrompt,
    EnemyState,
    GamePhase,
    PlayerState,
    PoseId,
    SkillId,
    StatusEffect,
    StatusType,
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

MAX_DAMAGE = 99
CRITICAL_MULTIPLIER = 3.0
MAGIC_SHOT_CRIT_RATE = 0.10
PLAYER_CHARGE_MULTIPLIER = 1.8
STATUS_UP_MULTIPLIER = 1.5
STATUS_DOWN_MULTIPLIER = 0.7
POISON_MAX_HP_RATIO = 0.15
LOVE_AND_PEACE_HEAL_AMOUNT = 15
GUARD_FORM_TURNS = 2
CHARGE_POWER_MP_RECOVERY = 10
DEMON_KING_MONSTER_ID = "demon_king_17"

_PLAYER_SKILL_SPECS: dict[SkillId, dict[str, Any]] = {
    SkillId.ITTO_RYODAN: {
        "name": "一刀両断",
        "mp_cost": 0,
        "power_rate": 1.0,
        "acc": 0.9,
    },
    SkillId.SEIKEN_ZUKI: {
        "name": "正拳突き",
        "mp_cost": 0,
        "power_rate": 1.4,
        "acc": 0.5,
    },
    SkillId.MAGIC_SHOT: {
        "name": "マジックショット",
        "mp_cost": 15,
        "power_rate": 0.8,
        "acc": 0.9,
    },
    SkillId.LOVE_AND_PEACE: {
        "name": "ラブアンドピース",
        "mp_cost": 30,
    },
    SkillId.GUARD_FORM: {
        "name": "ガードフォーム",
        "mp_cost": 10,
    },
    SkillId.CHARGE_POWER: {
        "name": "力だめ",
        "mp_cost": 0,
    },
    SkillId.HERO_SMASH: {
        "name": "必殺技 ヒーロースマッシュ",
        "mp_cost": 90,
        "main_power_rate": 3.0,
        "splash_power_rate": 0.7,
    },
}


class BattleEngine:
    """Manages battle initialization, target control, and player turn actions (DES-006, DES-007)."""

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

    @staticmethod
    def calculate_damage(
        power: float,
        target_def: float,
        is_critical: bool = False,
    ) -> int:
        """Calculate damage using min(99, floor(a^2 / (a + DEF))) with 3x power on critical."""
        a = float(power) * (CRITICAL_MULTIPLIER if is_critical else 1.0)
        if a <= 0.0:
            return 0
        effective_def = max(0.0, float(target_def))
        denom = a + effective_def
        if denom <= 0.0:
            return 0
        raw_damage = math.floor((a * a) / denom)
        return min(MAX_DAMAGE, max(0, raw_damage))

    @staticmethod
    def calculate_hit_rate(
        acc: float,
        attacker_spd: float,
        target_spd: float,
    ) -> float:
        """Calculate player attack hit rate min(1.0, ACC * SPD / (SPD + EnemySPD))."""
        if acc <= 0.0 or attacker_spd <= 0.0:
            return 0.0
        effective_target_spd = max(0.0, float(target_spd))
        denom = float(attacker_spd) + effective_target_spd
        if denom <= 0.0:
            return 0.0
        rate = float(acc) * float(attacker_spd) / denom
        return min(1.0, max(0.0, rate))

    @staticmethod
    def _effective_stat(
        base: int,
        statuses: list[StatusEffect],
        up_type: StatusType,
        down_type: StatusType,
    ) -> float:
        value = float(base)
        for status in statuses:
            if status.status_type == up_type:
                value *= STATUS_UP_MULTIPLIER
            elif status.status_type == down_type:
                value *= STATUS_DOWN_MULTIPLIER
        return value

    def _resolve_target_index(self) -> int | None:
        alive_indices = self._alive_enemy_indices()
        if not alive_indices:
            return None
        if self._selected_target_index in alive_indices:
            return self._selected_target_index
        self._selected_target_index = alive_indices[0]
        return self._selected_target_index

    def _sync_target_to_alive(self) -> None:
        alive_indices = self._alive_enemy_indices()
        if alive_indices and self._selected_target_index not in alive_indices:
            self._selected_target_index = alive_indices[0]

    def _apply_damage_to_enemy(
        self,
        enemy: EnemyState,
        damage: int,
        logs: list[str],
        *,
        is_critical: bool = False,
    ) -> None:
        crit_prefix = "クリティカル！ " if is_critical else ""
        if (
            enemy.monster_id == DEMON_KING_MONSTER_ID
            and not enemy.endure_used
            and enemy.hp > 1
            and enemy.hp - damage <= 0
        ):
            enemy.hp = 1
            enemy.endure_used = True
            enemy.alive = True
            logs.append(f"{crit_prefix}{enemy.name}に{damage}のダメージ！")
            logs.append(f"{enemy.name}はHP1で耐えた！")
            return

        enemy.hp = max(0, enemy.hp - damage)
        logs.append(f"{crit_prefix}{enemy.name}に{damage}のダメージ！")
        if enemy.hp == 0:
            enemy.alive = False
            logs.append(f"{enemy.name}を倒した！")

    def _apply_player_poison_damage(
        self,
        logs: list[str],
        sound_events: list[str],
    ) -> None:
        has_poison = any(
            s.status_type == StatusType.POISON for s in self._player.statuses
        )
        if not has_poison:
            return
        poison_damage = max(1, math.floor(self._player.max_hp * POISON_MAX_HP_RATIO))
        self._player.hp = max(0, self._player.hp - poison_damage)
        logs.append(f"主人公は毒により{poison_damage}のダメージを受けた！")
        sound_events.append("damage")

    def execute_player_pose(self, pose_id: PoseId) -> BattleActionResult:
        """Execute a confirmed player hand pose during PLAYER_TURN (DES-007)."""
        self._require_started()

        if self._phase != GamePhase.PLAYER_TURN:
            self._sound_events = []
            return BattleActionResult(
                accepted=False,
                reason="invalid_phase",
                logs=[],
                sound_events=[],
                snapshot=self.get_snapshot(),
            )

        if not isinstance(pose_id, PoseId) or pose_id not in SKILL_POSE_MAP:
            self._sound_events = []
            return BattleActionResult(
                accepted=False,
                reason="not_skill_pose",
                logs=[],
                sound_events=[],
                snapshot=self.get_snapshot(),
            )

        skill_id = SKILL_POSE_MAP[pose_id]
        spec = _PLAYER_SKILL_SPECS[skill_id]
        mp_cost = int(spec["mp_cost"])

        if self._player.mp < mp_cost:
            msg = f"MPが足りません（{spec['name']}にはMP {mp_cost} が必要です）。"
            self._logs.append(msg)
            self._sound_events = []
            return BattleActionResult(
                accepted=False,
                reason="insufficient_mp",
                logs=[msg],
                sound_events=[],
                snapshot=self.get_snapshot(),
            )

        self._player.mp -= mp_cost
        action_logs: list[str] = [f"主人公の{spec['name']}！"]
        sound_events: list[str] = []

        if skill_id in (
            SkillId.ITTO_RYODAN,
            SkillId.SEIKEN_ZUKI,
            SkillId.MAGIC_SHOT,
            SkillId.HERO_SMASH,
        ):
            charge_mult = (
                PLAYER_CHARGE_MULTIPLIER if self._player.is_charged else 1.0
            )
            self._player.is_charged = False

            player_atk = self._effective_stat(
                self._player.atk,
                self._player.statuses,
                StatusType.ATK_UP,
                StatusType.ATK_DOWN,
            )
            player_spd = self._effective_stat(
                self._player.spd,
                self._player.statuses,
                StatusType.SPD_UP,
                StatusType.SPD_DOWN,
            )

            if skill_id in (SkillId.ITTO_RYODAN, SkillId.SEIKEN_ZUKI):
                sound_events.append("attack")
                target_idx = self._resolve_target_index()
                if target_idx is not None:
                    target = self._enemies[target_idx]
                    enemy_spd = self._effective_stat(
                        target.spd,
                        target.statuses,
                        StatusType.SPD_UP,
                        StatusType.SPD_DOWN,
                    )
                    hit_rate = self.calculate_hit_rate(
                        float(spec["acc"]), player_spd, enemy_spd
                    )
                    if self._rng.random() < hit_rate:
                        enemy_def = self._effective_stat(
                            target.def_,
                            target.statuses,
                            StatusType.DEF_UP,
                            StatusType.DEF_DOWN,
                        )
                        power = player_atk * float(spec["power_rate"]) * charge_mult
                        damage = self.calculate_damage(power, enemy_def)
                        self._apply_damage_to_enemy(target, damage, action_logs)
                    else:
                        action_logs.append(f"{target.name}への攻撃は外れた！")

            elif skill_id == SkillId.MAGIC_SHOT:
                sound_events.append("skill")
                for idx in self._alive_enemy_indices():
                    target = self._enemies[idx]
                    enemy_spd = self._effective_stat(
                        target.spd,
                        target.statuses,
                        StatusType.SPD_UP,
                        StatusType.SPD_DOWN,
                    )
                    hit_rate = self.calculate_hit_rate(
                        float(spec["acc"]), player_spd, enemy_spd
                    )
                    if self._rng.random() < hit_rate:
                        is_critical = self._rng.random() < MAGIC_SHOT_CRIT_RATE
                        enemy_def = self._effective_stat(
                            target.def_,
                            target.statuses,
                            StatusType.DEF_UP,
                            StatusType.DEF_DOWN,
                        )
                        power = player_atk * float(spec["power_rate"]) * charge_mult
                        damage = self.calculate_damage(
                            power, enemy_def, is_critical=is_critical
                        )
                        self._apply_damage_to_enemy(
                            target, damage, action_logs, is_critical=is_critical
                        )
                    else:
                        action_logs.append(f"{target.name}への攻撃は外れた！")

            elif skill_id == SkillId.HERO_SMASH:
                sound_events.append("skill")
                main_idx = self._resolve_target_index()
                for idx in self._alive_enemy_indices():
                    target = self._enemies[idx]
                    enemy_def = self._effective_stat(
                        target.def_,
                        target.statuses,
                        StatusType.DEF_UP,
                        StatusType.DEF_DOWN,
                    )
                    rate = (
                        float(spec["main_power_rate"])
                        if idx == main_idx
                        else float(spec["splash_power_rate"])
                    )
                    power = player_atk * rate * charge_mult
                    damage = self.calculate_damage(power, enemy_def)
                    self._apply_damage_to_enemy(target, damage, action_logs)

        elif skill_id == SkillId.LOVE_AND_PEACE:
            sound_events.append("heal")
            prev_hp = self._player.hp
            self._player.hp = min(
                self._player.max_hp, self._player.hp + LOVE_AND_PEACE_HEAL_AMOUNT
            )
            healed = self._player.hp - prev_hp
            had_poison = any(
                s.status_type == StatusType.POISON for s in self._player.statuses
            )
            self._player.statuses = [
                s for s in self._player.statuses if s.status_type != StatusType.POISON
            ]
            if had_poison:
                action_logs.append(f"HPが{healed}回復し、毒が解除された！")
            else:
                action_logs.append(f"HPが{healed}回復した！")

        elif skill_id == SkillId.GUARD_FORM:
            sound_events.append("buff")
            self._player.statuses.append(
                StatusEffect(
                    status_type=StatusType.DEF_UP,
                    remaining_turns=GUARD_FORM_TURNS,
                )
            )
            action_logs.append(
                f"主人公に{GUARD_FORM_TURNS}ターンの間DEFアップを付与した！"
            )

        elif skill_id == SkillId.CHARGE_POWER:
            sound_events.append("buff")
            self._player.is_charged = True
            prev_mp = self._player.mp
            self._player.mp = min(
                self._player.max_mp, self._player.mp + CHARGE_POWER_MP_RECOVERY
            )
            recovered = self._player.mp - prev_mp
            action_logs.append(
                f"力をためた！ 次の攻撃威力が1.8倍になり、MPが{recovered}回復した！"
            )

        self._sync_target_to_alive()
        self._apply_player_poison_damage(action_logs, sound_events)

        if self._player.hp <= 0:
            self._phase = GamePhase.LOSE
            self._dodge_prompt = None
            action_logs.append("主人公は倒れてしまった……敗北。")
            sound_events.append("defeat")
        elif not self._alive_enemy_indices():
            if self._wave_index < self._total_waves:
                self._wave_index += 1
                self._enemies = self._spawn_wave(
                    self._selected_pattern[self._wave_index - 1],
                    wave_index=self._wave_index,
                )
                alive_indices = self._alive_enemy_indices()
                self._selected_target_index = alive_indices[0] if alive_indices else 0
                self._player.mp = min(
                    self._player.max_mp,
                    self._player.mp + PLAYER_TURN_START_MP_RECOVERY,
                )
                self._phase = GamePhase.PLAYER_TURN
                self._dodge_prompt = None
                action_logs.append(f"Wave {self._wave_index}/{self._total_waves} 開始！")
            else:
                self._phase = GamePhase.WIN
                self._dodge_prompt = None
                action_logs.append("すべての敵を倒した！ 勝利！")
                sound_events.append("victory")
        else:
            self._phase = GamePhase.ENEMY_TURN_PREPARE
            self._dodge_prompt = None

        self._logs.extend(action_logs)
        self._sound_events = list(sound_events)
        return BattleActionResult(
            accepted=True,
            reason="ok",
            logs=list(action_logs),
            sound_events=list(sound_events),
            snapshot=self.get_snapshot(),
        )
