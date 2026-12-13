"""Tests for app.web_app (T-012, T-013, T-014, T-015, T-024, T-025, T-027 / DES-009, DES-010).

Covers REQ-001 through REQ-006, REQ-008, REQ-009, NFR-001 through NFR-004.
"""

from __future__ import annotations

import http.client
import json
import random
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

import numpy as np

from app.battle_engine import BattleEngine
from app.hand_recognizer import PoseHoldTracker
from app.models import (
    AssetLoadError,
    CameraError,
    Difficulty,
    GamePhase,
    PoseId,
    PoseResult,
    ScreenState,
    StatusEffect,
    StatusType,
)
from app.web_app import GameSessionController, create_server, run_app

REPO_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = REPO_ROOT / "data"


def _sample_monsters() -> dict[str, dict[str, Any]]:
    return {
        "slime_01": {
            "id": "slime_01",
            "name": "スライム",
            "hp": 10,
            "maxHp": 10,
            "atk": 3,
            "def": 0,
            "spd": 1,
            "skills": [{"name": "こうげき", "rate": 100, "powerRate": 1.0}],
            "image": "image/slime.png",
        },
        "mummy_03": {
            "id": "mummy_03",
            "name": "ミイラ",
            "hp": 27,
            "maxHp": 27,
            "atk": 10,
            "def": 2,
            "spd": 2,
            "skills": [{"name": "こうげき", "rate": 100, "powerRate": 1.0}],
            "image": "image/mummy.png",
        },
    }


def _sample_patterns() -> dict[Difficulty, list[list[list[str]]]]:
    return {
        Difficulty.EASY: [[["slime_01"], ["slime_01"], ["slime_01"]]],
        Difficulty.NORMAL: [[["slime_01", "mummy_03"], ["mummy_03"], ["mummy_03"]]],
        Difficulty.HARD: [[["mummy_03", "mummy_03"], ["mummy_03"], ["mummy_03"]]],
    }


class FakeDataLoader:
    """Mock BattleDataLoader for deterministic unit tests."""

    def __init__(self, *, error: Exception | None = None) -> None:
        self.error = error
        self.validated = False

    def validate_required_assets(self) -> list[Path]:
        if self.error is not None:
            raise self.error
        self.validated = True
        return []

    def load_monsters(self) -> dict[str, dict[str, Any]]:
        return _sample_monsters()

    def load_patterns(self) -> dict[Difficulty, list[list[list[str]]]]:
        return _sample_patterns()


class FakeCamera:
    """Mock CameraCapture for deterministic unit tests."""

    def __init__(
        self,
        *,
        open_error: Exception | None = None,
        frames: list[np.ndarray] | None = None,
        read_error: Exception | None = None,
    ) -> None:
        self.open_error = open_error
        self.frames = list(frames) if frames is not None else []
        self.read_error = read_error
        self._opened = False
        self.open_calls = 0
        self.release_calls = 0

    def open(self) -> None:
        self.open_calls += 1
        if self.open_error is not None:
            raise self.open_error
        self._opened = True

    def read_frame(self) -> np.ndarray:
        if not self._opened:
            raise CameraError("Camera is not opened.")
        if self.read_error is not None:
            raise self.read_error
        if self.frames:
            return self.frames.pop(0)
        return np.zeros((48, 64, 3), dtype=np.uint8)

    def is_opened(self) -> bool:
        return self._opened

    def release(self) -> None:
        self.release_calls += 1
        self._opened = False


class FakeClassifier:
    """Mock HandPoseClassifier returning a queued or fixed PoseResult."""

    def __init__(self, default_pose: PoseId | None = None) -> None:
        self.default_pose = default_pose
        self.results: list[PoseResult] = []
        self.closed = False

    def enqueue(self, pose_id: PoseId | None, similarity: float = 0.95) -> None:
        self.results.append(
            PoseResult(
                pose_id=pose_id,
                similarity=similarity if pose_id is not None else 0.0,
                hand_detected=pose_id is not None,
                landmarks=None,
            )
        )

    def classify_frame(self, image_bgr: np.ndarray) -> PoseResult:
        if self.results:
            return self.results.pop(0)
        return PoseResult(
            pose_id=self.default_pose,
            similarity=0.95 if self.default_pose is not None else 0.0,
            hand_detected=self.default_pose is not None,
            landmarks=None,
        )

    def close(self) -> None:
        self.closed = True


def _make_controller(
    *,
    data_dir: Path = DATA_DIR,
    camera: FakeCamera | None = None,
    classifier: FakeClassifier | None = None,
    tracker: PoseHoldTracker | None = None,
    engine: BattleEngine | None = None,
    data_loader: Any = None,
    use_real_loader: bool = False,
) -> tuple[GameSessionController, FakeCamera, FakeClassifier, PoseHoldTracker, BattleEngine]:
    cam = camera if camera is not None else FakeCamera()
    clf = classifier if classifier is not None else FakeClassifier()
    eng = (
        engine
        if engine is not None
        else BattleEngine(_sample_monsters(), _sample_patterns(), rng=random.Random(42))
    )
    loader = None if use_real_loader else (data_loader if data_loader is not None else FakeDataLoader())
    ctrl = GameSessionController(
        data_dir=data_dir,
        camera=cam,
        classifier=clf,
        tracker=tracker,
        engine=eng,
        data_loader=loader,
    )
    return ctrl, cam, clf, ctrl._tracker, eng


