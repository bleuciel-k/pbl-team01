"""Tests for app.models (DES-001).

Covers REQ-001, REQ-002, REQ-004, REQ-005, REQ-006, REQ-008, REQ-009, NFR-001, NFR-002.
"""

from __future__ import annotations

import json
import unittest

import numpy as np

from app.models import (
    ALL_DODGE_POSES,
    SKILL_POSE_MAP,
    AppError,
    AssetLoadError,
    BattleActionResult,
    BattleSnapshot,
    CameraError,
    Difficulty,
    DodgePrompt,
    EnemyState,
    GamePhase,
    HoldState,
    InvalidCommandError,
    PlayerState,
    PoseId,
    PoseResult,
    ScreenState,
    SkillId,
    StatusEffect,
    StatusType,
)


class TestModelsEnumsAndConstants(unittest.TestCase):
    """Test enums and constant mappings defined in DES-001."""

    def test_REQ_005_REQ_006_pose_id_and_dodge_poses(self) -> None:
        """REQ-005, REQ-006: PoseId has all 10 poses and ALL_DODGE_POSES contains all 10."""
        expected_poses = {
            "peace",
            "punch",
            "gun",
            "heart",
            "guard",
            "phone",
            "smash",
            "good",
            "ok",
            "point",
        }
        self.assertEqual({p.value for p in PoseId}, expected_poses)
        self.assertIsInstance(ALL_DODGE_POSES, tuple)
        self.assertEqual(len(ALL_DODGE_POSES), 10)
        self.assertEqual(set(ALL_DODGE_POSES), set(PoseId))

    def test_REQ_005_skill_id_and_skill_pose_map(self) -> None:
        """REQ-005: SkillId has 7 skills and SKILL_POSE_MAP maps the 7 skill poses."""
        expected_map = {
            PoseId.PEACE: SkillId.ITTO_RYODAN,
            PoseId.PUNCH: SkillId.SEIKEN_ZUKI,
            PoseId.GUN: SkillId.MAGIC_SHOT,
            PoseId.HEART: SkillId.LOVE_AND_PEACE,
            PoseId.GUARD: SkillId.GUARD_FORM,
            PoseId.PHONE: SkillId.CHARGE_POWER,
            PoseId.SMASH: SkillId.HERO_SMASH,
        }
        self.assertEqual(len(SkillId), 7)
        self.assertEqual(SKILL_POSE_MAP, expected_map)
        for dodge_only in (PoseId.GOOD, PoseId.OK, PoseId.POINT):
            self.assertNotIn(dodge_only, SKILL_POSE_MAP)

    def test_REQ_002_difficulty_enum_values(self) -> None:
        """REQ-002: Difficulty defines easy, normal, hard as str enums."""
        self.assertEqual(Difficulty.EASY.value, "easy")
        self.assertEqual(Difficulty.NORMAL.value, "normal")
        self.assertEqual(Difficulty.HARD.value, "hard")
        self.assertIsInstance(Difficulty.NORMAL, str)

    def test_REQ_001_REQ_008_REQ_009_status_phase_screen_enums(self) -> None:
        """REQ-001, REQ-008, REQ-009: StatusType, GamePhase, ScreenState use lowercase snake_case values."""
        self.assertEqual(
            {s.value for s in StatusType},
            {"atk_up", "def_up", "spd_up", "atk_down", "def_down", "spd_down", "poison"},
        )
        self.assertEqual(
            {p.value for p in GamePhase},
            {"player_turn", "enemy_turn_prepare", "enemy_dodge", "win", "lose"},
        )
        self.assertEqual(
            {sc.value for sc in ScreenState},
            {
                "startup_error",
                "title",
                "title_help",
                "battle",
                "battle_help",
                "battle_settings",
                "battle_camera_error",
                "result_win",
                "result_lose",
            },
        )


