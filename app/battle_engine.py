"""Battle data loading, asset validation, and battle engine module (DES-005, DES-006, DES-007, DES-008)."""

from __future__ import annotations

import copy
import json
import math
import random
from pathlib import Path
from typing import Any

from app.models import (
    ALL_DODGE_POSES,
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

REQUIRED_BGM_FILES: tuple[str, ...] = (
    "BGM_Title.mp3",
    "BGM_Battle_Easy.mp3",
    "BGM_Battle_Normal.mp3",
    "BGM_Battle_Hard.mp3",
    "BGM_Boss_Easy.mp3",
    "BGM_Boss_Normal.mp3",
    "BGM_Boss_Hard.mp3",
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

    REQUIRED_BGM_FILES: tuple[str, ...] = REQUIRED_BGM_FILES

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
        """Validate all required JSON, template, image, SE, and BGM assets and return their paths."""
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
        for bgm_name in self.REQUIRED_BGM_FILES:
            asset_paths.append(self.data_dir / "bgm" / bgm_name)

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
PLAYER_BASE_SPD = 25

FAST_SIGN_BONUS_HP_RECOVERY = 1
FAST_SIGN_BONUS_MP_RECOVERY = 2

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

DODGE_TIME_LIMIT_SECONDS = 5.0
ENEMY_CHARGE_MULTIPLIER = 2.3
DEMON_KING_MAX_SUMMON_ALIVE_ENEMIES = 3
DEMON_KING_TRIPLE_SKILL_NAME = "終末世界、独り。"
DEMON_KING_TRIPLE_HITS = 3
SIREN_HEAL_AMOUNT = 20

_NON_ATTACK_ENEMY_SKILLS: frozenset[str] = frozenset(
    {
        "守りがため",
        "力だめ",
        "力の歌",
        "守りの歌",
        "風の歌",
        "祝福の歌",
        "魔族召喚",
        "無の境地",
    }
)
_DEBUFF_STATUS_POOL: tuple[StatusType, ...] = (
    StatusType.ATK_DOWN,
    StatusType.DEF_DOWN,
    StatusType.SPD_DOWN,
    StatusType.POISON,
)
_BUFF_STATUS_TYPES: frozenset[StatusType] = frozenset(
    {
        StatusType.ATK_UP,
        StatusType.DEF_UP,
        StatusType.SPD_UP,
    }
)
_DEMON_KING_SUMMON_HIGH: tuple[str, ...] = (
    "slime_01",
    "ghost_02",
    "mummy_03",
    "zombie_04",
)
_DEMON_KING_SUMMON_MID: tuple[str, ...] = (
    "yukionna_08",
    "goblin_09",
    "siren_11",
    "skeleton_10",
)
_DEMON_KING_SUMMON_LOW: tuple[str, ...] = (
    "reaper_12",
    "dracula_13",
    "medusa_14",
)

_PLAYER_SKILL_SPECS: dict[SkillId, dict[str, Any]] = {
    SkillId.ITTO_RYODAN: {
        "name": "一刀両断",
        "mp_cost": 0,
        "power_rate": 1.0,
        "acc": 1.0,
    },
    SkillId.SEIKEN_ZUKI: {
        "name": "正拳突き",
        "mp_cost": 0,
        "power_rate": 1.4,
        "acc": 0.75,
    },
    SkillId.MAGIC_SHOT: {
        "name": "マジックショット",
        "mp_cost": 15,
        "power_rate": 0.8,
        "acc": 1.1,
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
    """Manages battle initialization, target control, player/enemy turns, and dodge resolution (DES-006, DES-007, DES-008)."""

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
        self._enemy_turn_queue: list[str] | None = None
        self._pending_enemy_action: dict[str, Any] | None = None
        self._summon_counter: int = 0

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
        self._enemy_turn_queue = None
        self._pending_enemy_action = None
        self._summon_counter = 0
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

        self._phase = GamePhase.PLAYER_ACTION_WAIT
        self._dodge_prompt = None
        self._enemy_turn_queue = None
        self._pending_enemy_action = None

        self._logs.extend(action_logs)
        self._sound_events = list(sound_events)
        return BattleActionResult(
            accepted=True,
            reason="ok",
            logs=list(action_logs),
            sound_events=list(sound_events),
            snapshot=self.get_snapshot(),
        )

    def complete_player_action_wait(self) -> BattleActionResult:
        """Complete the post-action wait phase and transition to LOSE, next wave/WIN, or ENEMY_TURN_PREPARE (DES-007)."""
        self._require_started()

        if self._phase != GamePhase.PLAYER_ACTION_WAIT:
            self._sound_events = []
            return BattleActionResult(
                accepted=False,
                reason="invalid_phase",
                logs=[],
                sound_events=[],
                snapshot=self.get_snapshot(),
            )

        action_logs: list[str] = []
        sound_events: list[str] = []

        if self._player.hp <= 0:
            self._phase = GamePhase.LOSE
            self._dodge_prompt = None
            self._enemy_turn_queue = None
            self._pending_enemy_action = None
            action_logs.append("主人公は倒れてしまった……敗北。")
            sound_events.append("defeat")
        elif not self._alive_enemy_indices():
            self._advance_wave_or_win(action_logs, sound_events)
        else:
            self._phase = GamePhase.ENEMY_TURN_PREPARE
            self._dodge_prompt = None
            self._enemy_turn_queue = None
            self._pending_enemy_action = None

        self._logs.extend(action_logs)
        self._sound_events = list(sound_events)
        return BattleActionResult(
            accepted=True,
            reason="ok",
            logs=list(action_logs),
            sound_events=list(sound_events),
            snapshot=self.get_snapshot(),
        )

    def _find_enemy_by_instance_id(self, instance_id: str) -> EnemyState | None:
        for enemy in self._enemies:
            if enemy.instance_id == instance_id:
                return enemy
        return None

    def _pop_next_alive_queued_enemy(self) -> EnemyState | None:
        if self._enemy_turn_queue is None:
            self._enemy_turn_queue = [
                enemy.instance_id
                for enemy in self._enemies
                if self._is_enemy_alive(enemy)
            ]
        while self._enemy_turn_queue:
            instance_id = self._enemy_turn_queue.pop(0)
            enemy = self._find_enemy_by_instance_id(instance_id)
            if enemy is not None and self._is_enemy_alive(enemy):
                return enemy
        return None

    def _has_remaining_alive_queued_enemies(self) -> bool:
        if not self._enemy_turn_queue:
            return False
        while self._enemy_turn_queue:
            enemy = self._find_enemy_by_instance_id(self._enemy_turn_queue[0])
            if enemy is not None and self._is_enemy_alive(enemy):
                return True
            self._enemy_turn_queue.pop(0)
        return False

    def _select_enemy_skill(self, enemy: EnemyState) -> dict[str, Any]:
        master = self._monsters[enemy.monster_id]
        skills: list[dict[str, Any]] = list(master["skills"])

        if enemy.monster_id == DEMON_KING_MONSTER_ID:
            if enemy.hp == 1:
                for skill in skills:
                    if skill["name"] == DEMON_KING_TRIPLE_SKILL_NAME:
                        return skill
            eligible = [
                skill
                for skill in skills
                if skill["name"] != DEMON_KING_TRIPLE_SKILL_NAME
                and not (
                    skill["name"] == "魔族召喚"
                    and len(self._alive_enemy_indices())
                    >= DEMON_KING_MAX_SUMMON_ALIVE_ENEMIES
                )
            ]
        else:
            eligible = skills

        total_weight = sum(float(skill["rate"]) for skill in eligible)
        if total_weight <= 0.0:
            return eligible[0]

        roll = self._rng.random() * total_weight
        cumulative = 0.0
        for skill in eligible:
            cumulative += float(skill["rate"])
            if roll < cumulative:
                return skill
        return eligible[-1]

    @staticmethod
    def _status_label(status_type: StatusType) -> str:
        labels = {
            StatusType.ATK_UP: "ATKアップ",
            StatusType.DEF_UP: "DEFアップ",
            StatusType.SPD_UP: "SPDアップ",
            StatusType.ATK_DOWN: "ATKダウン",
            StatusType.DEF_DOWN: "DEFダウン",
            StatusType.SPD_DOWN: "SPDダウン",
            StatusType.POISON: "毒",
        }
        return labels[status_type]

    @staticmethod
    def _decrement_statuses(statuses: list[StatusEffect]) -> list[StatusEffect]:
        updated: list[StatusEffect] = []
        for status in statuses:
            next_turns = status.remaining_turns - 1
            if next_turns > 0:
                updated.append(
                    StatusEffect(
                        status_type=status.status_type,
                        remaining_turns=next_turns,
                    )
                )
        return updated

    def _advance_wave_or_win(
        self,
        logs: list[str],
        sound_events: list[str],
    ) -> None:
        self._dodge_prompt = None
        self._enemy_turn_queue = None
        self._pending_enemy_action = None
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
            logs.append(f"Wave {self._wave_index}/{self._total_waves} 開始！")
        else:
            self._phase = GamePhase.WIN
            logs.append("すべての敵を倒した！ 勝利！")
            sound_events.append("victory")

    def _apply_enemy_poison_damage(
        self,
        enemy: EnemyState,
        logs: list[str],
        sound_events: list[str],
    ) -> None:
        if not self._is_enemy_alive(enemy):
            return
        has_poison = any(s.status_type == StatusType.POISON for s in enemy.statuses)
        if not has_poison:
            return

        poison_damage = max(1, math.floor(enemy.max_hp * POISON_MAX_HP_RATIO))
        if (
            enemy.monster_id == DEMON_KING_MONSTER_ID
            and not enemy.endure_used
            and enemy.hp > 1
            and enemy.hp - poison_damage <= 0
        ):
            enemy.hp = 1
            enemy.endure_used = True
            enemy.alive = True
            logs.append(f"{enemy.name}は毒により{poison_damage}のダメージを受けた！")
            logs.append(f"{enemy.name}はHP1で耐えた！")
        else:
            enemy.hp = max(0, enemy.hp - poison_damage)
            logs.append(f"{enemy.name}は毒により{poison_damage}のダメージを受けた！")
            if enemy.hp == 0:
                enemy.alive = False
                logs.append(f"{enemy.name}は倒れた！")
        sound_events.append("damage")

    def _finish_enemy_round(
        self,
        logs: list[str],
        sound_events: list[str],
    ) -> None:
        self._player.statuses = self._decrement_statuses(self._player.statuses)
        for enemy in self._enemies:
            if self._is_enemy_alive(enemy):
                enemy.statuses = self._decrement_statuses(enemy.statuses)

        self._enemy_turn_queue = None
        self._pending_enemy_action = None
        self._dodge_prompt = None

        if not self._alive_enemy_indices():
            self._advance_wave_or_win(logs, sound_events)
        else:
            self._sync_target_to_alive()
            self._player.mp = min(
                self._player.max_mp,
                self._player.mp + PLAYER_TURN_START_MP_RECOVERY,
            )
            self._phase = GamePhase.PLAYER_TURN

    def _complete_enemy_actor_turn(
        self,
        actor: EnemyState,
        logs: list[str],
        sound_events: list[str],
    ) -> None:
        self._sync_target_to_alive()
        self._apply_enemy_poison_damage(actor, logs, sound_events)
        self._sync_target_to_alive()

        if self._player.hp <= 0:
            self._phase = GamePhase.LOSE
            self._dodge_prompt = None
            self._pending_enemy_action = None
            self._enemy_turn_queue = None
            logs.append("主人公は倒れてしまった……敗北。")
            sound_events.append("defeat")
            return

        if self._has_remaining_alive_queued_enemies():
            self._phase = GamePhase.ENEMY_TURN_PREPARE
            return

        self._finish_enemy_round(logs, sound_events)

    def _execute_non_attack_enemy_skill(
        self,
        actor: EnemyState,
        skill: dict[str, Any],
        logs: list[str],
        sound_events: list[str],
    ) -> None:
        skill_name = str(skill["name"])

        if skill_name == "守りがため":
            turns = 3 if actor.monster_id == "golem_07" else 2
            actor.statuses.append(StatusEffect(StatusType.DEF_UP, turns))
            logs.append(f"{actor.name}に{turns}ターンの間DEFアップを付与した！")
            sound_events.append("buff")

        elif skill_name == "力だめ":
            actor.is_charged = True
            logs.append(f"{actor.name}は力をためた！ 次の攻撃威力が2.3倍になる！")
            sound_events.append("buff")

        elif skill_name in ("力の歌", "守りの歌", "風の歌"):
            status_map = {
                "力の歌": StatusType.ATK_UP,
                "守りの歌": StatusType.DEF_UP,
                "風の歌": StatusType.SPD_UP,
            }
            status_type = status_map[skill_name]
            for enemy in self._enemies:
                if self._is_enemy_alive(enemy):
                    enemy.statuses.append(StatusEffect(status_type, 2))
            logs.append(
                f"敵全体に2ターンの間{self._status_label(status_type)}を付与した！"
            )
            sound_events.append("buff")

        elif skill_name == "祝福の歌":
            for enemy in self._enemies:
                if self._is_enemy_alive(enemy):
                    enemy.hp = min(enemy.max_hp, enemy.hp + SIREN_HEAL_AMOUNT)
            logs.append(f"敵全体のHPが{SIREN_HEAL_AMOUNT}回復した！")
            sound_events.append("heal")

        elif skill_name == "魔族召喚":
            if actor.hp * 100 >= actor.max_hp * 40:
                pool = _DEMON_KING_SUMMON_HIGH
            elif actor.hp * 100 >= actor.max_hp * 10:
                pool = _DEMON_KING_SUMMON_MID
            else:
                pool = _DEMON_KING_SUMMON_LOW

            summoned_id = self._rng.choice(pool)
            master = self._monsters[summoned_id]
            self._summon_counter += 1
            summoned = EnemyState(
                instance_id=f"w{self._wave_index}_s{self._summon_counter}_{summoned_id}",
                monster_id=summoned_id,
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
            self._enemies.append(summoned)
            logs.append(f"{actor.name}は{summoned.name}を召喚した！")
            sound_events.append("skill")

        elif skill_name == "無の境地":
            self._player.statuses = [
                s
                for s in self._player.statuses
                if s.status_type not in _BUFF_STATUS_TYPES
            ]
            logs.append("主人公の能力アップ効果がすべて解除された！")
            sound_events.append("skill")

    def _apply_psycho_impulse_splash(
        self,
        actor: EnemyState,
        charge_mult: float,
        logs: list[str],
    ) -> None:
        alive_enemies = [
            self._enemies[idx] for idx in self._alive_enemy_indices()
        ]
        if not alive_enemies:
            return
        target = self._rng.choice(alive_enemies)
        actor_atk = self._effective_stat(
            actor.atk,
            actor.statuses,
            StatusType.ATK_UP,
            StatusType.ATK_DOWN,
        )
        target_def = self._effective_stat(
            target.def_,
            target.statuses,
            StatusType.DEF_UP,
            StatusType.DEF_DOWN,
        )
        damage = self.calculate_damage(actor_atk * 1.5 * charge_mult, target_def)
        logs.append(f"サイコの衝動の余波が{target.name}に襲いかかる！")
        self._apply_damage_to_enemy(target, damage, logs)

    def _create_dodge_prompt(
        self,
        actor: EnemyState,
        skill_name: str,
        *,
        hit_index: int = 1,
        total_hits: int = 1,
    ) -> DodgePrompt:
        target_pose = self._rng.choice(ALL_DODGE_POSES)
        return DodgePrompt(
            enemy_instance_id=actor.instance_id,
            enemy_name=actor.name,
            skill_name=skill_name,
            target_pose=target_pose,
            time_limit_seconds=DODGE_TIME_LIMIT_SECONDS,
            remaining_seconds=DODGE_TIME_LIMIT_SECONDS,
            hit_index=hit_index,
            total_hits=total_hits,
        )

    def _apply_fast_sign_bonus(self, logs: list[str]) -> None:
        prev_hp = self._player.hp
        prev_mp = self._player.mp
        self._player.hp = min(
            self._player.max_hp,
            self._player.hp + FAST_SIGN_BONUS_HP_RECOVERY,
        )
        self._player.mp = min(
            self._player.max_mp,
            self._player.mp + FAST_SIGN_BONUS_MP_RECOVERY,
        )
        hp_gain = self._player.hp - prev_hp
        mp_gain = self._player.mp - prev_mp
        logs.append(f"Fast Sign Bonus！ HPが{hp_gain}、MPが{mp_gain}回復した！")

    def prepare_next_enemy_action(self) -> BattleActionResult:
        """Select and announce the next alive enemy's action during ENEMY_TURN_PREPARE (DES-008)."""
        self._require_started()

        if self._phase != GamePhase.ENEMY_TURN_PREPARE:
            self._sound_events = []
            return BattleActionResult(
                accepted=False,
                reason="invalid_phase",
                logs=[],
                sound_events=[],
                snapshot=self.get_snapshot(),
            )

        action_logs: list[str] = []
        sound_events: list[str] = []

        actor = self._pop_next_alive_queued_enemy()
        if actor is None:
            self._finish_enemy_round(action_logs, sound_events)
            self._logs.extend(action_logs)
            self._sound_events = list(sound_events)
            return BattleActionResult(
                accepted=True,
                reason="ok",
                logs=list(action_logs),
                sound_events=list(sound_events),
                snapshot=self.get_snapshot(),
            )

        skill = self._select_enemy_skill(actor)
        skill_name = str(skill["name"])

        if skill_name in _NON_ATTACK_ENEMY_SKILLS:
            self._dodge_prompt = None
            self._pending_enemy_action = {
                "actor_instance_id": actor.instance_id,
                "skill": copy.deepcopy(skill),
                "is_non_attack": True,
            }
            self._phase = GamePhase.ENEMY_ACTION_WAIT
            action_logs.append(f"{actor.name}の{skill_name}！")
        else:
            total_hits = (
                DEMON_KING_TRIPLE_HITS
                if skill_name == DEMON_KING_TRIPLE_SKILL_NAME
                else 1
            )
            charge_mult = (
                ENEMY_CHARGE_MULTIPLIER if actor.is_charged else 1.0
            )
            self._pending_enemy_action = {
                "actor_instance_id": actor.instance_id,
                "skill": copy.deepcopy(skill),
                "hit_index": 1,
                "total_hits": total_hits,
                "charge_mult": charge_mult,
                "is_non_attack": False,
            }
            self._dodge_prompt = None
            self._phase = GamePhase.ENEMY_ATTACK_ANNOUNCE
            action_logs.append(f"{actor.name}の{skill_name}！ ポーズをとって回避せよ！")

        self._logs.extend(action_logs)
        self._sound_events = list(sound_events)
        return BattleActionResult(
            accepted=True,
            reason="ok",
            logs=list(action_logs),
            sound_events=list(sound_events),
            snapshot=self.get_snapshot(),
        )

    def begin_enemy_dodge(self) -> BattleActionResult:
        """Start the 5.0-second dodge prompt after the attack announcement wait (DES-008)."""
        self._require_started()

        if (
            self._phase != GamePhase.ENEMY_ATTACK_ANNOUNCE
            or self._pending_enemy_action is None
            or bool(self._pending_enemy_action.get("is_non_attack", False))
        ):
            self._sound_events = []
            return BattleActionResult(
                accepted=False,
                reason="invalid_phase",
                logs=[],
                sound_events=[],
                snapshot=self.get_snapshot(),
            )

        pending = self._pending_enemy_action
        actor = self._find_enemy_by_instance_id(str(pending["actor_instance_id"]))
        if actor is None:
            self._pending_enemy_action = None
            self._dodge_prompt = None
            self._sound_events = []
            return BattleActionResult(
                accepted=False,
                reason="invalid_phase",
                logs=[],
                sound_events=[],
                snapshot=self.get_snapshot(),
            )

        skill_name = str(pending["skill"]["name"])
        hit_index = int(pending["hit_index"])
        total_hits = int(pending["total_hits"])

        self._dodge_prompt = self._create_dodge_prompt(
            actor,
            skill_name,
            hit_index=hit_index,
            total_hits=total_hits,
        )
        self._phase = GamePhase.ENEMY_DODGE
        self._sound_events = []
        return BattleActionResult(
            accepted=True,
            reason="ok",
            logs=[],
            sound_events=[],
            snapshot=self.get_snapshot(),
        )

    def resolve_enemy_non_attack_action(self) -> BattleActionResult:
        """Apply the announced non-attack enemy skill's effect, SE, and post-action progression (DES-008)."""
        self._require_started()

        if (
            self._phase != GamePhase.ENEMY_ACTION_WAIT
            or self._pending_enemy_action is None
            or not bool(self._pending_enemy_action.get("is_non_attack", False))
        ):
            self._sound_events = []
            return BattleActionResult(
                accepted=False,
                reason="invalid_phase",
                logs=[],
                sound_events=[],
                snapshot=self.get_snapshot(),
            )

        pending = self._pending_enemy_action
        actor = self._find_enemy_by_instance_id(str(pending["actor_instance_id"]))
        if actor is None:
            self._pending_enemy_action = None
            self._dodge_prompt = None
            self._sound_events = []
            return BattleActionResult(
                accepted=False,
                reason="invalid_phase",
                logs=[],
                sound_events=[],
                snapshot=self.get_snapshot(),
            )

        skill: dict[str, Any] = pending["skill"]
        self._pending_enemy_action = None
        self._dodge_prompt = None

        action_logs: list[str] = []
        sound_events: list[str] = []

        self._execute_non_attack_enemy_skill(actor, skill, action_logs, sound_events)
        self._complete_enemy_actor_turn(actor, action_logs, sound_events)

        self._logs.extend(action_logs)
        self._sound_events = list(sound_events)
        return BattleActionResult(
            accepted=True,
            reason="ok",
            logs=list(action_logs),
            sound_events=list(sound_events),
            snapshot=self.get_snapshot(),
        )

    def resolve_enemy_dodge(
        self,
        is_dodged: bool,
        fast_dodge: bool = False,
    ) -> BattleActionResult:
        """Resolve the current enemy attack's dodge outcome during ENEMY_DODGE (DES-008)."""
        self._require_started()

        if (
            self._phase != GamePhase.ENEMY_DODGE
            or self._pending_enemy_action is None
            or self._dodge_prompt is None
            or bool(self._pending_enemy_action.get("is_non_attack", False))
        ):
            self._sound_events = []
            return BattleActionResult(
                accepted=False,
                reason="invalid_phase",
                logs=[],
                sound_events=[],
                snapshot=self.get_snapshot(),
            )

        pending = self._pending_enemy_action
        actor = self._find_enemy_by_instance_id(str(pending["actor_instance_id"]))
        if actor is None:
            self._pending_enemy_action = None
            self._dodge_prompt = None
            self._sound_events = []
            return BattleActionResult(
                accepted=False,
                reason="invalid_phase",
                logs=[],
                sound_events=[],
                snapshot=self.get_snapshot(),
            )

        skill: dict[str, Any] = pending["skill"]
        skill_name = str(skill["name"])
        hit_index = int(pending["hit_index"])
        total_hits = int(pending["total_hits"])
        charge_mult = float(pending["charge_mult"])
        actor.is_charged = False

        action_logs: list[str] = []
        sound_events: list[str] = []

        actor_atk = self._effective_stat(
            actor.atk,
            actor.statuses,
            StatusType.ATK_UP,
            StatusType.ATK_DOWN,
        )
        player_def = self._effective_stat(
            self._player.def_,
            self._player.statuses,
            StatusType.DEF_UP,
            StatusType.DEF_DOWN,
        )

        # Handle Demon King's 3-hit combo skill "終末世界、独り。"
        if skill_name == DEMON_KING_TRIPLE_SKILL_NAME:
            if is_dodged:
                action_logs.append(
                    f"主人公は{actor.name}の{skill_name}（{hit_index}/{total_hits}撃目）を回避した！"
                )
                sound_events.append("dodge_success")
                if fast_dodge:
                    self._apply_fast_sign_bonus(action_logs)
            else:
                power = actor_atk * float(skill["powerRate"]) * charge_mult
                damage = self.calculate_damage(power, player_def)
                self._player.hp = max(0, self._player.hp - damage)
                action_logs.append(
                    f"{actor.name}の{skill_name}（{hit_index}/{total_hits}撃目）！ 主人公は{damage}のダメージを受けた！"
                )
                sound_events.append("damage")

            if self._player.hp <= 0:
                self._phase = GamePhase.LOSE
                self._dodge_prompt = None
                self._pending_enemy_action = None
                self._enemy_turn_queue = None
                action_logs.append("主人公は倒れてしまった……敗北。")
                sound_events.append("defeat")
            elif hit_index < total_hits:
                next_hit = hit_index + 1
                pending["hit_index"] = next_hit
                self._dodge_prompt = self._create_dodge_prompt(
                    actor,
                    skill_name,
                    hit_index=next_hit,
                    total_hits=total_hits,
                )
                self._phase = GamePhase.ENEMY_DODGE
            else:
                # Survived all 3 hits -> aftermath hits all other alive enemies
                aftermath_power = actor_atk * float(skill["powerRate"]) * charge_mult
                for other in self._enemies:
                    if other.instance_id != actor.instance_id and self._is_enemy_alive(other):
                        other_def = self._effective_stat(
                            other.def_,
                            other.statuses,
                            StatusType.DEF_UP,
                            StatusType.DEF_DOWN,
                        )
                        aftermath_dmg = self.calculate_damage(aftermath_power, other_def)
                        self._apply_damage_to_enemy(other, aftermath_dmg, action_logs)
                action_logs.append("魔王を倒せ")
                self._pending_enemy_action = None
                self._dodge_prompt = None
                self._complete_enemy_actor_turn(actor, action_logs, sound_events)

            self._logs.extend(action_logs)
            self._sound_events = list(sound_events)
            return BattleActionResult(
                accepted=True,
                reason="ok",
                logs=list(action_logs),
                sound_events=list(sound_events),
                snapshot=self.get_snapshot(),
            )

        # Standard single-hit enemy attack skills
        if is_dodged:
            action_logs.append(f"主人公は{actor.name}の{skill_name}を回避した！")
            sound_events.append("dodge_success")
            if fast_dodge:
                self._apply_fast_sign_bonus(action_logs)

            if actor.monster_id == "zombie_04" and skill_name == "ゾンビウイルス":
                if self._rng.random() < 0.5:
                    actor.statuses.append(StatusEffect(StatusType.POISON, 3))
                    action_logs.append(f"{actor.name}は誤って毒状態になった！")

            elif actor.monster_id == "medusa_14" and skill_name == "蛇の目":
                actor_def = self._effective_stat(
                    actor.def_,
                    actor.statuses,
                    StatusType.DEF_UP,
                    StatusType.DEF_DOWN,
                )
                self_power = actor_atk * float(skill["powerRate"]) * charge_mult
                self_dmg = self.calculate_damage(self_power, actor_def)
                action_logs.append(f"{skill_name}が跳ね返り、{actor.name}自身に当たった！")
                self._apply_damage_to_enemy(actor, self_dmg, action_logs)
                sound_events.append("damage")

            elif actor.monster_id == "madman_06" and skill_name == "サイコの衝動":
                self._apply_psycho_impulse_splash(actor, charge_mult, action_logs)

        else:
            if actor.monster_id == "skeleton_10" and skill_name == "一閃":
                power_rate = self._rng.uniform(0.8, 1.2)
            else:
                power_rate = float(skill["powerRate"])

            if power_rate > 0.0:
                damage = self.calculate_damage(
                    actor_atk * power_rate * charge_mult,
                    player_def,
                )
                self._player.hp = max(0, self._player.hp - damage)
                action_logs.append(
                    f"{actor.name}の{skill_name}が命中！ 主人公は{damage}のダメージを受けた！"
                )
                sound_events.append("damage")
            else:
                damage = 0
                action_logs.append(f"{actor.name}の{skill_name}が命中！")
                sound_events.append("damage")

            # On-hit special effects
            if actor.monster_id == "mummy_03" and skill_name == "ベタベタ包帯":
                self._player.statuses.append(StatusEffect(StatusType.SPD_DOWN, 3))
                action_logs.append("主人公に3ターンの間SPDダウンを付与された！")

            elif actor.monster_id == "zombie_04" and skill_name == "ゾンビウイルス":
                self._player.statuses.append(StatusEffect(StatusType.POISON, 3))
                action_logs.append("主人公は3ターンの間毒状態になった！")

            elif actor.monster_id == "madman_06" and skill_name == "サイコの衝動":
                self._apply_psycho_impulse_splash(actor, charge_mult, action_logs)

            elif actor.monster_id == "yukionna_08" and skill_name == "大吹雪":
                if self._rng.random() < 0.5:
                    self._player.statuses.append(StatusEffect(StatusType.ATK_DOWN, 2))
                    action_logs.append("主人公に2ターンの間ATKダウンを付与された！")
                if self._rng.random() < 0.5:
                    self._player.statuses.append(StatusEffect(StatusType.DEF_DOWN, 2))
                    action_logs.append("主人公に2ターンの間DEFダウンを付与された！")

            elif actor.monster_id == "siren_11" and skill_name == "呪いの歌":
                chosen = self._rng.choice(_DEBUFF_STATUS_POOL)
                self._player.statuses.append(StatusEffect(chosen, 3))
                action_logs.append(
                    f"主人公に3ターンの間{self._status_label(chosen)}を付与された！"
                )

            elif skill_name == "呪い" and actor.monster_id in (
                "reaper_12",
                "dracula_13",
            ):
                chosen_pair = self._rng.sample(_DEBUFF_STATUS_POOL, 2)
                for status_type in chosen_pair:
                    self._player.statuses.append(StatusEffect(status_type, 3))
                    action_logs.append(
                        f"主人公に3ターンの間{self._status_label(status_type)}を付与された！"
                    )

            elif actor.monster_id == "dracula_13" and skill_name == "吸血":
                heal_amount = math.ceil(damage / 2)
                prev_hp = actor.hp
                actor.hp = min(actor.max_hp, actor.hp + heal_amount)
                healed = actor.hp - prev_hp
                action_logs.append(f"{actor.name}はHPを{healed}回復した！")
                sound_events.append("heal")

            elif actor.monster_id == "dread_angel_15" and skill_name == "祝福の旋律":
                actor.hp = actor.max_hp
                action_logs.append(f"{actor.name}はHPを全回復した！")
                sound_events.append("heal")

            elif actor.monster_id == "salvation_demon_16" and skill_name == "呪詛の囁き":
                actor.statuses.append(StatusEffect(StatusType.DEF_UP, 5))
                self._player.statuses.append(StatusEffect(StatusType.POISON, 3))
                action_logs.append(
                    f"{actor.name}に5ターンの間DEFアップが付与され、主人公は3ターンの間毒状態になった！"
                )

            elif actor.monster_id == DEMON_KING_MONSTER_ID and skill_name == "真暗の創始":
                guaranteed = self._rng.choice(_DEBUFF_STATUS_POOL)
                applied: list[StatusType] = [guaranteed]
                for candidate in _DEBUFF_STATUS_POOL:
                    if candidate != guaranteed and self._rng.random() < 0.8:
                        applied.append(candidate)
                for status_type in applied:
                    self._player.statuses.append(StatusEffect(status_type, 3))
                    action_logs.append(
                        f"主人公に3ターンの間{self._status_label(status_type)}を付与された！"
                    )

        self._pending_enemy_action = None
        self._dodge_prompt = None
        self._complete_enemy_actor_turn(actor, action_logs, sound_events)

        self._logs.extend(action_logs)
        self._sound_events = list(sound_events)
        return BattleActionResult(
            accepted=True,
            reason="ok",
            logs=list(action_logs),
            sound_events=list(sound_events),
            snapshot=self.get_snapshot(),
        )