class TestGameSessionControllerT012(unittest.TestCase):
    """T-012: Startup validation, screen transitions, and command handling (DES-009)."""

    def test_REQ_001_startup_failure_sets_startup_error_and_ignores_commands(self) -> None:
        """REQ-001: Missing required assets on startup() transitions to STARTUP_ERROR (AC-001-3)."""
        with tempfile.TemporaryDirectory() as tmp:
            ctrl, _, _, _, _ = _make_controller(data_dir=Path(tmp), use_real_loader=True)
            ok = ctrl.startup()
            self.assertFalse(ok)
            state = ctrl.get_state()
            self.assertEqual(state["screen"], ScreenState.STARTUP_ERROR.value)
            self.assertTrue(state["error_message"])
            self.assertIsNone(state["battle"])

            after = ctrl.handle_command("start_game")
            self.assertEqual(after["screen"], ScreenState.STARTUP_ERROR.value)

    def test_REQ_001_REQ_002_startup_success_title_difficulty_and_invalid_commands(self) -> None:
        """REQ-001, REQ-002: startup() enters TITLE with NORMAL default; invalid commands ignored (AC-001-1, AC-002-1, AC-002-4)."""
        ctrl, _, _, _, _ = _make_controller()
        self.assertTrue(ctrl.startup())
        state = ctrl.get_state()
        self.assertEqual(state["screen"], ScreenState.TITLE.value)
        self.assertEqual(state["difficulty"], Difficulty.NORMAL.value)

        state = ctrl.handle_command("set_difficulty", {"difficulty": "easy"})
        self.assertEqual(state["difficulty"], Difficulty.EASY.value)
        state = ctrl.handle_command("set_difficulty", {"difficulty": "hard"})
        self.assertEqual(state["difficulty"], Difficulty.HARD.value)

        state = ctrl.handle_command("set_difficulty", {"difficulty": "nightmare"})
        self.assertEqual(state["difficulty"], Difficulty.HARD.value)

        state = ctrl.handle_command("select_target", {"delta": 1})
        self.assertEqual(state["screen"], ScreenState.TITLE.value)
        state = ctrl.handle_command("nonexistent_command", {})
        self.assertEqual(state["screen"], ScreenState.TITLE.value)

    def test_REQ_003_title_help_modal_open_close_and_ignores_other_commands(self) -> None:
        """REQ-003: open_help/close_help toggles TITLE_HELP and ignores unrelated commands (AC-003-1, AC-003-2, AC-003-3)."""
        ctrl, _, _, _, _ = _make_controller()
        ctrl.startup()

        state = ctrl.handle_command("open_help")
        self.assertEqual(state["screen"], ScreenState.TITLE_HELP.value)

        state = ctrl.handle_command("set_difficulty", {"difficulty": "easy"})
        self.assertEqual(state["screen"], ScreenState.TITLE_HELP.value)
        self.assertEqual(state["difficulty"], Difficulty.NORMAL.value)
        state = ctrl.handle_command("start_game")
        self.assertEqual(state["screen"], ScreenState.TITLE_HELP.value)

        state = ctrl.handle_command("close_help")
        self.assertEqual(state["screen"], ScreenState.TITLE.value)

    def test_REQ_002_REQ_004_start_game_success_and_camera_error_handling(self) -> None:
        """REQ-002, REQ-004: start_game enters BATTLE or BATTLE_CAMERA_ERROR on CameraError (AC-002-2, AC-004-1, AC-004-3)."""
        failing_cam = FakeCamera(open_error=CameraError("No camera device"))
        ctrl_err, _, _, _, _ = _make_controller(camera=failing_cam)
        ctrl_err.startup()
        state = ctrl_err.handle_command("start_game")
        self.assertEqual(state["screen"], ScreenState.BATTLE_CAMERA_ERROR.value)
        self.assertIn("カメラ", state["error_message"])
        self.assertIsNotNone(state["battle"])

        state = ctrl_err.handle_command("retry_camera")
        self.assertEqual(state["screen"], ScreenState.BATTLE_CAMERA_ERROR.value)

        failing_cam.open_error = None
        state = ctrl_err.handle_command("retry_camera")
        self.assertEqual(state["screen"], ScreenState.BATTLE.value)
        self.assertEqual(state["error_message"], "")

        ctrl_ok, cam_ok, _, _, _ = _make_controller()
        ctrl_ok.startup()
        ctrl_ok.handle_command("set_difficulty", {"difficulty": "easy"})
        state = ctrl_ok.handle_command("start_game")
        self.assertEqual(state["screen"], ScreenState.BATTLE.value)
        self.assertTrue(cam_ok.is_opened())
        self.assertEqual(state["battle"]["difficulty"], Difficulty.EASY.value)
        self.assertEqual(state["battle"]["phase"], GamePhase.PLAYER_TURN.value)

    def test_REQ_003_REQ_005_battle_target_help_and_settings_commands(self) -> None:
        """REQ-003, REQ-005: Target switching, BATTLE_HELP, BATTLE_SETTINGS, mute toggle, and return_title."""
        ctrl, cam, _, trk, _ = _make_controller()
        ctrl.startup()
        ctrl.handle_command("start_game")

        self.assertEqual(ctrl.get_state()["battle"]["selected_target_index"], 0)
        state = ctrl.handle_command("select_target", {"delta": 1})
        self.assertEqual(state["battle"]["selected_target_index"], 1)
        state = ctrl.handle_command("select_target", {"index": 0})
        self.assertEqual(state["battle"]["selected_target_index"], 0)

        trk.update(PoseId.PEACE, 1.0)
        trk.update(PoseId.PEACE, 2.5)
        state = ctrl.handle_command("open_help")
        self.assertEqual(state["screen"], ScreenState.BATTLE_HELP.value)
        state = ctrl.handle_command("select_target", {"delta": 1})
        self.assertEqual(state["battle"]["selected_target_index"], 0)

        state = ctrl.handle_command("close_help")
        self.assertEqual(state["screen"], ScreenState.BATTLE.value)
        self.assertIsNone(trk.get_state().current_pose)

        state = ctrl.handle_command("open_settings")
        self.assertEqual(state["screen"], ScreenState.BATTLE_SETTINGS.value)
        self.assertFalse(state["muted"])
        state = ctrl.handle_command("toggle_mute")
        self.assertTrue(state["muted"])
        state = ctrl.handle_command("close_settings")
        self.assertEqual(state["screen"], ScreenState.BATTLE.value)

        ctrl.handle_command("open_settings")
        state = ctrl.handle_command("return_title")
        self.assertEqual(state["screen"], ScreenState.TITLE.value)
        self.assertFalse(cam.is_opened())
        self.assertIsNone(state["battle"])

    def test_REQ_008_REQ_009_result_screen_return_title_on_enter(self) -> None:
        """REQ-008, REQ-009: RESULT_WIN and RESULT_LOSE transition to TITLE on return_title and release camera (AC-008-2, AC-009-2)."""
        ctrl, cam, _, _, eng = _make_controller()
        ctrl.startup()
        ctrl.handle_command("start_game")

        eng._phase = GamePhase.WIN
        ctrl._sync_screen_with_battle_phase()
        self.assertEqual(ctrl.get_state()["screen"], ScreenState.RESULT_WIN.value)
        self.assertEqual(
            ctrl.handle_command("open_help")["screen"],
            ScreenState.RESULT_WIN.value,
        )
        state = ctrl.handle_command("return_title")
        self.assertEqual(state["screen"], ScreenState.TITLE.value)
        self.assertFalse(cam.is_opened())

        ctrl.handle_command("start_game")
        eng._phase = GamePhase.LOSE
        ctrl._sync_screen_with_battle_phase()
        self.assertEqual(ctrl.get_state()["screen"], ScreenState.RESULT_LOSE.value)
        state = ctrl.handle_command("return_title")
        self.assertEqual(state["screen"], ScreenState.TITLE.value)
        self.assertFalse(cam.is_opened())

    def test_REQ_005_REQ_006_trigger_pose_command_is_ignored(self) -> None:
        """REQ-005, REQ-006: trigger_pose command is disabled and does not execute attack or dodge."""
        ctrl, _, _, _, eng = _make_controller()
        ctrl.startup()
        ctrl.handle_command("start_game")
        initial_hp = eng.get_snapshot().enemies[0].hp
        after_skill = ctrl.handle_command("trigger_pose", {"pose_id": "peace"})
        self.assertEqual(after_skill["battle"]["enemies"][0]["hp"], initial_hp)
        self.assertEqual(after_skill["battle"]["phase"], GamePhase.PLAYER_TURN.value)

        # Advance through PLAYER_ACTION_WAIT (2.0s) and ENEMY_ATTACK_ANNOUNCE (1.5s) into ENEMY_DODGE
        frame = np.zeros((48, 64, 3), dtype=np.uint8)
        ctrl._execute_player_pose_with_vfx(PoseId.PEACE, 1.0)
        ctrl.process_frame(frame, now=3.0)
        ctrl.process_frame(frame, now=4.5)
        snap = eng.get_snapshot()
        self.assertEqual(snap.phase, GamePhase.ENEMY_DODGE)
        self.assertIsNotNone(snap.dodge_prompt)
        target_pose = snap.dodge_prompt.target_pose.value
        after_dodge = ctrl.handle_command("trigger_pose", {"pose_id": target_pose})
        self.assertEqual(after_dodge["battle"]["phase"], GamePhase.ENEMY_DODGE.value)
        self.assertNotIn("dodge_success", after_dodge["se_queue"])

    def test_REQ_005_REQ_006_vfx_events_tied_to_battle_judgments(self) -> None:
        """REQ-005, REQ-006: vfx_events emit matching VFX for all 7 skills (hit & miss) and enemy dodge/hit."""
        ctrl, _, _, _, eng = _make_controller()
        ctrl.startup()
        ctrl.handle_command("start_game")
        self.assertEqual(ctrl.get_state()["vfx_events"], [])

        frame = np.zeros((48, 64, 3), dtype=np.uint8)
        clock = [1.0]

        def _tick(dt: float) -> dict[str, Any]:
            clock[0] += dt
            return ctrl.process_frame(frame, now=clock[0])

        def _clear_to_player_turn() -> None:
            for _ in range(20):
                phase = eng.get_snapshot().phase
                if phase in (GamePhase.PLAYER_TURN, GamePhase.WIN, GamePhase.LOSE):
                    return
                if phase == GamePhase.PLAYER_ACTION_WAIT:
                    _tick(2.0)
                elif phase == GamePhase.ENEMY_ATTACK_ANNOUNCE:
                    _tick(1.5)
                elif phase == GamePhase.ENEMY_ACTION_WAIT:
                    _tick(1.0)
                elif phase == GamePhase.ENEMY_DODGE:
                    ctrl._resolve_enemy_dodge_with_vfx(True, clock[0])
                elif phase == GamePhase.ENEMY_TURN_PREPARE:
                    _tick(0.1)

        # 1. GUARD -> shield-block
        ctrl._execute_player_pose_with_vfx(PoseId.GUARD, clock[0])
        st_guard = ctrl.get_state()
        self.assertEqual(st_guard["vfx_events"][-1]["effect"], "shield-block")
        self.assertEqual(st_guard["vfx_events"][-1]["target_type"], "player")

        # Advance 2.0s + 1.5s to ENEMY_DODGE; dodge fail -> blunt-hit on player if damaged
        _tick(2.0)
        _tick(1.5)
        st_dodge_ready = ctrl.get_state()
        self.assertEqual(st_dodge_ready["battle"]["phase"], GamePhase.ENEMY_DODGE.value)
        hp_before = st_dodge_ready["battle"]["player"]["hp"]
        ctrl._resolve_enemy_dodge_with_vfx(False, clock[0])
        after_fail = ctrl.get_state()
        if after_fail["battle"]["player"]["hp"] < hp_before:
            self.assertEqual(after_fail["vfx_events"][-1]["effect"], "blunt-hit")
            self.assertEqual(after_fail["vfx_events"][-1]["target_type"], "player")
        _clear_to_player_turn()

        # 2. PHONE (charge) -> spell-charge
        ctrl._execute_player_pose_with_vfx(PoseId.PHONE, clock[0])
        st_phone = ctrl.get_state()
        self.assertEqual(st_phone["vfx_events"][-1]["effect"], "spell-charge")
        self.assertEqual(st_phone["vfx_events"][-1]["target_type"], "player")
        _clear_to_player_turn()

        # 3. PEACE -> sword-slash (hit or miss)
        ctrl._execute_player_pose_with_vfx(PoseId.PEACE, clock[0])
        st_peace = ctrl.get_state()
        self.assertEqual(st_peace["vfx_events"][-1]["effect"], "sword-slash")
        self.assertEqual(st_peace["vfx_events"][-1]["target_type"], "enemy")
        # Enemy dodge success -> shield-block
        _tick(2.0)
        _tick(1.5)
        if eng.get_snapshot().phase == GamePhase.ENEMY_DODGE:
            ctrl._resolve_enemy_dodge_with_vfx(True, clock[0])
            st_dodge_ok = ctrl.get_state()
            self.assertEqual(st_dodge_ok["vfx_events"][-1]["effect"], "shield-block")
            self.assertEqual(st_dodge_ok["vfx_events"][-1]["target_type"], "player")
        _clear_to_player_turn()

        # 4. PUNCH -> blunt-hit (hit or miss)
        ctrl._execute_player_pose_with_vfx(PoseId.PUNCH, clock[0])
        st_punch = ctrl.get_state()
        self.assertEqual(st_punch["vfx_events"][-1]["effect"], "blunt-hit")
        self.assertEqual(st_punch["vfx_events"][-1]["target_type"], "enemy")
        _clear_to_player_turn()

        # 5. GUN (MP 15) -> arcane-missiles
        eng._player.mp = 100
        ctrl._execute_player_pose_with_vfx(PoseId.GUN, clock[0])
        st_gun = ctrl.get_state()
        self.assertTrue(any(ev["effect"] == "arcane-missiles" for ev in st_gun["vfx_events"]))
        _clear_to_player_turn()

        # 6. HEART (MP 30) -> heal
        eng._player.mp = 100
        ctrl._execute_player_pose_with_vfx(PoseId.HEART, clock[0])
        st_heart = ctrl.get_state()
        self.assertEqual(st_heart["vfx_events"][-1]["effect"], "heal")
        self.assertEqual(st_heart["vfx_events"][-1]["target_type"], "player")
        _clear_to_player_turn()

        # 7. SMASH (MP 90) -> heavy-cleave (+ sword-slash splash when other enemies alive)
        eng._player.mp = 100
        ctrl._execute_player_pose_with_vfx(PoseId.SMASH, clock[0])
        st_smash = ctrl.get_state()
        self.assertTrue(any(ev["effect"] == "heavy-cleave" for ev in st_smash["vfx_events"]))

    def test_REQ_004_switch_camera_command_updates_camera_index(self) -> None:
        """REQ-004: switch_camera toggles or sets camera_index in session state."""
        ctrl, _, _, _, _ = _make_controller()
        ctrl.startup()
        self.assertEqual(ctrl.get_state()["camera_index"], 0)
        state = ctrl.handle_command("switch_camera")
        self.assertEqual(state["camera_index"], 1)
        state = ctrl.handle_command("switch_camera", {"device_index": 0})
        self.assertEqual(state["camera_index"], 0)

    def test_REQ_005_vfx_events_include_damage_and_killed_metadata(self) -> None:
        """REQ-005: Attack VFX events include numeric damage, killed flag, and heavy flag."""
        ctrl, _, _, _, eng = _make_controller()
        ctrl.startup()
        ctrl.handle_command("start_game")

        snap = eng.get_snapshot()
        before_hp = snap.enemies[0].hp
        ctrl._execute_player_pose_with_vfx(PoseId.PEACE, 1.0)
        st = ctrl.get_state()
        ev = st["vfx_events"][-1]
        self.assertIn("damage", ev)
        self.assertIn("killed", ev)
        self.assertIn("heavy", ev)
        if ev["hit"]:
            self.assertEqual(ev["damage"], before_hp - st["battle"]["enemies"][0]["hp"])
            self.assertGreater(ev["damage"], 0)
            self.assertEqual(ev["killed"], not st["battle"]["enemies"][0]["alive"])

    def test_REQ_005_wave_clear_kill_emits_hit_and_killed_vfx(self) -> None:
        """REQ-005, REQ-008: Defeating the last enemy emits hit/killed VFX immediately and transitions wave after 2.0s."""
        ctrl, _, _, _, eng = _make_controller()
        ctrl.startup()
        ctrl.handle_command("start_game")

        # Leave only the first enemy alive with 1 HP
        for i, enemy in enumerate(eng._enemies):
            if i == 0:
                enemy.hp = 1
            else:
                enemy.hp = 0
                enemy.alive = False
        eng._selected_target_index = 0
        target_id = eng._enemies[0].instance_id
        wave_before = eng.get_snapshot().wave_index

        ctrl._execute_player_pose_with_vfx(PoseId.PEACE, 1.0)
        st = ctrl.get_state()
        self.assertEqual(st["battle"]["phase"], GamePhase.PLAYER_ACTION_WAIT.value)
        self.assertEqual(st["battle"]["wave_index"], wave_before)
        matching = [ev for ev in st["vfx_events"] if ev.get("target_id") == target_id]
        self.assertTrue(matching)
        ev = matching[-1]
        self.assertTrue(ev["hit"])
        self.assertTrue(ev["killed"])
        self.assertEqual(ev["damage"], 1)

        frame = np.zeros((48, 64, 3), dtype=np.uint8)
        st_after = ctrl.process_frame(frame, now=3.0)
        self.assertEqual(st_after["battle"]["wave_index"], wave_before + 1)
        self.assertEqual(st_after["battle"]["phase"], GamePhase.PLAYER_TURN.value)


