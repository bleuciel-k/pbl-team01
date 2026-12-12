"""Shared data types, enums, constants, and exceptions (DES-001)."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any

import numpy as np


class PoseId(str, Enum):
    """Supported hand pose identifiers."""

    PEACE = "peace"
    PUNCH = "punch"
    GUN = "gun"
    HEART = "heart"
    GUARD = "guard"
    PHONE = "phone"
    SMASH = "smash"
    GOOD = "good"
    OK = "ok"
    POINT = "point"


class Difficulty(str, Enum):
    """Game difficulty levels."""

    EASY = "easy"
    NORMAL = "normal"
    HARD = "hard"


class SkillId(str, Enum):
    """Player skill identifiers."""

    ITTO_RYODAN = "itto_ryodan"
    SEIKEN_ZUKI = "seiken_zuki"
    MAGIC_SHOT = "magic_shot"
    LOVE_AND_PEACE = "love_and_peace"
    GUARD_FORM = "guard_form"
    CHARGE_POWER = "charge_power"
    HERO_SMASH = "hero_smash"


class StatusType(str, Enum):
    """Status buff/debuff/ailment identifiers."""

    ATK_UP = "atk_up"
    DEF_UP = "def_up"
    SPD_UP = "spd_up"
    ATK_DOWN = "atk_down"
    DEF_DOWN = "def_down"
    SPD_DOWN = "spd_down"
    POISON = "poison"


class GamePhase(str, Enum):
    """Battle phase identifiers."""

    PLAYER_TURN = "player_turn"
    PLAYER_ACTION_WAIT = "player_action_wait"
    ENEMY_TURN_PREPARE = "enemy_turn_prepare"
    ENEMY_ATTACK_ANNOUNCE = "enemy_attack_announce"
    ENEMY_DODGE = "enemy_dodge"
    ENEMY_ACTION_WAIT = "enemy_action_wait"
    WIN = "win"
    LOSE = "lose"


class ScreenState(str, Enum):
    """Top-level UI screen state identifiers."""

    STARTUP_ERROR = "startup_error"
    TITLE = "title"
    TITLE_HELP = "title_help"
    TITLE_SETTINGS = "title_settings"
    BATTLE = "battle"
    BATTLE_HELP = "battle_help"
    BATTLE_SETTINGS = "battle_settings"
    BATTLE_CAMERA_ERROR = "battle_camera_error"
    RESULT_WIN = "result_win"
    RESULT_LOSE = "result_lose"


SKILL_POSE_MAP: dict[PoseId, SkillId] = {
    PoseId.PEACE: SkillId.ITTO_RYODAN,
    PoseId.PUNCH: SkillId.SEIKEN_ZUKI,
    PoseId.GUN: SkillId.MAGIC_SHOT,
    PoseId.HEART: SkillId.LOVE_AND_PEACE,
    PoseId.GUARD: SkillId.GUARD_FORM,
    PoseId.PHONE: SkillId.CHARGE_POWER,
    PoseId.SMASH: SkillId.HERO_SMASH,
}

ALL_DODGE_POSES: tuple[PoseId, ...] = (
    PoseId.PEACE,
    PoseId.PUNCH,
    PoseId.GUN,
    PoseId.HEART,
    PoseId.GUARD,
    PoseId.PHONE,
    PoseId.SMASH,
    PoseId.GOOD,
    PoseId.OK,
    PoseId.POINT,
)


class AppError(Exception):
    """Base exception for application-defined errors."""


class AssetLoadError(AppError):
    """Raised when required assets or template data cannot be loaded."""


class CameraError(AppError):
    """Raised when camera initialization or frame capture fails."""


class InvalidCommandError(AppError):
    """Raised when an invalid command is issued."""


@dataclass(frozen=True)
class PoseResult:
    """Result of single-frame hand pose classification."""

    pose_id: PoseId | None
    similarity: float
    hand_detected: bool
    landmarks: np.ndarray | None


@dataclass(frozen=True)
class HoldState:
    """State of continuous pose hold tracking."""

    current_pose: PoseId | None
    elapsed_seconds: float
    required_seconds: float = 2.5
    confirmed_pose: PoseId | None = None


@dataclass
class StatusEffect:
    """Active status effect with remaining turn count."""

    status_type: StatusType
    remaining_turns: int

    def __post_init__(self) -> None:
        if self.remaining_turns < 0:
            raise ValueError("remaining_turns must be >= 0")

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable dictionary representation."""
        return {
            "status_type": self.status_type.value,
            "remaining_turns": self.remaining_turns,
        }