class TestModelsDataclasses(unittest.TestCase):
    """Test dataclasses, defaults, validation, and JSON serialization."""

    def test_REQ_004_REQ_005_pose_result_and_hold_state(self) -> None:
        """REQ-004, REQ-005: PoseResult and HoldState are frozen and store recognition fields."""
        landmarks = np.zeros((21, 3), dtype=np.float32)
        pose_res = PoseResult(
            pose_id=PoseId.PEACE,
            similarity=0.95,
            hand_detected=True,
            landmarks=landmarks,
        )
        self.assertEqual(pose_res.pose_id, PoseId.PEACE)
        self.assertAlmostEqual(pose_res.similarity, 0.95)
        self.assertTrue(pose_res.hand_detected)
        self.assertEqual(pose_res.landmarks.shape, (21, 3))

        hold = HoldState(
            current_pose=PoseId.PEACE,
            elapsed_seconds=1.5,
            required_seconds=3.0,
            confirmed_pose=None,
        )
        self.assertEqual(hold.required_seconds, 3.0)
        self.assertIsNone(hold.confirmed_pose)

        with self.assertRaises(AttributeError):
            pose_res.similarity = 0.5  # type: ignore[misc]
        with self.assertRaises(AttributeError):
            hold.elapsed_seconds = 2.0  # type: ignore[misc]

    def test_REQ_005_REQ_008_player_and_enemy_state_defaults_and_validation(self) -> None:
        """REQ-005, REQ-008: PlayerState defaults match spec and negative hp/mp/turns raise ValueError."""
        player = PlayerState()
        self.assertEqual(player.hp, 30)
        self.assertEqual(player.max_hp, 30)
        self.assertEqual(player.mp, 0)
        self.assertEqual(player.max_mp, 100)
        self.assertEqual(player.atk, 15)
        self.assertEqual(player.def_, 5)
        self.assertEqual(player.spd, 20)
        self.assertEqual(player.statuses, [])
        self.assertFalse(player.is_charged)

        # Ensure default_factory creates independent lists
        other = PlayerState()
        player.statuses.append(StatusEffect(StatusType.DEF_UP, 2))
        self.assertEqual(other.statuses, [])

        with self.assertRaises(ValueError):
            PlayerState(hp=-1)
        with self.assertRaises(ValueError):
            PlayerState(mp=-1)
        with self.assertRaises(ValueError):
            StatusEffect(StatusType.POISON, -1)
        with self.assertRaises(ValueError):
            EnemyState(
                instance_id="e1",
                monster_id="slime_01",
                name="Slime",
                image_path="image/slime.png",
                hp=-1,
                max_hp=10,
                atk=5,
                def_=2,
                spd=5,
            )

    def test_REQ_004_REQ_006_REQ_008_battle_snapshot_to_dict_json_serializable(self) -> None:
        """REQ-004, REQ-006, REQ-008: BattleSnapshot.to_dict() produces JSON-serializable dict with 'def' key."""
        player = PlayerState(
            hp=25,
            mp=20,
            statuses=[StatusEffect(StatusType.DEF_UP, 2)],
            is_charged=True,
        )
        enemy = EnemyState(
            instance_id="slime_01#1",
            monster_id="slime_01",
            name="スライム",
            image_path="image/slime_01.png",
            hp=12,
            max_hp=12,
            atk=8,
            def_=3,
            spd=6,
            statuses=[StatusEffect(StatusType.POISON, 3)],
            is_charged=False,
            endure_used=False,
            alive=True,
        )
        dodge = DodgePrompt(
            enemy_instance_id="slime_01#1",
            enemy_name="スライム",
            skill_name="体当たり",
            target_pose=PoseId.GOOD,
            time_limit_seconds=5.0,
            remaining_seconds=4.2,
            hit_index=1,
            total_hits=1,
        )
        snapshot = BattleSnapshot(
            difficulty=Difficulty.NORMAL,
            wave_index=1,
            total_waves=3,
            phase=GamePhase.ENEMY_DODGE,
            player=player,
            enemies=[enemy],
            selected_target_index=0,
            dodge_prompt=dodge,
            logs=["スライムの攻撃！"],
            sound_events=["attack"],
        )

        data = snapshot.to_dict()
        serialized = json.dumps(data, ensure_ascii=False)
        parsed = json.loads(serialized)

        self.assertEqual(parsed["difficulty"], "normal")
        self.assertEqual(parsed["phase"], "enemy_dodge")
        self.assertEqual(parsed["player"]["def"], 5)
        self.assertNotIn("def_", parsed["player"])
        self.assertEqual(parsed["player"]["statuses"][0]["status_type"], "def_up")
        self.assertEqual(parsed["enemies"][0]["def"], 3)
        self.assertNotIn("def_", parsed["enemies"][0])
        self.assertEqual(parsed["dodge_prompt"]["target_pose"], "good")

        action_result = BattleActionResult(
            accepted=True,
            reason="ok",
            logs=["一刀両断！"],
            sound_events=["skill"],
            snapshot=snapshot,
        )
        self.assertTrue(action_result.accepted)
        self.assertEqual(action_result.snapshot, snapshot)


class TestModelsExceptions(unittest.TestCase):
    """Test custom exception hierarchy in DES-001."""

    def test_REQ_001_REQ_004_NFR_001_NFR_002_exception_hierarchy(self) -> None:
        """REQ-001, REQ-004, NFR-001, NFR-002: Custom exceptions inherit from AppError."""
        self.assertTrue(issubclass(AppError, Exception))
        for exc_cls in (AssetLoadError, CameraError, InvalidCommandError):
            self.assertTrue(issubclass(exc_cls, AppError))
            err = exc_cls("error detail")
            self.assertIsInstance(err, AppError)
            self.assertEqual(str(err), "error detail")


if __name__ == "__main__":
    unittest.main()