class TestGameSessionControllerT013(unittest.TestCase):
    """T-013: Frame processing, 5-second dodge timer, and background loop (DES-009)."""

    def test_REQ_004_REQ_005_process_frame_encodes_jpeg_and_executes_skill_after_2_5s_hold(self) -> None:
        """REQ-004, REQ-005: process_frame() encodes JPEG and executes skill after 2.5s continuous hold (AC-004-2, AC-005-1)."""
        clf = FakeClassifier(default_pose=PoseId.PEACE)
        ctrl, _, _, _, eng = _make_controller(classifier=clf)
        ctrl.startup()
        ctrl.handle_command("start_game")
        initial_enemy_hp = eng.get_snapshot().enemies[0].hp

        frame = np.zeros((48, 64, 3), dtype=np.uint8)
        state1 = ctrl.process_frame(frame, now=10.0)
        self.assertIsNotNone(ctrl.get_latest_jpeg())
        self.assertTrue(ctrl.get_latest_jpeg().startswith(b"\xff\xd8"))
        self.assertEqual(state1["recognized_pose"], PoseId.PEACE.value)
        self.assertAlmostEqual(state1["hold_progress"], 0.0, places=2)
        self.assertAlmostEqual(state1["hold_required"], 2.5, places=2)

        state2 = ctrl.process_frame(frame, now=11.25)
        self.assertAlmostEqual(state2["hold_progress"], 0.5, places=2)
        self.assertEqual(eng.get_snapshot().phase, GamePhase.PLAYER_TURN)

        state3 = ctrl.process_frame(frame, now=12.5)
        self.assertLess(state3["battle"]["enemies"][0]["hp"], initial_enemy_hp)
        self.assertEqual(state3["battle"]["phase"], GamePhase.PLAYER_ACTION_WAIT.value)
        self.assertAlmostEqual(state3["hold_required"], 2.5, places=2)

        # 2.0s post-action wait -> ENEMY_ATTACK_ANNOUNCE, then 1.5s -> ENEMY_DODGE
        state4 = ctrl.process_frame(frame, now=14.5)
        self.assertEqual(state4["battle"]["phase"], GamePhase.ENEMY_ATTACK_ANNOUNCE.value)
        self.assertIsNone(state4["battle"]["dodge_prompt"])

        state5 = ctrl.process_frame(frame, now=16.0)
        self.assertEqual(state5["battle"]["phase"], GamePhase.ENEMY_DODGE.value)
        self.assertIsNotNone(state5["battle"]["dodge_prompt"])

    def test_REQ_005_process_frame_does_not_execute_under_2_5s_or_on_pose_switch(self) -> None:
        """REQ-005: Switching pose at 2.4s resets hold and does not execute skill (AC-005-3)."""
        clf = FakeClassifier()
        ctrl, _, _, _, _ = _make_controller(classifier=clf)
        ctrl.startup()
        ctrl.handle_command("start_game")

        frame = np.zeros((48, 64, 3), dtype=np.uint8)
        clf.enqueue(PoseId.PEACE)
        ctrl.process_frame(frame, now=1.0)
        clf.enqueue(PoseId.PEACE)
        state = ctrl.process_frame(frame, now=3.4)
        self.assertEqual(state["battle"]["phase"], GamePhase.PLAYER_TURN.value)

        clf.enqueue(PoseId.PUNCH)
        state = ctrl.process_frame(frame, now=3.5)
        self.assertEqual(state["hold_elapsed"], 0.0)
        self.assertEqual(state["battle"]["phase"], GamePhase.PLAYER_TURN.value)

    def test_REQ_006_enemy_dodge_succeeds_on_2_5s_continuous_hold_with_fast_sign_bonus(self) -> None:
        """REQ-006: During ENEMY_DODGE, 2.5s continuous hold with remaining > 0 resolves dodge with Fast Sign Bonus (AC-006-2)."""
        clf = FakeClassifier(default_pose=PoseId.GUARD)
        ctrl, _, _, _, eng = _make_controller(classifier=clf)
        ctrl.startup()
        ctrl.handle_command("start_game")
        eng._player.hp = 20
        eng._player.mp = 10

        frame = np.zeros((48, 64, 3), dtype=np.uint8)
        ctrl.process_frame(frame, now=0.0)
        ctrl.process_frame(frame, now=2.5)  # -> PLAYER_ACTION_WAIT
        ctrl.process_frame(frame, now=4.5)  # -> ENEMY_ATTACK_ANNOUNCE
        state = ctrl.process_frame(frame, now=6.0)  # -> ENEMY_DODGE
        self.assertEqual(state["battle"]["phase"], GamePhase.ENEMY_DODGE.value)
        target_pose = PoseId(state["battle"]["dodge_prompt"]["target_pose"])
        hp_before = state["battle"]["player"]["hp"]
        mp_before = state["battle"]["player"]["mp"]

        clf.default_pose = target_pose
        ctrl.process_frame(frame, now=6.5)
        state = ctrl.process_frame(frame, now=9.0)
        self.assertEqual(state["battle"]["player"]["hp"], hp_before + 1)
        self.assertEqual(state["battle"]["player"]["mp"], mp_before + 2)
        self.assertIn("dodge_success", state["se_queue"])
        self.assertTrue(any("Fast Sign Bonus" in log for log in state["battle"]["logs"]))

    def test_REQ_006_enemy_dodge_timeout_matches_without_bonus_and_mismatches(self) -> None:
        """REQ-006: At 5.0s timeout, matching pose dodges without Fast Sign Bonus and mismatching pose takes damage (AC-006-2, AC-006-3)."""
        clf = FakeClassifier(default_pose=PoseId.PHONE)
        ctrl, _, _, _, eng = _make_controller(classifier=clf)
        ctrl.startup()
        ctrl.handle_command("start_game")

        frame = np.zeros((48, 64, 3), dtype=np.uint8)
        ctrl.process_frame(frame, now=0.0)
        ctrl.process_frame(frame, now=2.5)  # -> PLAYER_ACTION_WAIT
        ctrl.process_frame(frame, now=4.5)  # -> ENEMY_ATTACK_ANNOUNCE
        state = ctrl.process_frame(frame, now=6.0)  # -> ENEMY_DODGE (enemy 1)
        self.assertEqual(state["battle"]["phase"], GamePhase.ENEMY_DODGE.value)
        target_pose = PoseId(state["battle"]["dodge_prompt"]["target_pose"])
        wrong_pose = PoseId.GOOD if target_pose != PoseId.GOOD else PoseId.OK

        clf.default_pose = wrong_pose
        hp_before = state["battle"]["player"]["hp"]
        ctrl.process_frame(frame, now=6.5)
        state = ctrl.process_frame(frame, now=11.0)  # 5.0s elapsed from 6.0 -> timeout mismatch
        self.assertLess(state["battle"]["player"]["hp"], hp_before)

        # Enemy 2 enters ENEMY_ATTACK_ANNOUNCE -> after 1.5s -> ENEMY_DODGE
        self.assertEqual(state["battle"]["phase"], GamePhase.ENEMY_ATTACK_ANNOUNCE.value)
        state = ctrl.process_frame(frame, now=12.5)
        self.assertEqual(state["battle"]["phase"], GamePhase.ENEMY_DODGE.value)

        next_target = PoseId(state["battle"]["dodge_prompt"]["target_pose"])
        eng._player.hp = 20
        eng._player.mp = 10
        clf.default_pose = None
        ctrl.process_frame(frame, now=13.5)
        clf.default_pose = next_target
        state = ctrl.process_frame(frame, now=17.5)  # 5.0s elapsed from 12.5 -> 0s timeout match
        # After enemy 2 finishes, round ends and player turn starts with +10 MP (no Fast Sign Bonus +1 HP / +2 MP)
        self.assertEqual(state["battle"]["player"]["hp"], 20)
        self.assertEqual(state["battle"]["player"]["mp"], 20)
        self.assertIn("dodge_success", state["se_queue"])
        self.assertFalse(any("Fast Sign Bonus" in log for log in state["battle"]["logs"]))

    def test_REQ_003_REQ_009_pauses_dodge_timer_and_prevents_pose_actions_in_modals_and_results(self) -> None:
        """REQ-003, REQ-009: Help/Settings/CameraError pause dodge timer; modals and result screens ignore poses (AC-003-3, AC-009-3)."""
        clf = FakeClassifier(default_pose=PoseId.PEACE)
        ctrl, _, _, _, eng = _make_controller(classifier=clf)
        ctrl.startup()
        ctrl.handle_command("start_game")

        frame = np.zeros((48, 64, 3), dtype=np.uint8)
        ctrl.process_frame(frame, now=0.0)
        ctrl.process_frame(frame, now=2.5)  # -> PLAYER_ACTION_WAIT
        ctrl.process_frame(frame, now=4.5)  # -> ENEMY_ATTACK_ANNOUNCE
        state = ctrl.process_frame(frame, now=6.0)  # -> ENEMY_DODGE
        self.assertEqual(state["battle"]["phase"], GamePhase.ENEMY_DODGE.value)

        clf.default_pose = None
        state = ctrl.process_frame(frame, now=7.0)
        self.assertAlmostEqual(
            state["battle"]["dodge_prompt"]["remaining_seconds"], 4.0, places=2
        )

        target_pose = PoseId(state["battle"]["dodge_prompt"]["target_pose"])
        clf.default_pose = target_pose
        ctrl.handle_command("open_help")
        state = ctrl.process_frame(frame, now=17.0)
        self.assertEqual(state["screen"], ScreenState.BATTLE_HELP.value)
        self.assertAlmostEqual(
            state["battle"]["dodge_prompt"]["remaining_seconds"], 4.0, places=2
        )

        state = ctrl.handle_command("close_help")
        self.assertEqual(state["screen"], ScreenState.BATTLE.value)
        self.assertAlmostEqual(
            state["battle"]["dodge_prompt"]["remaining_seconds"], 4.0, places=2
        )
        self.assertEqual(state["hold_elapsed"], 0.0)

        eng._phase = GamePhase.WIN
        ctrl._sync_screen_with_battle_phase()
        state = ctrl.process_frame(frame, now=20.0)
        self.assertEqual(state["screen"], ScreenState.RESULT_WIN.value)

    def test_REQ_004_NFR_004_background_loop_reads_frames_and_handles_camera_disconnect(self) -> None:
        """REQ-004, NFR-004: Background loop processes frames asynchronously and catches CameraError (AC-004-3)."""
        import time

        cam = FakeCamera()
        clf = FakeClassifier(default_pose=PoseId.PEACE)
        ctrl, _, _, _, _ = _make_controller(camera=cam, classifier=clf)
        ctrl.startup()
        ctrl.handle_command("start_game")

        ctrl.start_background_loop()
        try:
            deadline = time.monotonic() + 2.0
            while ctrl.get_latest_jpeg() is None and time.monotonic() < deadline:
                time.sleep(0.02)
            self.assertIsNotNone(ctrl.get_latest_jpeg())

            cam.read_error = CameraError("USB disconnected")
            deadline = time.monotonic() + 2.0
            while (
                ctrl.get_state()["screen"] != ScreenState.BATTLE_CAMERA_ERROR.value
                and time.monotonic() < deadline
            ):
                time.sleep(0.02)
            self.assertEqual(
                ctrl.get_state()["screen"], ScreenState.BATTLE_CAMERA_ERROR.value
            )
        finally:
            ctrl.stop()

        self.assertFalse(cam.is_opened())
        self.assertTrue(clf.closed)