@dataclass
class PlayerState:
    """Current player combat status."""

    hp: int = 30
    max_hp: int = 30
    mp: int = 0
    max_mp: int = 100
    atk: int = 15
    def_: int = 5
    spd: int = 25
    statuses: list[StatusEffect] = field(default_factory=list)
    is_charged: bool = False

    def __post_init__(self) -> None:
        if self.hp < 0:
            raise ValueError("hp must be >= 0")
        if self.mp < 0:
            raise ValueError("mp must be >= 0")

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable dictionary representation."""
        return {
            "hp": self.hp,
            "max_hp": self.max_hp,
            "mp": self.mp,
            "max_mp": self.max_mp,
            "atk": self.atk,
            "def": self.def_,
            "spd": self.spd,
            "statuses": [s.to_dict() for s in self.statuses],
            "is_charged": self.is_charged,
        }


@dataclass
class EnemyState:
    """Current enemy instance combat status."""

    instance_id: str
    monster_id: str
    name: str
    image_path: str
    hp: int
    max_hp: int
    atk: int
    def_: int
    spd: int
    statuses: list[StatusEffect] = field(default_factory=list)
    is_charged: bool = False
    endure_used: bool = False
    alive: bool = True

    def __post_init__(self) -> None:
        if self.hp < 0:
            raise ValueError("hp must be >= 0")

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable dictionary representation."""
        return {
            "instance_id": self.instance_id,
            "monster_id": self.monster_id,
            "name": self.name,
            "image_path": self.image_path,
            "hp": self.hp,
            "max_hp": self.max_hp,
            "atk": self.atk,
            "def": self.def_,
            "spd": self.spd,
            "statuses": [s.to_dict() for s in self.statuses],
            "is_charged": self.is_charged,
            "endure_used": self.endure_used,
            "alive": self.alive,
        }


@dataclass
class DodgePrompt:
    """Prompt state for dodging an incoming enemy attack."""

    enemy_instance_id: str
    enemy_name: str
    skill_name: str
    target_pose: PoseId
    time_limit_seconds: float = 5.0
    remaining_seconds: float = 5.0
    hit_index: int = 1
    total_hits: int = 1

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable dictionary representation."""
        return {
            "enemy_instance_id": self.enemy_instance_id,
            "enemy_name": self.enemy_name,
            "skill_name": self.skill_name,
            "target_pose": self.target_pose.value,
            "time_limit_seconds": self.time_limit_seconds,
            "remaining_seconds": self.remaining_seconds,
            "hit_index": self.hit_index,
            "total_hits": self.total_hits,
        }


@dataclass
class BattleSnapshot:
    """Full battle state snapshot exposed to UI and session controller."""

    difficulty: Difficulty
    wave_index: int
    total_waves: int
    phase: GamePhase
    player: PlayerState
    enemies: list[EnemyState]
    selected_target_index: int
    dodge_prompt: DodgePrompt | None = None
    logs: list[str] = field(default_factory=list)
    sound_events: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable dictionary representation."""
        return {
            "difficulty": self.difficulty.value,
            "wave_index": self.wave_index,
            "total_waves": self.total_waves,
            "phase": self.phase.value,
            "player": self.player.to_dict(),
            "enemies": [e.to_dict() for e in self.enemies],
            "selected_target_index": self.selected_target_index,
            "dodge_prompt": (
                self.dodge_prompt.to_dict() if self.dodge_prompt is not None else None
            ),
            "logs": list(self.logs),
            "sound_events": list(self.sound_events),
        }


@dataclass
class BattleActionResult:
    """Outcome of a battle action or phase step."""

    accepted: bool
    reason: str
    logs: list[str]
    sound_events: list[str]
    snapshot: BattleSnapshot
