"""Tests for app.web_app (T-012, T-013, T-014, T-015 / DES-009, DES-010).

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
    trk = tracker if tracker is not None else PoseHoldTracker(hold_seconds=3.0)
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
        tracker=trk,
        engine=eng,
        data_loader=loader,
    )
    return ctrl, cam, clf, trk, eng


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

        # Enter ENEMY_DODGE via engine and ensure trigger_pose does not resolve dodge either
        ctrl._execute_player_pose_with_vfx(PoseId.PEACE, 1.0)
        snap = eng.get_snapshot()
        if snap.phase == GamePhase.ENEMY_DODGE and snap.dodge_prompt is not None:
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

        def _clear_enemy_turn() -> None:
            while eng.get_snapshot().phase == GamePhase.ENEMY_DODGE:
                ctrl._resolve_enemy_dodge_with_vfx(True, 10.0)

        # 1. GUARD -> shield-block
        ctrl._execute_player_pose_with_vfx(PoseId.GUARD, 1.0)
        st_guard = ctrl.get_state()
        self.assertEqual(st_guard["vfx_events"][-1]["effect"], "shield-block")
        self.assertEqual(st_guard["vfx_events"][-1]["target_type"], "player")

        # Enemy dodge fail -> blunt-hit on player if damaged
        if st_guard["battle"]["phase"] == GamePhase.ENEMY_DODGE.value:
            hp_before = st_guard["battle"]["player"]["hp"]
            ctrl._resolve_enemy_dodge_with_vfx(False, 11.0)
            after_fail = ctrl.get_state()
            if after_fail["battle"]["player"]["hp"] < hp_before:
                self.assertEqual(after_fail["vfx_events"][-1]["effect"], "blunt-hit")
                self.assertEqual(after_fail["vfx_events"][-1]["target_type"], "player")
            _clear_enemy_turn()

        # 2. PHONE (charge) -> spell-charge
        ctrl._execute_player_pose_with_vfx(PoseId.PHONE, 2.0)
        st_phone = ctrl.get_state()
        self.assertEqual(st_phone["vfx_events"][-1]["effect"], "spell-charge")
        self.assertEqual(st_phone["vfx_events"][-1]["target_type"], "player")
        _clear_enemy_turn()

        # 3. PEACE -> sword-slash (hit or miss)
        ctrl._execute_player_pose_with_vfx(PoseId.PEACE, 3.0)
        st_peace = ctrl.get_state()
        self.assertEqual(st_peace["vfx_events"][-1]["effect"], "sword-slash")
        self.assertEqual(st_peace["vfx_events"][-1]["target_type"], "enemy")
        # Enemy dodge success -> shield-block
        if st_peace["battle"]["phase"] == GamePhase.ENEMY_DODGE.value:
            ctrl._resolve_enemy_dodge_with_vfx(True, 4.0)
            st_dodge_ok = ctrl.get_state()
            self.assertEqual(st_dodge_ok["vfx_events"][-1]["effect"], "shield-block")
            self.assertEqual(st_dodge_ok["vfx_events"][-1]["target_type"], "player")
        _clear_enemy_turn()

        # 4. PUNCH -> blunt-hit (hit or miss)
        ctrl._execute_player_pose_with_vfx(PoseId.PUNCH, 5.0)
        st_punch = ctrl.get_state()
        self.assertEqual(st_punch["vfx_events"][-1]["effect"], "blunt-hit")
        self.assertEqual(st_punch["vfx_events"][-1]["target_type"], "enemy")
        _clear_enemy_turn()

        # 5. GUN (MP 15) -> arcane-missiles
        eng._player.mp = 100
        ctrl._execute_player_pose_with_vfx(PoseId.GUN, 6.0)
        st_gun = ctrl.get_state()
        self.assertTrue(any(ev["effect"] == "arcane-missiles" for ev in st_gun["vfx_events"]))
        _clear_enemy_turn()

        # 6. HEART (MP 30) -> heal
        eng._player.mp = 100
        ctrl._execute_player_pose_with_vfx(PoseId.HEART, 7.0)
        st_heart = ctrl.get_state()
        self.assertEqual(st_heart["vfx_events"][-1]["effect"], "heal")
        self.assertEqual(st_heart["vfx_events"][-1]["target_type"], "player")
        _clear_enemy_turn()

        # 7. SMASH (MP 90) -> heavy-cleave (+ sword-slash splash when other enemies alive)
        eng._player.mp = 100
        ctrl._execute_player_pose_with_vfx(PoseId.SMASH, 8.0)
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
        """REQ-005: Defeating the last enemy of a wave still emits hit=True, killed=True, damage>0 for that enemy."""
        ctrl, _, _, _, eng = _make_controller()
        ctrl.startup()
        ctrl.handle_command("start_game")

        # Leave only the first enemy alive with 1 HP
        for i, enemy in enumerate(eng._enemies):
            if i == 0:
                enemy.hp = 1
            else:
                enemy.hp = 0
        eng._selected_target_index = 0
        target_id = eng._enemies[0].instance_id
        wave_before = eng.get_snapshot().wave_index

        ctrl._execute_player_pose_with_vfx(PoseId.PEACE, 1.0)
        st = ctrl.get_state()
        self.assertEqual(st["battle"]["wave_index"], wave_before + 1)
        matching = [ev for ev in st["vfx_events"] if ev.get("target_id") == target_id]
        self.assertTrue(matching)
        ev = matching[-1]
        self.assertTrue(ev["hit"])
        self.assertTrue(ev["killed"])
        self.assertEqual(ev["damage"], 1)


class TestGameSessionControllerT013(unittest.TestCase):
    """T-013: Frame processing, 5-second dodge timer, and background loop (DES-009)."""

    def test_REQ_004_REQ_005_process_frame_encodes_jpeg_and_executes_skill_after_3s_hold(self) -> None:
        """REQ-004, REQ-005: process_frame() encodes JPEG and executes skill after 3.0s continuous hold (AC-004-2, AC-005-1)."""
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
        self.assertAlmostEqual(state1["hold_required"], 3.0, places=2)

        state2 = ctrl.process_frame(frame, now=11.5)
        self.assertAlmostEqual(state2["hold_progress"], 0.5, places=2)
        self.assertEqual(eng.get_snapshot().phase, GamePhase.PLAYER_TURN)

        state3 = ctrl.process_frame(frame, now=13.0)
        self.assertLess(state3["battle"]["enemies"][0]["hp"], initial_enemy_hp)
        self.assertEqual(state3["battle"]["phase"], GamePhase.ENEMY_DODGE.value)
        self.assertIsNotNone(state3["battle"]["dodge_prompt"])
        self.assertAlmostEqual(state3["hold_required"], 3.0, places=2)

    def test_REQ_005_process_frame_does_not_execute_under_3s_or_on_pose_switch(self) -> None:
        """REQ-005: Switching pose at 2.9s resets hold and does not execute skill (AC-005-3)."""
        clf = FakeClassifier()
        ctrl, _, _, _, _ = _make_controller(classifier=clf)
        ctrl.startup()
        ctrl.handle_command("start_game")

        frame = np.zeros((48, 64, 3), dtype=np.uint8)
        clf.enqueue(PoseId.PEACE)
        ctrl.process_frame(frame, now=1.0)
        clf.enqueue(PoseId.PEACE)
        state = ctrl.process_frame(frame, now=3.9)
        self.assertEqual(state["battle"]["phase"], GamePhase.PLAYER_TURN.value)

        clf.enqueue(PoseId.PUNCH)
        state = ctrl.process_frame(frame, now=4.0)
        self.assertEqual(state["hold_elapsed"], 0.0)
        self.assertEqual(state["battle"]["phase"], GamePhase.PLAYER_TURN.value)

    def test_REQ_006_enemy_dodge_succeeds_on_3s_continuous_hold(self) -> None:
        """REQ-006: During ENEMY_DODGE, 3.0s continuous hold of target_pose resolves dodge as True (AC-006-2)."""
        clf = FakeClassifier(default_pose=PoseId.PEACE)
        ctrl, _, _, _, eng = _make_controller(classifier=clf)
        ctrl.startup()
        ctrl.handle_command("start_game")

        frame = np.zeros((48, 64, 3), dtype=np.uint8)
        ctrl.process_frame(frame, now=0.0)
        state = ctrl.process_frame(frame, now=3.0)
        self.assertEqual(state["battle"]["phase"], GamePhase.ENEMY_DODGE.value)
        target_pose = PoseId(state["battle"]["dodge_prompt"]["target_pose"])
        hp_before = state["battle"]["player"]["hp"]

        clf.default_pose = target_pose
        ctrl.process_frame(frame, now=3.5)
        state = ctrl.process_frame(frame, now=6.5)
        self.assertEqual(state["battle"]["player"]["hp"], hp_before)
        self.assertIn("dodge_success", state["se_queue"])

    def test_REQ_006_enemy_dodge_timeout_matches_and_mismatches(self) -> None:
        """REQ-006: At 5.0s timeout, matching pose dodges (True) and mismatching pose takes damage (False) (AC-006-2, AC-006-3)."""
        clf = FakeClassifier(default_pose=PoseId.PEACE)
        ctrl, _, _, _, _ = _make_controller(classifier=clf)
        ctrl.startup()
        ctrl.handle_command("start_game")

        frame = np.zeros((48, 64, 3), dtype=np.uint8)
        ctrl.process_frame(frame, now=0.0)
        state = ctrl.process_frame(frame, now=3.0)
        target_pose = PoseId(state["battle"]["dodge_prompt"]["target_pose"])
        wrong_pose = PoseId.GOOD if target_pose != PoseId.GOOD else PoseId.OK

        clf.default_pose = wrong_pose
        hp_before = state["battle"]["player"]["hp"]
        ctrl.process_frame(frame, now=3.5)
        state = ctrl.process_frame(frame, now=8.5)
        self.assertLessEqual(state["battle"]["player"]["hp"], hp_before)

        if state["battle"]["phase"] == GamePhase.ENEMY_DODGE.value:
            next_target = PoseId(state["battle"]["dodge_prompt"]["target_pose"])
            hp_before_2 = state["battle"]["player"]["hp"]
            clf.default_pose = None
            ctrl.process_frame(frame, now=9.0)
            clf.default_pose = next_target
            state = ctrl.process_frame(frame, now=14.0)
            self.assertEqual(state["battle"]["player"]["hp"], hp_before_2)
            self.assertIn("dodge_success", state["se_queue"])

    def test_REQ_003_REQ_009_pauses_dodge_timer_and_prevents_pose_actions_in_modals_and_results(self) -> None:
        """REQ-003, REQ-009: Help/Settings/CameraError pause dodge timer; modals and result screens ignore poses (AC-003-3, AC-009-3)."""
        clf = FakeClassifier(default_pose=PoseId.PEACE)
        ctrl, _, _, _, eng = _make_controller(classifier=clf)
        ctrl.startup()
        ctrl.handle_command("start_game")

        frame = np.zeros((48, 64, 3), dtype=np.uint8)
        ctrl.process_frame(frame, now=0.0)
        state = ctrl.process_frame(frame, now=3.0)
        self.assertEqual(state["battle"]["phase"], GamePhase.ENEMY_DODGE.value)

        clf.default_pose = None
        state = ctrl.process_frame(frame, now=4.0)
        self.assertAlmostEqual(
            state["battle"]["dodge_prompt"]["remaining_seconds"], 4.0, places=2
        )

        target_pose = PoseId(state["battle"]["dodge_prompt"]["target_pose"])
        clf.default_pose = target_pose
        ctrl.handle_command("open_help")
        state = ctrl.process_frame(frame, now=14.0)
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


if __name__ == "__main__":
    unittest.main()