class TestGameSessionControllerT024(unittest.TestCase):
    """T-024: 2.5s hold, Fast Sign Bonus, transition wait timers, and BGM control (DES-009)."""

    @staticmethod
    def _non_attack_monsters() -> dict[str, dict[str, Any]]:
        return {
            "golem_07": {
                "id": "golem_07",
                "name": "ゴーレム",
                "hp": 40,
                "maxHp": 40,
                "atk": 12,
                "def": 8,
                "spd": 5,
                "skills": [{"name": "守りがため", "rate": 100, "powerRate": 0.0}],
                "image": "image/golem.png",
            },
            "slime_01": {
                "id": "slime_01",
                "name": "スライム",
                "hp": 10,
                "maxHp": 10,
                "atk": 3,
                "def": 0,
                "spd": 1,
                "skills": [{"name": "こうげき", "rate": 100, "powerRate": 1.0}],
                "image": "image/slime.png",
            },
        }

    @staticmethod
    def _demon_king_monsters() -> dict[str, dict[str, Any]]:
        return {
            "demon_king_17": {
                "id": "demon_king_17",
                "name": "大魔王",
                "hp": 100,
                "maxHp": 100,
                "atk": 20,
                "def": 5,
                "spd": 10,
                "skills": [
                    {"name": "終末世界、独り。", "rate": 100, "powerRate": 1.5},
                    {"name": "こうげき", "rate": 100, "powerRate": 1.0},
                ],
                "image": "image/demon_king.png",
            },
        }

    def test_REQ_005_REQ_006_default_hold_required_is_2_5_and_resets_at_2_4s(self) -> None:
        """REQ-005, REQ-006: Default PoseHoldTracker uses 2.5s hold; 2.4s does not confirm and resets on change (CR-003)."""
        clf = FakeClassifier()
        ctrl, _, _, _, eng = _make_controller(classifier=clf, tracker=None)
        ctrl.startup()
        ctrl.handle_command("start_game")

        self.assertAlmostEqual(ctrl.get_state()["hold_required"], 2.5, places=2)

        frame = np.zeros((48, 64, 3), dtype=np.uint8)
        clf.enqueue(PoseId.PEACE)
        ctrl.process_frame(frame, now=0.0)
        clf.enqueue(PoseId.PEACE)
        st_2_4 = ctrl.process_frame(frame, now=2.4)
        self.assertEqual(st_2_4["battle"]["phase"], GamePhase.PLAYER_TURN.value)
        self.assertAlmostEqual(st_2_4["hold_elapsed"], 2.4, places=2)

        clf.enqueue(None)
        st_reset = ctrl.process_frame(frame, now=2.45)
        self.assertEqual(st_reset["hold_elapsed"], 0.0)
        self.assertEqual(st_reset["battle"]["phase"], GamePhase.PLAYER_TURN.value)

        clf.default_pose = PoseId.PEACE
        ctrl.process_frame(frame, now=5.0)
        st_confirm = ctrl.process_frame(frame, now=7.5)
        self.assertEqual(st_confirm["battle"]["phase"], GamePhase.PLAYER_ACTION_WAIT.value)
        self.assertEqual(eng.get_snapshot().phase, GamePhase.PLAYER_ACTION_WAIT)

    def test_REQ_006_fast_sign_bonus_on_early_hold_and_not_on_zero_second_match(self) -> None:
        """REQ-006: Remaining > 0 continuous match passes fast_dodge=True; 0s match passes fast_dodge=False (AC-006-2, CR-001)."""
        clf = FakeClassifier(default_pose=PoseId.GUARD)
        ctrl, _, _, _, eng = _make_controller(classifier=clf)
        ctrl.startup()
        ctrl.handle_command("start_game")

        frame = np.zeros((48, 64, 3), dtype=np.uint8)
        # Execute GUARD -> PLAYER_ACTION_WAIT (2.0s) -> ENEMY_ATTACK_ANNOUNCE (1.5s) -> ENEMY_DODGE (enemy 1)
        ctrl.process_frame(frame, now=0.0)
        ctrl.process_frame(frame, now=2.5)
        ctrl.process_frame(frame, now=4.5)
        state = ctrl.process_frame(frame, now=6.0)
        self.assertEqual(state["battle"]["phase"], GamePhase.ENEMY_DODGE.value)

        # Case 1: Early 2.5s continuous match while remaining > 0 -> Fast Sign Bonus (+1 HP, +2 MP)
        eng._player.hp = 20
        eng._player.mp = 10
        target1 = PoseId(state["battle"]["dodge_prompt"]["target_pose"])
        clf.default_pose = target1
        ctrl.process_frame(frame, now=6.5)  # remaining = 4.5, hold start
        state_after_1 = ctrl.process_frame(frame, now=9.0)  # remaining = 2.0 > 0, hold = 2.5s
        self.assertEqual(state_after_1["battle"]["player"]["hp"], 21)
        self.assertEqual(state_after_1["battle"]["player"]["mp"], 12)
        self.assertTrue(
            any("Fast Sign Bonus" in log for log in state_after_1["battle"]["logs"])
        )

        # Enemy 2 enters ENEMY_ATTACK_ANNOUNCE -> 1.5s -> ENEMY_DODGE
        self.assertEqual(state_after_1["battle"]["phase"], GamePhase.ENEMY_ATTACK_ANNOUNCE.value)
        state_e2 = ctrl.process_frame(frame, now=10.5)
        self.assertEqual(state_e2["battle"]["phase"], GamePhase.ENEMY_DODGE.value)

        # Case 2: 2.5s hold completes exactly at remaining == 0.0 -> fast_dodge=False (no bonus)
        eng._player.hp = 20
        eng._player.mp = 10
        bonus_logs_before = sum(
            1 for log in eng.get_snapshot().logs if "Fast Sign Bonus" in log
        )
        target2 = PoseId(state_e2["battle"]["dodge_prompt"]["target_pose"])
        clf.default_pose = None
        ctrl.process_frame(frame, now=13.0)  # remaining = 2.5
        clf.default_pose = target2
        ctrl.process_frame(frame, now=13.0)  # hold start at remaining = 2.5
        state_after_2 = ctrl.process_frame(frame, now=15.5)  # remaining = 0.0, hold = 2.5s
        # Round ends -> player turn start MP +10 (so MP = 20, NOT 22; HP = 20, NOT 21)
        self.assertEqual(state_after_2["battle"]["phase"], GamePhase.PLAYER_TURN.value)
        self.assertEqual(state_after_2["battle"]["player"]["hp"], 20)
        self.assertEqual(state_after_2["battle"]["player"]["mp"], 20)
        bonus_logs_after = sum(
            1 for log in state_after_2["battle"]["logs"] if "Fast Sign Bonus" in log
        )
        self.assertEqual(bonus_logs_after, bonus_logs_before)

    def test_REQ_005_REQ_008_REQ_009_player_action_wait_2_0s_and_ignores_poses(self) -> None:
        """REQ-005, REQ-008, REQ-009: PLAYER_ACTION_WAIT waits 2.0s, ignores poses, and transitions to enemy/wave/lose (CR-002)."""
        clf = FakeClassifier(default_pose=PoseId.PEACE)
        ctrl, _, _, _, eng = _make_controller(classifier=clf)
        ctrl.startup()
        ctrl.handle_command("start_game")

        frame = np.zeros((48, 64, 3), dtype=np.uint8)
        ctrl.process_frame(frame, now=0.0)
        st = ctrl.process_frame(frame, now=2.5)
        self.assertEqual(st["battle"]["phase"], GamePhase.PLAYER_ACTION_WAIT.value)
        enemy_hp_after_attack = st["battle"]["enemies"][0]["hp"]

        # At 1.9s (now=4.4), still waiting; continuous PEACE pose must not trigger another attack or advance hold
        st_mid = ctrl.process_frame(frame, now=4.4)
        self.assertEqual(st_mid["battle"]["phase"], GamePhase.PLAYER_ACTION_WAIT.value)
        self.assertEqual(st_mid["battle"]["enemies"][0]["hp"], enemy_hp_after_attack)
        self.assertEqual(st_mid["hold_elapsed"], 0.0)

        # At 2.0s (now=4.5), transitions to ENEMY_ATTACK_ANNOUNCE
        st_done = ctrl.process_frame(frame, now=4.5)
        self.assertEqual(st_done["battle"]["phase"], GamePhase.ENEMY_ATTACK_ANNOUNCE.value)

        # Also verify poison-induced player HP == 0 waits 2.0s before RESULT_LOSE
        ctrl2, _, _, _, eng2 = _make_controller(classifier=FakeClassifier(default_pose=PoseId.PHONE))
        ctrl2.startup()
        ctrl2.handle_command("start_game")
        eng2._player.hp = 1
        eng2._player.statuses.append(StatusEffect(StatusType.POISON, 2))
        ctrl2.process_frame(frame, now=0.0)
        st_poison = ctrl2.process_frame(frame, now=2.5)
        self.assertEqual(st_poison["battle"]["player"]["hp"], 0)
        self.assertEqual(st_poison["battle"]["phase"], GamePhase.PLAYER_ACTION_WAIT.value)
        self.assertEqual(st_poison["screen"], ScreenState.BATTLE.value)

        st_poison_mid = ctrl2.process_frame(frame, now=4.4)
        self.assertEqual(st_poison_mid["screen"], ScreenState.BATTLE.value)

        st_poison_lose = ctrl2.process_frame(frame, now=4.5)
        self.assertEqual(st_poison_lose["battle"]["phase"], GamePhase.LOSE.value)
        self.assertEqual(st_poison_lose["screen"], ScreenState.RESULT_LOSE.value)
        self.assertIsNone(st_poison_lose["current_bgm"])

    def test_REQ_006_enemy_attack_announce_1_5s_and_ignores_poses(self) -> None:
        """REQ-006: ENEMY_ATTACK_ANNOUNCE hides dodge_prompt for 1.5s and ignores pose input until ENEMY_DODGE (AC-006-1, CR-002)."""
        clf = FakeClassifier(default_pose=PoseId.GUARD)
        ctrl, _, _, _, _ = _make_controller(classifier=clf)
        ctrl.startup()
        ctrl.handle_command("start_game")

        frame = np.zeros((48, 64, 3), dtype=np.uint8)
        ctrl.process_frame(frame, now=0.0)
        ctrl.process_frame(frame, now=2.5)  # -> PLAYER_ACTION_WAIT
        st_ann = ctrl.process_frame(frame, now=4.5)  # -> ENEMY_ATTACK_ANNOUNCE
        self.assertEqual(st_ann["battle"]["phase"], GamePhase.ENEMY_ATTACK_ANNOUNCE.value)
        self.assertIsNone(st_ann["battle"]["dodge_prompt"])

        # During 1.5s announce wait, holding a pose must not advance hold or start dodge early
        clf.default_pose = PoseId.PEACE
        st_mid = ctrl.process_frame(frame, now=5.9)
        self.assertEqual(st_mid["battle"]["phase"], GamePhase.ENEMY_ATTACK_ANNOUNCE.value)
        self.assertIsNone(st_mid["battle"]["dodge_prompt"])
        self.assertEqual(st_mid["hold_elapsed"], 0.0)

        # At 1.5s (now=6.0), ENEMY_DODGE begins with 5.0s timer and reset hold
        st_dodge = ctrl.process_frame(frame, now=6.0)
        self.assertEqual(st_dodge["battle"]["phase"], GamePhase.ENEMY_DODGE.value)
        self.assertIsNotNone(st_dodge["battle"]["dodge_prompt"])
        self.assertAlmostEqual(
            st_dodge["battle"]["dodge_prompt"]["remaining_seconds"], 5.0, places=2
        )
        self.assertEqual(st_dodge["hold_elapsed"], 0.0)

    def test_REQ_006_enemy_non_attack_wait_1_0s_applies_effect_and_se_after_delay(self) -> None:
        """REQ-006: ENEMY_ACTION_WAIT waits 1.0s before applying non-attack SE/effect and ignores poses (AC-006-4, CR-002)."""
        patterns = {
            Difficulty.EASY: [[["golem_07"], ["slime_01"], ["slime_01"]]],
            Difficulty.NORMAL: [[["golem_07"], ["slime_01"], ["slime_01"]]],
            Difficulty.HARD: [[["golem_07"], ["slime_01"], ["slime_01"]]],
        }
        eng = BattleEngine(self._non_attack_monsters(), patterns, rng=random.Random(1))
        clf = FakeClassifier(default_pose=PoseId.PHONE)
        ctrl, _, _, _, _ = _make_controller(classifier=clf, engine=eng)
        ctrl.startup()
        ctrl.handle_command("start_game")

        frame = np.zeros((48, 64, 3), dtype=np.uint8)
        ctrl.process_frame(frame, now=0.0)
        ctrl.process_frame(frame, now=2.5)  # PHONE -> PLAYER_ACTION_WAIT (buff SE for player)
        st_wait = ctrl.process_frame(frame, now=4.5)  # -> ENEMY_ACTION_WAIT (golem announces 守りがため)
        self.assertEqual(st_wait["battle"]["phase"], GamePhase.ENEMY_ACTION_WAIT.value)
        self.assertEqual(st_wait["battle"]["enemies"][0]["statuses"], [])
        se_count_before = len(st_wait["se_events"])

        # At 0.9s (now=5.4), effect and SE are still not applied and poses are ignored
        clf.default_pose = PoseId.PEACE
        st_mid = ctrl.process_frame(frame, now=5.4)
        self.assertEqual(st_mid["battle"]["phase"], GamePhase.ENEMY_ACTION_WAIT.value)
        self.assertEqual(st_mid["battle"]["enemies"][0]["statuses"], [])
        self.assertEqual(len(st_mid["se_events"]), se_count_before)
        self.assertEqual(st_mid["hold_elapsed"], 0.0)

        # At 1.0s (now=5.5), effect & SE apply and turn returns to PLAYER_TURN
        st_done = ctrl.process_frame(frame, now=5.5)
        self.assertEqual(st_done["battle"]["phase"], GamePhase.PLAYER_TURN.value)
        self.assertGreater(len(st_done["se_events"]), se_count_before)
        self.assertEqual(st_done["se_events"][-1]["name"], "buff")
        self.assertTrue(
            any(
                s["status_type"] == StatusType.DEF_UP.value
                for s in st_done["battle"]["enemies"][0]["statuses"]
            )
        )

    def test_REQ_006_demon_king_triple_attack_waits_1_5s_only_before_first_hit(self) -> None:
        """REQ-006: Demon King 3-hit combo waits 1.5s before hit 1 only; hits 2 and 3 start immediately (AC-006-1, CR-002)."""
        patterns = {
            Difficulty.EASY: [[["demon_king_17"], ["demon_king_17"], ["demon_king_17"]]],
            Difficulty.NORMAL: [[["demon_king_17"], ["demon_king_17"], ["demon_king_17"]]],
            Difficulty.HARD: [[["demon_king_17"], ["demon_king_17"], ["demon_king_17"]]],
        }
        eng = BattleEngine(self._demon_king_monsters(), patterns, rng=random.Random(7))
        clf = FakeClassifier(default_pose=PoseId.PHONE)
        ctrl, _, _, _, _ = _make_controller(classifier=clf, engine=eng)
        ctrl.startup()
        ctrl.handle_command("start_game")
        eng._enemies[0].hp = 1  # Force "終末世界、独り。" 100%

        frame = np.zeros((48, 64, 3), dtype=np.uint8)
        ctrl.process_frame(frame, now=0.0)
        ctrl.process_frame(frame, now=2.5)  # -> PLAYER_ACTION_WAIT
        st_ann = ctrl.process_frame(frame, now=4.5)  # -> ENEMY_ATTACK_ANNOUNCE
        self.assertEqual(st_ann["battle"]["phase"], GamePhase.ENEMY_ATTACK_ANNOUNCE.value)
        self.assertIsNone(st_ann["battle"]["dodge_prompt"])

        # 1.4s -> still announcing
        st_ann_mid = ctrl.process_frame(frame, now=5.9)
        self.assertEqual(st_ann_mid["battle"]["phase"], GamePhase.ENEMY_ATTACK_ANNOUNCE.value)

        # 1.5s -> Hit 1 ENEMY_DODGE begins
        st_hit1 = ctrl.process_frame(frame, now=6.0)
        self.assertEqual(st_hit1["battle"]["phase"], GamePhase.ENEMY_DODGE.value)
        self.assertEqual(st_hit1["battle"]["dodge_prompt"]["hit_index"], 1)
        self.assertEqual(st_hit1["battle"]["dodge_prompt"]["total_hits"], 3)

        # Dodge Hit 1 -> Hit 2 starts IMMEDIATELY in ENEMY_DODGE (no 1.5s announce wait)
        target1 = PoseId(st_hit1["battle"]["dodge_prompt"]["target_pose"])
        clf.default_pose = target1
        ctrl.process_frame(frame, now=6.5)
        st_hit2 = ctrl.process_frame(frame, now=9.0)
        self.assertEqual(st_hit2["battle"]["phase"], GamePhase.ENEMY_DODGE.value)
        self.assertEqual(st_hit2["battle"]["dodge_prompt"]["hit_index"], 2)
        self.assertAlmostEqual(
            st_hit2["battle"]["dodge_prompt"]["remaining_seconds"], 5.0, places=2
        )

        # Dodge Hit 2 -> Hit 3 starts IMMEDIATELY in ENEMY_DODGE (no 1.5s announce wait)
        target2 = PoseId(st_hit2["battle"]["dodge_prompt"]["target_pose"])
        clf.default_pose = target2
        ctrl.process_frame(frame, now=9.5)
        st_hit3 = ctrl.process_frame(frame, now=12.0)
        self.assertEqual(st_hit3["battle"]["phase"], GamePhase.ENEMY_DODGE.value)
        self.assertEqual(st_hit3["battle"]["dodge_prompt"]["hit_index"], 3)
        self.assertAlmostEqual(
            st_hit3["battle"]["dodge_prompt"]["remaining_seconds"], 5.0, places=2
        )

    def test_REQ_003_REQ_004_REQ_005_REQ_006_transition_timers_pause_on_modals_and_camera_error(self) -> None:
        """REQ-003, REQ-004, REQ-005, REQ-006: 2.0s/1.5s/1.0s transition timers pause during help, settings, and camera error (CR-002)."""
        frame = np.zeros((48, 64, 3), dtype=np.uint8)

        # 1. Pause PLAYER_ACTION_WAIT (2.0s) via BATTLE_HELP
        clf1 = FakeClassifier(default_pose=PoseId.GUARD)
        ctrl1, _, _, trk1, _ = _make_controller(classifier=clf1)
        ctrl1.startup()
        ctrl1.handle_command("start_game")
        ctrl1.process_frame(frame, now=0.0)
        ctrl1.process_frame(frame, now=2.5)  # PLAYER_ACTION_WAIT (2.0s remaining)
        ctrl1.process_frame(frame, now=3.5)  # 1.0s elapsed, 1.0s remaining

        ctrl1.handle_command("open_help")
        ctrl1.process_frame(frame, now=20.0)  # Must remain paused
        self.assertEqual(ctrl1.get_state()["battle"]["phase"], GamePhase.PLAYER_ACTION_WAIT.value)
        ctrl1.handle_command("close_help")
        self.assertIsNone(trk1.get_state().current_pose)

        # First frame after resume re-anchors clock; still 1.0s remaining
        st_r1 = ctrl1.process_frame(frame, now=21.0)
        self.assertEqual(st_r1["battle"]["phase"], GamePhase.PLAYER_ACTION_WAIT.value)
        st_r2 = ctrl1.process_frame(frame, now=21.9)
        self.assertEqual(st_r2["battle"]["phase"], GamePhase.PLAYER_ACTION_WAIT.value)
        st_r3 = ctrl1.process_frame(frame, now=22.0)  # +1.0s after resume -> transitions
        self.assertEqual(st_r3["battle"]["phase"], GamePhase.ENEMY_ATTACK_ANNOUNCE.value)

        # 2. Pause ENEMY_ATTACK_ANNOUNCE (1.5s) via BATTLE_SETTINGS
        ctrl1.process_frame(frame, now=22.5)  # 0.5s elapsed, 1.0s remaining
        ctrl1.handle_command("open_settings")
        ctrl1.process_frame(frame, now=40.0)
        self.assertEqual(ctrl1.get_state()["battle"]["phase"], GamePhase.ENEMY_ATTACK_ANNOUNCE.value)
        ctrl1.handle_command("close_settings")

        st_s1 = ctrl1.process_frame(frame, now=41.0)  # re-anchors
        self.assertEqual(st_s1["battle"]["phase"], GamePhase.ENEMY_ATTACK_ANNOUNCE.value)
        st_s2 = ctrl1.process_frame(frame, now=41.9)
        self.assertEqual(st_s2["battle"]["phase"], GamePhase.ENEMY_ATTACK_ANNOUNCE.value)
        st_s3 = ctrl1.process_frame(frame, now=42.0)  # +1.0s -> ENEMY_DODGE
        self.assertEqual(st_s3["battle"]["phase"], GamePhase.ENEMY_DODGE.value)

        # 3. Pause ENEMY_ACTION_WAIT (1.0s) via BATTLE_CAMERA_ERROR
        patterns = {
            Difficulty.EASY: [[["golem_07"], ["slime_01"], ["slime_01"]]],
            Difficulty.NORMAL: [[["golem_07"], ["slime_01"], ["slime_01"]]],
            Difficulty.HARD: [[["golem_07"], ["slime_01"], ["slime_01"]]],
        }
        cam2 = FakeCamera()
        eng2 = BattleEngine(self._non_attack_monsters(), patterns, rng=random.Random(1))
        ctrl2, _, _, _, _ = _make_controller(
            camera=cam2, classifier=FakeClassifier(default_pose=PoseId.PHONE), engine=eng2
        )
        ctrl2.startup()
        ctrl2.handle_command("start_game")
        ctrl2.process_frame(frame, now=0.0)
        ctrl2.process_frame(frame, now=2.5)  # PLAYER_ACTION_WAIT
        ctrl2.process_frame(frame, now=4.5)  # ENEMY_ACTION_WAIT (1.0s)
        ctrl2.process_frame(frame, now=5.0)  # 0.5s elapsed, 0.5s remaining

        # Simulate camera error transition (same path as background loop CameraError)
        with ctrl2._lock:
            ctrl2._screen = ScreenState.BATTLE_CAMERA_ERROR
            ctrl2._pause_battle_timers()
        ctrl2.process_frame(frame, now=30.0)
        self.assertEqual(ctrl2.get_state()["battle"]["phase"], GamePhase.ENEMY_ACTION_WAIT.value)

        st_retry = ctrl2.handle_command("retry_camera")
        self.assertEqual(st_retry["screen"], ScreenState.BATTLE.value)
        st_c1 = ctrl2.process_frame(frame, now=31.0)  # re-anchors
        self.assertEqual(st_c1["battle"]["phase"], GamePhase.ENEMY_ACTION_WAIT.value)
        st_c2 = ctrl2.process_frame(frame, now=31.4)
        self.assertEqual(st_c2["battle"]["phase"], GamePhase.ENEMY_ACTION_WAIT.value)
        st_c3 = ctrl2.process_frame(frame, now=31.5)  # +0.5s -> resolved -> PLAYER_TURN
        self.assertEqual(st_c3["battle"]["phase"], GamePhase.PLAYER_TURN.value)

    def test_REQ_001_REQ_002_REQ_004_REQ_008_REQ_009_title_settings_bgm_toggle_and_current_bgm(self) -> None:
        """REQ-001, REQ-002, REQ-004, REQ-008, REQ-009: TITLE_SETTINGS/BATTLE_SETTINGS toggle_bgm and current_bgm rules (CR-004)."""
        # Startup error -> current_bgm is None
        with tempfile.TemporaryDirectory() as tmp:
            ctrl_err, _, _, _, _ = _make_controller(data_dir=Path(tmp), use_real_loader=True)
            self.assertFalse(ctrl_err.startup())
            err_state = ctrl_err.get_state()
            self.assertEqual(err_state["screen"], ScreenState.STARTUP_ERROR.value)
            self.assertIsNone(err_state["current_bgm"])

        ctrl, _, _, _, eng = _make_controller()
        self.assertTrue(ctrl.startup())
        st = ctrl.get_state()
        self.assertTrue(st["bgm_enabled"])
        self.assertEqual(st["current_bgm"], "BGM_Title.mp3")

        # toggle_bgm outside settings screens is ignored
        st = ctrl.handle_command("toggle_bgm")
        self.assertTrue(st["bgm_enabled"])
        self.assertEqual(st["current_bgm"], "BGM_Title.mp3")

        # TITLE_HELP keeps title BGM
        st = ctrl.handle_command("open_help")
        self.assertEqual(st["screen"], ScreenState.TITLE_HELP.value)
        self.assertEqual(st["current_bgm"], "BGM_Title.mp3")
        ctrl.handle_command("close_help")

        # TITLE -> open_settings -> TITLE_SETTINGS, toggle_bgm / toggle_mute work, unrelated commands ignored
        st = ctrl.handle_command("open_settings")
        self.assertEqual(st["screen"], ScreenState.TITLE_SETTINGS.value)
        self.assertEqual(st["current_bgm"], "BGM_Title.mp3")

        st = ctrl.handle_command("start_game")
        self.assertEqual(st["screen"], ScreenState.TITLE_SETTINGS.value)

        st = ctrl.handle_command("toggle_mute")
        self.assertTrue(st["muted"])
        st = ctrl.handle_command("toggle_mute")
        self.assertFalse(st["muted"])

        st = ctrl.handle_command("toggle_bgm")
        self.assertFalse(st["bgm_enabled"])
        self.assertIsNone(st["current_bgm"])

        st = ctrl.handle_command("toggle_bgm")
        self.assertTrue(st["bgm_enabled"])
        self.assertEqual(st["current_bgm"], "BGM_Title.mp3")

        st = ctrl.handle_command("close_settings")
        self.assertEqual(st["screen"], ScreenState.TITLE.value)
        self.assertEqual(st["current_bgm"], "BGM_Title.mp3")

        # Difficulty x Wave (1, 2 -> Battle; 3 -> Boss) and battle modal screens
        expected_bgm = (
            ("easy", "BGM_Battle_Easy.mp3", "BGM_Boss_Easy.mp3"),
            ("normal", "BGM_Battle_Normal.mp3", "BGM_Boss_Normal.mp3"),
            ("hard", "BGM_Battle_Hard.mp3", "BGM_Boss_Hard.mp3"),
        )
        for diff, battle_bgm, boss_bgm in expected_bgm:
            with self.subTest(difficulty=diff):
                ctrl.handle_command("set_difficulty", {"difficulty": diff})
                st = ctrl.handle_command("start_game")
                self.assertEqual(st["screen"], ScreenState.BATTLE.value)
                self.assertEqual(st["current_bgm"], battle_bgm)

                # Wave 2 still uses battle_bgm
                eng._wave_index = 2
                self.assertEqual(ctrl.get_state()["current_bgm"], battle_bgm)

                # BATTLE_HELP / BATTLE_SETTINGS / BATTLE_CAMERA_ERROR keep current battle BGM
                self.assertEqual(ctrl.handle_command("open_help")["current_bgm"], battle_bgm)
                ctrl.handle_command("close_help")
                self.assertEqual(ctrl.handle_command("open_settings")["current_bgm"], battle_bgm)

                # toggle_bgm in BATTLE_SETTINGS turns BGM off and back on
                self.assertIsNone(ctrl.handle_command("toggle_bgm")["current_bgm"])
                self.assertFalse(ctrl.get_state()["bgm_enabled"])
                self.assertEqual(ctrl.handle_command("toggle_bgm")["current_bgm"], battle_bgm)
                self.assertTrue(ctrl.get_state()["bgm_enabled"])
                ctrl.handle_command("close_settings")

                # Wave 3 uses boss_bgm
                eng._wave_index = 3
                self.assertEqual(ctrl.get_state()["current_bgm"], boss_bgm)

                # BATTLE_CAMERA_ERROR on Wave 3 keeps boss_bgm
                with ctrl._lock:
                    ctrl._screen = ScreenState.BATTLE_CAMERA_ERROR
                self.assertEqual(ctrl.get_state()["current_bgm"], boss_bgm)
                ctrl.handle_command("retry_camera")

                # RESULT_WIN plays Victory.wav when BGM is enabled (CR-006)
                eng._phase = GamePhase.WIN
                ctrl._sync_screen_with_battle_phase()
                st_win = ctrl.get_state()
                self.assertEqual(st_win["screen"], ScreenState.RESULT_WIN.value)
                self.assertEqual(st_win["current_bgm"], "Victory.wav")

                # Return to title switches from Victory.wav to BGM_Title.mp3
                st_back = ctrl.handle_command("return_title")
                self.assertEqual(st_back["screen"], ScreenState.TITLE.value)
                self.assertEqual(st_back["current_bgm"], "BGM_Title.mp3")

        # RESULT_LOSE stops BGM and return_title respects bgm_enabled=False
        ctrl.handle_command("start_game")
        ctrl.handle_command("open_settings")
        ctrl.handle_command("toggle_bgm")  # bgm_enabled = False
        ctrl.handle_command("close_settings")
        eng._phase = GamePhase.LOSE
        ctrl._sync_screen_with_battle_phase()
        self.assertEqual(ctrl.get_state()["screen"], ScreenState.RESULT_LOSE.value)
        self.assertIsNone(ctrl.get_state()["current_bgm"])
        st_title_off = ctrl.handle_command("return_title")
        self.assertEqual(st_title_off["screen"], ScreenState.TITLE.value)
        self.assertFalse(st_title_off["bgm_enabled"])
        self.assertIsNone(st_title_off["current_bgm"])


