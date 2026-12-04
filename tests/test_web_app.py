"""Tests for app.web_app (T-012 / DES-009).

Covers REQ-001, REQ-002, REQ-003, REQ-004, REQ-008, REQ-009.
"""

from __future__ import annotations

import random
import tempfile
import unittest
from pathlib import Path
from typing import Any

import numpy as np

from app.battle_engine import BattleEngine
from app.hand_recognizer import PoseHoldTracker
from app.models import (
    CameraError,
    Difficulty,
    GamePhase,
    PoseId,
    PoseResult,
    ScreenState,
)
from app.web_app import GameSessionController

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


if __name__ == "__main__":
    unittest.main()