class TestBattleWebServerT014(unittest.TestCase):
    """T-014: ThreadingHTTPServer API, asset serving, and MJPEG stream (DES-010)."""

    def _start_test_server(
        self, ctrl: GameSessionController
    ) -> tuple[Any, threading.Thread, str]:
        server = create_server(ctrl, host="127.0.0.1", port=0)
        port = server.server_address[1]
        thread = threading.Thread(
            target=server.serve_forever,
            kwargs={"poll_interval": 0.05},
            daemon=True,
        )
        thread.start()
        return server, thread, f"http://127.0.0.1:{port}"

    def test_REQ_001_REQ_004_NFR_001_NFR_002_get_api_state_and_post_command(self) -> None:
        """REQ-001, REQ-004, NFR-001, NFR-002: GET /api/state and POST /api/command return JSON and update state."""
        ctrl, _, _, _, _ = _make_controller()
        ctrl.startup()
        server, thread, base_url = self._start_test_server(ctrl)
        try:
            with urllib.request.urlopen(f"{base_url}/api/state", timeout=3.0) as resp:
                self.assertEqual(resp.status, 200)
                self.assertIn("application/json", resp.headers.get("Content-Type", ""))
                data = json.loads(resp.read().decode("utf-8"))
                self.assertEqual(data["screen"], ScreenState.TITLE.value)
                self.assertEqual(data["difficulty"], Difficulty.NORMAL.value)

            req = urllib.request.Request(
                f"{base_url}/api/command",
                data=json.dumps(
                    {"command": "set_difficulty", "payload": {"difficulty": "hard"}}
                ).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=3.0) as resp:
                self.assertEqual(resp.status, 200)
                updated = json.loads(resp.read().decode("utf-8"))
                self.assertEqual(updated["difficulty"], Difficulty.HARD.value)

            bad_req = urllib.request.Request(
                f"{base_url}/api/command",
                data=b"{invalid json",
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with self.assertRaises(urllib.error.HTTPError) as ctx:
                urllib.request.urlopen(bad_req, timeout=3.0)
            self.assertEqual(ctx.exception.code, 400)
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2.0)

    def test_REQ_001_NFR_003_assets_serving_and_traversal_protection(self) -> None:
        """REQ-001, NFR-003: GET /assets/... serves files and blocks directory traversal."""
        ctrl, _, _, _, _ = _make_controller()
        ctrl.startup()
        server, thread, base_url = self._start_test_server(ctrl)
        port = server.server_address[1]
        try:
            with urllib.request.urlopen(
                f"{base_url}/assets/hand_sign/hand_peace.jpg", timeout=3.0
            ) as resp:
                self.assertEqual(resp.status, 200)
                self.assertGreater(len(resp.read()), 100)

            with urllib.request.urlopen(
                f"{base_url}/assets/se/attack.wav", timeout=3.0
            ) as resp:
                self.assertEqual(resp.status, 200)
                wav_bytes = resp.read()
                self.assertTrue(wav_bytes.startswith(b"RIFF"))

            for bad_path in ("/assets/../../AGENTS.md", "/assets/%2e%2e/AGENTS.md"):
                conn = http.client.HTTPConnection("127.0.0.1", port, timeout=3.0)
                try:
                    conn.request("GET", bad_path)
                    resp = conn.getresponse()
                    resp.read()
                    self.assertIn(resp.status, (403, 404))
                finally:
                    conn.close()
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2.0)

    def test_REQ_004_NFR_004_video_feed_mjpeg_stream(self) -> None:
        """REQ-004, NFR-004: GET /video_feed returns MJPEG multipart header and JPEG frames."""
        ctrl, _, _, _, _ = _make_controller()
        ctrl.startup()
        ctrl.handle_command("start_game")
        ctrl.process_frame(np.zeros((48, 64, 3), dtype=np.uint8), now=1.0)
        server, thread, _ = self._start_test_server(ctrl)
        port = server.server_address[1]
        try:
            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=3.0)
            try:
                conn.request("GET", "/video_feed")
                resp = conn.getresponse()
                self.assertEqual(resp.status, 200)
                ctype = resp.getheader("Content-Type", "")
                self.assertIn("multipart/x-mixed-replace", ctype)
                self.assertIn("boundary=frame", ctype)
                chunk = resp.read(256)
                self.assertIn(b"--frame", chunk)
                self.assertIn(b"image/jpeg", chunk)
                self.assertIn(b"\xff\xd8", chunk)
            finally:
                conn.close()
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2.0)

    def test_REQ_001_NFR_003_run_app_returns_1_on_startup_failure(self) -> None:
        """REQ-001, NFR-003: run_app() returns exit code 1 when required assets are missing."""
        with tempfile.TemporaryDirectory() as tmp:
            code = run_app(
                host="127.0.0.1",
                port=0,
                open_browser=False,
                data_dir=Path(tmp),
            )
            self.assertEqual(code, 1)


class TestBrowserUIT015(unittest.TestCase):
    """T-015: Static delivery and browser UI structure checks (DES-010)."""

    def test_REQ_001_REQ_004_static_files_served_with_correct_content_types(self) -> None:
        """REQ-001, REQ-004: Static UI assets return their expected MIME types and video supports byte ranges."""
        ctrl, _, _, _, _ = _make_controller()
        ctrl.startup()
        server = create_server(ctrl, host="127.0.0.1", port=0)
        port = server.server_address[1]
        thread = threading.Thread(
            target=server.serve_forever,
            kwargs={"poll_interval": 0.05},
            daemon=True,
        )
        thread.start()
        base_url = f"http://127.0.0.1:{port}"
        try:
            for path, expected_mime in (
                ("/", "text/html"),
                ("/static/style.css", "text/css"),
                ("/static/app.js", "javascript"),
                ("/static/VictorySign_background.mp4", "video/mp4"),
            ):
                with self.subTest(path=path):
                    with urllib.request.urlopen(f"{base_url}{path}", timeout=3.0) as resp:
                        self.assertEqual(resp.status, 200)
                        self.assertIn(expected_mime, resp.headers.get("Content-Type", ""))
                        self.assertGreater(len(resp.read()), 0)

            video_url = f"{base_url}/static/VictorySign_background.mp4"
            video_path = REPO_ROOT / "app" / "static" / "VictorySign_background.mp4"
            request = urllib.request.Request(video_url, headers={"Range": "bytes=0-1"})
            with urllib.request.urlopen(request, timeout=3.0) as resp:
                self.assertEqual(resp.status, 206)
                self.assertEqual(
                    resp.headers["Content-Range"], f"bytes 0-1/{video_path.stat().st_size}"
                )
                with video_path.open("rb") as video_file:
                    self.assertEqual(resp.read(), video_file.read(2))
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2.0)

    def test_REQ_001_to_REQ_009_ui_html_contains_required_screens_and_6_regions(self) -> None:
        """REQ-001..REQ-009: index.html includes title, 6 battle regions, modals, and error/result overlays."""
        static_dir = REPO_ROOT / "app" / "static"
        html = (static_dir / "index.html").read_text(encoding="utf-8")
        for marker in (
            "Victory Sign",
            'id="background-video"',
            "autoplay muted loop playsinline",
            'src="/static/VictorySign_background.mp4"',
            "ゲーム開始",
            "難易度設定",
            "操作方法の確認",
            "region-target-pose",
            "region-recognized-pose",
            "region-game",
            "region-camera",
            "region-dialog",
            "region-player-status",
            "modal-help",
            "modal-settings",
            "overlay-camera-error",
            "overlay-result",
            "screen-startup-error",
        ):
            self.assertIn(marker, html)
        self.assertNotIn('<button id="dodge-inline-card"', html)
        self.assertNotIn('<button type="button" class="skill-chip"', html)
        self.assertNotIn('id="btn-toggle-dialog"', html)

    def test_REQ_001_to_REQ_009_ui_js_contains_api_endpoints_se_and_keyboard_bindings(self) -> None:
        """REQ-001..REQ-009: app.js wires /api/state, /api/command, /video_feed, /assets/se/, and keyboard controls."""
        static_dir = REPO_ROOT / "app" / "static"
        js = (static_dir / "app.js").read_text(encoding="utf-8")
        for marker in (
            "/api/state",
            "/api/command",
            "/video_feed",
            "/assets/se/",
            "Enter",
            "Escape",
            "ArrowLeft",
            "ArrowRight",
        ):
            self.assertIn(marker, js)
        self.assertNotIn("trigger_pose", js)


class TestBattleWebServerAndUIT025(unittest.TestCase):
    """T-025: BGM HTTP delivery and browser UI updates for CR-001..CR-005 (DES-010)."""

    def _start_test_server(
        self, ctrl: GameSessionController
    ) -> tuple[Any, threading.Thread, str]:
        server = create_server(ctrl, host="127.0.0.1", port=0)
        port = server.server_address[1]
        thread = threading.Thread(
            target=server.serve_forever,
            kwargs={"poll_interval": 0.05},
            daemon=True,
        )
        thread.start()
        return server, thread, f"http://127.0.0.1:{port}"

    def test_REQ_001_REQ_002_REQ_004_NFR_003_assets_serves_bgm_mp3_with_audio_mpeg(self) -> None:
        """REQ-001, REQ-002, REQ-004, NFR-003: GET /assets/bgm/*.mp3 returns audio/mpeg with range support and traversal protection (CR-004)."""
        ctrl, _, _, _, _ = _make_controller()
        ctrl.startup()
        server, thread, base_url = self._start_test_server(ctrl)
        port = server.server_address[1]
        bgm_files = (
            "BGM_Title.mp3",
            "BGM_Battle_Easy.mp3",
            "BGM_Battle_Normal.mp3",
            "BGM_Battle_Hard.mp3",
            "BGM_Boss_Easy.mp3",
            "BGM_Boss_Normal.mp3",
            "BGM_Boss_Hard.mp3",
        )
        try:
            for filename in bgm_files:
                with self.subTest(bgm=filename):
                    req = urllib.request.Request(
                        f"{base_url}/assets/bgm/{filename}",
                        headers={"Range": "bytes=0-3"},
                    )
                    with urllib.request.urlopen(req, timeout=3.0) as resp:
                        self.assertEqual(resp.status, 206)
                        self.assertEqual(resp.headers.get("Content-Type"), "audio/mpeg")
                        self.assertEqual(resp.headers.get("Accept-Ranges"), "bytes")
                        self.assertEqual(len(resp.read()), 4)

            with urllib.request.urlopen(
                f"{base_url}/assets/bgm/BGM_Title.mp3", timeout=5.0
            ) as resp:
                self.assertEqual(resp.status, 200)
                self.assertEqual(resp.headers.get("Content-Type"), "audio/mpeg")
                self.assertEqual(resp.headers.get("Accept-Ranges"), "bytes")
                self.assertGreater(len(resp.read(64)), 0)

            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=3.0)
            try:
                conn.request("GET", "/assets/bgm/../../AGENTS.md")
                resp = conn.getresponse()
                resp.read()
                self.assertIn(resp.status, (403, 404))
            finally:
                conn.close()
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2.0)

    def test_REQ_004_ui_dedicated_dialog_region_above_player_status_without_toggle(self) -> None:
        """REQ-004: region-dialog removes btn-toggle-dialog and sits directly above region-player-status as always-visible scrollable area (AC-004-1, CR-005)."""
        static_dir = REPO_ROOT / "app" / "static"
        html = (static_dir / "index.html").read_text(encoding="utf-8")
        css = (static_dir / "style.css").read_text(encoding="utf-8")
        js = (static_dir / "app.js").read_text(encoding="utf-8")

        self.assertNotIn("btn-toggle-dialog", html)
        self.assertNotIn("dialog-empty", html)
        dialog_pos = html.find('id="region-dialog"')
        player_pos = html.find('id="region-player-status"')
        self.assertGreater(dialog_pos, 0)
        self.assertGreater(player_pos, dialog_pos)

        self.assertIn('"camera dialog"', css)
        self.assertIn('"camera player"', css)
        self.assertLess(css.find('"camera dialog"'), css.find('"camera player"'))
        self.assertIn("grid-area: dialog;", css)
        self.assertNotIn(".dialog-toggle-btn", css)
        self.assertNotIn(".dialog-expanded", css)
        logs_block_start = css.find(".battle-logs {")
        self.assertGreater(logs_block_start, 0)
        logs_block_end = css.find("}", logs_block_start)
        logs_block = css[logs_block_start:logs_block_end]
        self.assertIn("overflow-y: auto;", logs_block)

        self.assertNotIn("btn-toggle-dialog", js)
        self.assertNotIn("dialogExpanded", js)

    def test_REQ_001_REQ_004_ui_title_settings_button_and_bgm_toggle_controls(self) -> None:
        """REQ-001, REQ-004: Title screen has settings button, shared settings modal has BGM ON/OFF and SE mute, and Esc toggles title settings (AC-001-2, AC-004-4, CR-004)."""
        static_dir = REPO_ROOT / "app" / "static"
        html = (static_dir / "index.html").read_text(encoding="utf-8")
        js = (static_dir / "app.js").read_text(encoding="utf-8")

        title_start = html.find('id="screen-title"')
        title_end = html.find("</section>", title_start)
        title_html = html[title_start:title_end]
        self.assertIn('id="btn-title-settings"', title_html)
        self.assertIn("設定", title_html)

        settings_start = html.find('id="modal-settings"')
        settings_end = html.find("<!-- Camera Error Overlay -->", settings_start)
        settings_html = html[settings_start:settings_end]
        self.assertIn('id="btn-toggle-bgm"', settings_html)
        self.assertIn('id="btn-toggle-mute"', settings_html)
        self.assertIn("BGM", settings_html)

        for marker in (
            "btn-title-settings",
            "btn-toggle-bgm",
            "toggle_bgm",
            "title_settings",
        ):
            self.assertIn(marker, js)

    def test_REQ_001_REQ_002_REQ_004_REQ_008_REQ_009_ui_js_bgm_loop_switch_stop_and_autoplay_retry(self) -> None:
        """REQ-001, REQ-002, REQ-004, REQ-008, REQ-009: app.js manages HTML5 Audio looping BGM, switching, stopping on null, and retrying on autoplay block (CR-004)."""
        js = (REPO_ROOT / "app" / "static" / "app.js").read_text(encoding="utf-8")
        for marker in (
            "/assets/bgm/",
            "current_bgm",
            "bgm_enabled",
            ".loop = true",
            ".pause()",
            "pendingBgmRetry",
        ):
            self.assertIn(marker, js)

    def test_REQ_003_REQ_005_REQ_006_ui_2_5s_hold_labels_and_fast_sign_bonus_help(self) -> None:
        """REQ-003, REQ-005, REQ-006: UI shows 2.5s hold labels and help modal explains Fast Sign Bonus (AC-003-1, CR-001, CR-003)."""
        static_dir = REPO_ROOT / "app" / "static"
        html = (static_dir / "index.html").read_text(encoding="utf-8")
        js = (static_dir / "app.js").read_text(encoding="utf-8")

        for marker in (
            "2.5秒キープ",
            "0.0s / 2.5s",
            "2.5秒連続",
            "Fast Sign Bonus",
            "HP +1",
            "MP +2",
        ):
            self.assertIn(marker, html)
        for stale in ("3秒キープ", "0.0s / 3.0s", "3秒連続"):
            self.assertNotIn(stale, html)

        self.assertIn("state.hold_required || 2.5", js)
        self.assertNotIn("state.hold_required || 3.0", js)

    def test_REQ_005_REQ_006_ui_js_wait_phases_hide_target_and_timer_during_announce(self) -> None:
        """REQ-005, REQ-006: app.js defines wait phase labels and hides target pose and dodge timer during enemy_attack_announce (AC-006-1, AC-006-4, CR-002)."""
        js = (REPO_ROOT / "app" / "static" / "app.js").read_text(encoding="utf-8")
        for marker in (
            "player_action_wait",
            "enemy_attack_announce",
            "enemy_action_wait",
        ):
            self.assertIn(marker, js)
        self.assertIn('battle.phase === "enemy_dodge"', js)
        self.assertNotIn(
            "const targetPose = dodgePrompt ? dodgePrompt.target_pose : null;", js
        )


class TestVictoryBgmT027(unittest.TestCase):
    """T-027: Victory.wav BGM control and audio/wav Range delivery (CR-006 / DES-009, DES-010)."""

    def _start_test_server(
        self, ctrl: GameSessionController
    ) -> tuple[Any, threading.Thread, str]:
        server = create_server(ctrl, host="127.0.0.1", port=0)
        port = server.server_address[1]
        thread = threading.Thread(
            target=server.serve_forever,
            kwargs={"poll_interval": 0.05},
            daemon=True,
        )
        thread.start()
        return server, thread, f"http://127.0.0.1:{port}"

    def test_REQ_004_REQ_008_REQ_009_victory_bgm_for_result_win_game_phase_win_lose_and_title_return(
        self,
    ) -> None:
        """REQ-004, REQ-008, REQ-009: RESULT_WIN/GamePhase.WIN returns Victory.wav when BGM ON (even if SE muted), None when BGM OFF, RESULT_LOSE is None, and return_title switches to BGM_Title.mp3 (AC-004-4, AC-008-1, AC-008-2, AC-009-1, CR-006)."""
        ctrl, _, _, _, eng = _make_controller()
        self.assertTrue(ctrl.startup())
        ctrl.handle_command("start_game")

        # Mute SE only; BGM remains enabled -> Victory.wav must NOT be muted by SE mute
        ctrl.handle_command("open_settings")
        st_muted = ctrl.handle_command("toggle_mute")
        self.assertTrue(st_muted["muted"])
        self.assertTrue(st_muted["bgm_enabled"])
        ctrl.handle_command("close_settings")

        # GamePhase.WIN while screen is still BATTLE resolves to Victory.wav
        eng._phase = GamePhase.WIN
        st_phase_win = ctrl.get_state()
        self.assertEqual(st_phase_win["screen"], ScreenState.BATTLE.value)
        self.assertEqual(st_phase_win["current_bgm"], "Victory.wav")

        # Synced RESULT_WIN resolves to Victory.wav
        ctrl._sync_screen_with_battle_phase()
        st_result_win = ctrl.get_state()
        self.assertEqual(st_result_win["screen"], ScreenState.RESULT_WIN.value)
        self.assertEqual(st_result_win["current_bgm"], "Victory.wav")

        # Returning to title switches from Victory.wav to BGM_Title.mp3
        st_title = ctrl.handle_command("return_title")
        self.assertEqual(st_title["screen"], ScreenState.TITLE.value)
        self.assertEqual(st_title["current_bgm"], "BGM_Title.mp3")

        # When bgm_enabled == False, both GamePhase.WIN and RESULT_WIN resolve to None
        ctrl.handle_command("open_settings")
        ctrl.handle_command("toggle_bgm")
        self.assertFalse(ctrl.get_state()["bgm_enabled"])
        ctrl.handle_command("close_settings")

        ctrl.handle_command("start_game")
        eng._phase = GamePhase.WIN
        self.assertIsNone(ctrl.get_state()["current_bgm"])
        ctrl._sync_screen_with_battle_phase()
        self.assertEqual(ctrl.get_state()["screen"], ScreenState.RESULT_WIN.value)
        self.assertIsNone(ctrl.get_state()["current_bgm"])
        self.assertIsNone(ctrl.handle_command("return_title")["current_bgm"])

        # Re-enable BGM and verify GamePhase.LOSE / RESULT_LOSE resolve to None, then return_title resumes BGM_Title.mp3
        ctrl.handle_command("open_settings")
        ctrl.handle_command("toggle_bgm")
        self.assertTrue(ctrl.get_state()["bgm_enabled"])
        ctrl.handle_command("close_settings")

        ctrl.handle_command("start_game")
        eng._phase = GamePhase.LOSE
        self.assertIsNone(ctrl.get_state()["current_bgm"])
        ctrl._sync_screen_with_battle_phase()
        self.assertEqual(ctrl.get_state()["screen"], ScreenState.RESULT_LOSE.value)
        self.assertIsNone(ctrl.get_state()["current_bgm"])

        st_after_lose = ctrl.handle_command("return_title")
        self.assertEqual(st_after_lose["screen"], ScreenState.TITLE.value)
        self.assertEqual(st_after_lose["current_bgm"], "BGM_Title.mp3")

    def test_REQ_001_REQ_004_REQ_008_NFR_003_assets_serves_victory_wav_with_audio_wav_and_range(
        self,
    ) -> None:
        """REQ-001, REQ-004, REQ-008, NFR-003: GET /assets/bgm/Victory.wav returns audio/wav with Accept-Ranges and 206 Partial Content (CR-006)."""
        ctrl, _, _, _, _ = _make_controller()
        ctrl.startup()
        server, thread, base_url = self._start_test_server(ctrl)
        victory_path = DATA_DIR / "bgm" / "Victory.wav"
        self.assertTrue(victory_path.is_file())
        file_size = victory_path.stat().st_size
        try:
            # Byte-range request -> 206 Partial Content with audio/wav and Accept-Ranges: bytes
            req = urllib.request.Request(
                f"{base_url}/assets/bgm/Victory.wav",
                headers={"Range": "bytes=0-11"},
            )
            with urllib.request.urlopen(req, timeout=5.0) as resp:
                self.assertEqual(resp.status, 206)
                self.assertEqual(resp.headers.get("Content-Type"), "audio/wav")
                self.assertEqual(resp.headers.get("Accept-Ranges"), "bytes")
                self.assertEqual(
                    resp.headers.get("Content-Range"), f"bytes 0-11/{file_size}"
                )
                header_bytes = resp.read()
                self.assertEqual(len(header_bytes), 12)
                self.assertTrue(header_bytes.startswith(b"RIFF"))
                self.assertEqual(header_bytes[8:12], b"WAVE")

            # Full GET request -> 200 OK with audio/wav and Accept-Ranges: bytes
            with urllib.request.urlopen(
                f"{base_url}/assets/bgm/Victory.wav", timeout=10.0
            ) as resp:
                self.assertEqual(resp.status, 200)
                self.assertEqual(resp.headers.get("Content-Type"), "audio/wav")
                self.assertEqual(resp.headers.get("Accept-Ranges"), "bytes")
                body = resp.read()
                self.assertEqual(len(body), file_size)
                self.assertTrue(body.startswith(b"RIFF"))
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2.0)

    def test_REQ_004_REQ_008_REQ_009_ui_js_sync_bgm_supports_victory_wav_loop_and_independent_of_se_mute(
        self,
    ) -> None:
        """REQ-004, REQ-008, REQ-009: app.js syncBgm plays any current_bgm (including Victory.wav) on loop under bgm_enabled without being muted by SE mute (CR-006)."""
        js = (REPO_ROOT / "app" / "static" / "app.js").read_text(encoding="utf-8")
        sync_start = js.find("function syncBgm(state)")
        self.assertGreater(sync_start, 0)
        sync_end = js.find("function consumeNewVfxEvents", sync_start)
        sync_block = js[sync_start:sync_end]
        self.assertIn("/assets/bgm/${encodeURIComponent(desired)}", sync_block)
        self.assertIn("audio.loop = true;", sync_block)
        self.assertIn("state.bgm_enabled !== false", sync_block)
        self.assertNotIn("state.muted", sync_block)
        self.assertNotIn(".mp3", sync_block)


if __name__ == "__main__":
    unittest.main()
