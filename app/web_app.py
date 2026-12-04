"""Web server and game session controller module (DES-009, DES-010)."""

from __future__ import annotations

from collections import deque
import threading
import time
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from app.battle_engine import BattleDataLoader, BattleEngine
from app.hand_recognizer import CameraCapture, HandPoseClassifier, PoseHoldTracker
from app.models import (
    AssetLoadError,
    BattleActionResult,
    BattleSnapshot,
    CameraError,
    Difficulty,
    GamePhase,
    HoldState,
    PoseResult,
    ScreenState,
)


class GameSessionController:
    """Server-authoritative session state, camera loop, and timer controller (DES-009)."""

    def __init__(
        self,
        data_dir: Path,
        camera: CameraCapture | None = None,
        classifier: HandPoseClassifier | None = None,
        tracker: PoseHoldTracker | None = None,
        engine: BattleEngine | None = None,
        *,
        data_loader: BattleDataLoader | None = None,
    ) -> None:
        self.data_dir: Path = Path(data_dir)
        self._data_loader: BattleDataLoader = (
            data_loader if data_loader is not None else BattleDataLoader(self.data_dir)
        )
        self._camera: CameraCapture | None = camera
        self._classifier: HandPoseClassifier | None = classifier
        self._tracker: PoseHoldTracker = (
            tracker if tracker is not None else PoseHoldTracker(hold_seconds=3.0)
        )
        self._engine: BattleEngine | None = engine

        self._lock = threading.RLock()
        self._screen: ScreenState = ScreenState.TITLE
        self._difficulty: Difficulty = Difficulty.NORMAL
        self._muted: bool = False
        self._error_message: str = ""
        self._battle_active: bool = False

        self._latest_pose: PoseResult = PoseResult(
            pose_id=None,
            similarity=0.0,
            hand_detected=False,
            landmarks=None,
        )
        self._latest_jpeg: bytes | None = None
        self._fps: float = 0.0
        self._last_frame_timestamp: float | None = None

        self._se_seq: int = 0
        self._se_events: deque[dict[str, Any]] = deque(maxlen=64)

        self._dodge_remaining_seconds: float | None = None
        self._dodge_last_timestamp: float | None = None

        self._stop_event = threading.Event()
        self._worker_thread: threading.Thread | None = None

    def startup(self) -> bool:
        """Validate required assets and initialize classifier/engine."""
        with self._lock:
            try:
                self._data_loader.validate_required_assets()
                if self._engine is None:
                    monsters = self._data_loader.load_monsters()
                    patterns = self._data_loader.load_patterns()
                    self._engine = BattleEngine(monsters, patterns)
                if self._classifier is None:
                    self._classifier = HandPoseClassifier(
                        self.data_dir / "pose_templates.json"
                    )
                if self._camera is None:
                    self._camera = CameraCapture()
            except AssetLoadError as exc:
                self._screen = ScreenState.STARTUP_ERROR
                self._error_message = str(exc)
                return False

            self._screen = ScreenState.TITLE
            self._error_message = ""
            return True

    def _enqueue_sound_events(self, sound_events: list[str]) -> None:
        for name in sound_events:
            self._se_seq += 1
            self._se_events.append({"id": self._se_seq, "name": name})

    def _reset_pose_recognition_state(self) -> None:
        self._tracker.reset()
        self._latest_pose = PoseResult(
            pose_id=None,
            similarity=0.0,
            hand_detected=False,
            landmarks=None,
        )

    def _release_camera_safely(self) -> None:
        if self._camera is not None:
            try:
                self._camera.release()
            except Exception:
                pass

    def _sync_screen_with_battle_phase(self) -> None:
        """Synchronize ScreenState with the current BattleEngine phase."""
        if not self._battle_active or self._engine is None:
            return
        snapshot = self._engine.get_snapshot()
        if snapshot.phase == GamePhase.WIN:
            self._screen = ScreenState.RESULT_WIN
            self._dodge_remaining_seconds = None
            self._dodge_last_timestamp = None
            self._reset_pose_recognition_state()
        elif snapshot.phase == GamePhase.LOSE:
            self._screen = ScreenState.RESULT_LOSE
            self._dodge_remaining_seconds = None
            self._dodge_last_timestamp = None
            self._reset_pose_recognition_state()
        elif snapshot.phase == GamePhase.ENEMY_DODGE and snapshot.dodge_prompt is not None:
            if self._dodge_remaining_seconds is None:
                self._dodge_remaining_seconds = float(
                    snapshot.dodge_prompt.time_limit_seconds
                )
        else:
            self._dodge_remaining_seconds = None
            self._dodge_last_timestamp = None

    def handle_command(
        self, command: str, payload: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        """Process a UI/keyboard command and return updated session state."""
        args = payload if isinstance(payload, dict) else {}
        with self._lock:
            if self._screen == ScreenState.STARTUP_ERROR:
                return self.get_state()

            if command == "set_difficulty" and self._screen == ScreenState.TITLE:
                raw_diff = args.get("difficulty")
                try:
                    self._difficulty = Difficulty(raw_diff)
                    self._enqueue_sound_events(["select"])
                except ValueError:
                    pass
                return self.get_state()

            if command == "open_help":
                if self._screen == ScreenState.TITLE:
                    self._screen = ScreenState.TITLE_HELP
                    self._enqueue_sound_events(["select"])
                elif self._screen == ScreenState.BATTLE:
                    self._screen = ScreenState.BATTLE_HELP
                    self._dodge_last_timestamp = None
                    self._enqueue_sound_events(["select"])
                return self.get_state()

            if command == "close_help":
                if self._screen == ScreenState.TITLE_HELP:
                    self._screen = ScreenState.TITLE
                    self._enqueue_sound_events(["select"])
                elif self._screen == ScreenState.BATTLE_HELP:
                    self._reset_pose_recognition_state()
                    self._dodge_last_timestamp = None
                    self._screen = ScreenState.BATTLE
                    self._sync_screen_with_battle_phase()
                    self._enqueue_sound_events(["select"])
                return self.get_state()

            if command == "open_settings" and self._screen == ScreenState.BATTLE:
                self._screen = ScreenState.BATTLE_SETTINGS
                self._dodge_last_timestamp = None
                self._enqueue_sound_events(["select"])
                return self.get_state()

            if command == "close_settings" and self._screen == ScreenState.BATTLE_SETTINGS:
                self._reset_pose_recognition_state()
                self._dodge_last_timestamp = None
                self._screen = ScreenState.BATTLE
                self._sync_screen_with_battle_phase()
                self._enqueue_sound_events(["select"])
                return self.get_state()

            if command == "toggle_mute" and self._screen in (
                ScreenState.TITLE,
                ScreenState.BATTLE,
                ScreenState.BATTLE_SETTINGS,
            ):
                self._muted = not self._muted
                return self.get_state()

            if command == "start_game" and self._screen == ScreenState.TITLE:
                if self._engine is None:
                    return self.get_state()
                self._reset_pose_recognition_state()
                self._dodge_remaining_seconds = None
                self._dodge_last_timestamp = None
                self._latest_jpeg = None
                snapshot = self._engine.start_battle(self._difficulty)
                self._battle_active = True
                self._enqueue_sound_events(snapshot.sound_events)
                try:
                    if self._camera is None:
                        self._camera = CameraCapture()
                    self._camera.open()
                except CameraError as exc:
                    self._screen = ScreenState.BATTLE_CAMERA_ERROR
                    self._error_message = (
                        f"カメラが接続されていません／映像の取得に失敗しました: {exc}"
                    )
                    return self.get_state()

                self._error_message = ""
                self._screen = ScreenState.BATTLE
                self._sync_screen_with_battle_phase()
                return self.get_state()

            if command == "select_target" and self._screen == ScreenState.BATTLE:
                if self._battle_active and self._engine is not None:
                    snapshot = self._engine.get_snapshot()
                    if snapshot.phase == GamePhase.PLAYER_TURN:
                        delta = args.get("delta")
                        index = args.get("index")
                        updated: BattleSnapshot | None = None
                        if isinstance(delta, int) and not isinstance(delta, bool):
                            updated = self._engine.select_target_relative(delta)
                        elif isinstance(index, int) and not isinstance(index, bool):
                            updated = self._engine.select_target_index(index)
                        if updated is not None:
                            self._enqueue_sound_events(updated.sound_events)
                return self.get_state()

            if command == "retry_camera" and self._screen == ScreenState.BATTLE_CAMERA_ERROR:
                try:
                    if self._camera is None:
                        self._camera = CameraCapture()
                    self._camera.open()
                except CameraError as exc:
                    self._error_message = (
                        f"カメラが接続されていません／映像の取得に失敗しました: {exc}"
                    )
                    return self.get_state()

                self._error_message = ""
                self._reset_pose_recognition_state()
                self._dodge_last_timestamp = None
                self._screen = ScreenState.BATTLE
                self._sync_screen_with_battle_phase()
                return self.get_state()

            if command == "return_title" and self._screen in (
                ScreenState.BATTLE_SETTINGS,
                ScreenState.BATTLE_CAMERA_ERROR,
                ScreenState.RESULT_WIN,
                ScreenState.RESULT_LOSE,
            ):
                self._release_camera_safely()
                self._battle_active = False
                self._error_message = ""
                self._latest_jpeg = None
                self._dodge_remaining_seconds = None
                self._dodge_last_timestamp = None
                self._reset_pose_recognition_state()
                self._screen = ScreenState.TITLE
                self._enqueue_sound_events(["select"])
                return self.get_state()

            return self.get_state()

    def get_latest_jpeg(self) -> bytes | None:
        """Return the most recently encoded JPEG frame bytes, or None."""
        with self._lock:
            return self._latest_jpeg

    def _advance_enemy_prepare(self, now: float) -> None:
        """Step through non-attack enemy actions until ENEMY_DODGE or round end."""
        if self._engine is None:
            return
        while self._engine.get_snapshot().phase == GamePhase.ENEMY_TURN_PREPARE:
            res = self._engine.prepare_next_enemy_action()
            self._enqueue_sound_events(res.sound_events)
            if not res.accepted:
                break

        snapshot = self._engine.get_snapshot()
        if snapshot.phase == GamePhase.ENEMY_DODGE and snapshot.dodge_prompt is not None:
            self._dodge_remaining_seconds = float(snapshot.dodge_prompt.time_limit_seconds)
            self._dodge_last_timestamp = now
        self._sync_screen_with_battle_phase()

    def _handle_dodge_resolution(self, res: BattleActionResult, now: float) -> None:
        """Process the outcome of resolve_enemy_dodge and advance phase/timer."""
        self._enqueue_sound_events(res.sound_events)
        self._tracker.reset()
        self._dodge_remaining_seconds = None
        self._dodge_last_timestamp = None

        if res.snapshot.phase == GamePhase.ENEMY_TURN_PREPARE:
            self._advance_enemy_prepare(now)
        elif (
            res.snapshot.phase == GamePhase.ENEMY_DODGE
            and res.snapshot.dodge_prompt is not None
        ):
            self._dodge_remaining_seconds = float(
                res.snapshot.dodge_prompt.time_limit_seconds
            )
            self._dodge_last_timestamp = now
            self._sync_screen_with_battle_phase()
        else:
            self._sync_screen_with_battle_phase()

    def process_frame(self, frame_bgr: np.ndarray, now: float) -> dict[str, Any]:
        """Classify a BGR frame, encode JPEG, update hold tracker, and advance battle/timer."""
        ok, buf = cv2.imencode(
            ".jpg", frame_bgr, [int(cv2.IMWRITE_JPEG_QUALITY), 80]
        )
        jpeg_bytes = buf.tobytes() if ok else None

        with self._lock:
            if jpeg_bytes is not None:
                self._latest_jpeg = jpeg_bytes

            if self._last_frame_timestamp is not None and now > self._last_frame_timestamp:
                instant_fps = 1.0 / (now - self._last_frame_timestamp)
                self._fps = (
                    instant_fps
                    if self._fps <= 0.0
                    else (0.7 * self._fps + 0.3 * instant_fps)
                )
            self._last_frame_timestamp = now

            if (
                self._screen != ScreenState.BATTLE
                or not self._battle_active
                or self._engine is None
            ):
                return self.get_state()

            pose_result = (
                self._classifier.classify_frame(frame_bgr)
                if self._classifier is not None
                else PoseResult(
                    pose_id=None,
                    similarity=0.0,
                    hand_detected=False,
                    landmarks=None,
                )
            )
            self._latest_pose = pose_result
            hold_state = self._tracker.update(pose_result.pose_id, now)

            snapshot = self._engine.get_snapshot()
            if snapshot.phase == GamePhase.ENEMY_TURN_PREPARE:
                self._advance_enemy_prepare(now)
            elif snapshot.phase == GamePhase.PLAYER_TURN:
                if hold_state.confirmed_pose is not None:
                    res = self._engine.execute_player_pose(hold_state.confirmed_pose)
                    self._enqueue_sound_events(res.sound_events)
                    self._tracker.reset()
                    if res.snapshot.phase == GamePhase.ENEMY_TURN_PREPARE:
                        self._advance_enemy_prepare(now)
                    else:
                        self._sync_screen_with_battle_phase()
            elif (
                snapshot.phase == GamePhase.ENEMY_DODGE
                and snapshot.dodge_prompt is not None
            ):
                if self._dodge_remaining_seconds is None:
                    self._dodge_remaining_seconds = float(
                        snapshot.dodge_prompt.time_limit_seconds
                    )
                if self._dodge_last_timestamp is None:
                    self._dodge_last_timestamp = now
                else:
                    dt = max(0.0, now - self._dodge_last_timestamp)
                    self._dodge_last_timestamp = now
                    self._dodge_remaining_seconds = max(
                        0.0, self._dodge_remaining_seconds - dt
                    )

                target_pose = snapshot.dodge_prompt.target_pose
                held_match = hold_state.confirmed_pose == target_pose
                timed_out = self._dodge_remaining_seconds <= 1e-9
                timeout_match = timed_out and (pose_result.pose_id == target_pose)

                if held_match or timeout_match:
                    res = self._engine.resolve_enemy_dodge(True)
                    self._handle_dodge_resolution(res, now)
                elif timed_out:
                    res = self._engine.resolve_enemy_dodge(False)
                    self._handle_dodge_resolution(res, now)

            return self.get_state()

    def _background_loop(self) -> None:
        while not self._stop_event.is_set():
            with self._lock:
                should_capture = (
                    self._screen == ScreenState.BATTLE
                    and self._camera is not None
                    and self._camera.is_opened()
                )
                camera = self._camera

            if not should_capture or camera is None:
                self._stop_event.wait(0.03)
                continue

            try:
                frame = camera.read_frame()
            except CameraError as exc:
                with self._lock:
                    if self._screen == ScreenState.BATTLE:
                        self._screen = ScreenState.BATTLE_CAMERA_ERROR
                        self._error_message = (
                            f"カメラが接続されていません／映像の取得に失敗しました: {exc}"
                        )
                        self._dodge_last_timestamp = None
                    self._release_camera_safely()
                self._stop_event.wait(0.05)
                continue

            self.process_frame(frame, time.monotonic())
            self._stop_event.wait(0.01)

    def start_background_loop(self) -> None:
        """Start the background camera capture and pose recognition thread."""
        with self._lock:
            if self._worker_thread is not None and self._worker_thread.is_alive():
                return
            self._stop_event.clear()
            self._worker_thread = threading.Thread(
                target=self._background_loop,
                name="victory-sign-camera-loop",
                daemon=True,
            )
            self._worker_thread.start()

    def stop(self) -> None:
        """Stop the background loop and release camera and classifier resources."""
        self._stop_event.set()
        thread = self._worker_thread
        if thread is not None and thread.is_alive():
            thread.join(timeout=2.0)
        self._worker_thread = None
        with self._lock:
            self._release_camera_safely()
            if self._classifier is not None:
                try:
                    self._classifier.close()
                except Exception:
                    pass

    def get_state(self) -> dict[str, Any]:
        """Return a JSON-serializable snapshot of the full session state."""
        with self._lock:
            hold: HoldState = self._tracker.get_state()
            hold_progress = (
                min(1.0, max(0.0, hold.elapsed_seconds / hold.required_seconds))
                if hold.required_seconds > 0
                else 0.0
            )
            battle_dict: dict[str, Any] | None = None
            if self._battle_active and self._engine is not None:
                snapshot = self._engine.get_snapshot()
                battle_dict = snapshot.to_dict()
                if (
                    battle_dict.get("dodge_prompt") is not None
                    and self._dodge_remaining_seconds is not None
                ):
                    battle_dict["dodge_prompt"]["remaining_seconds"] = round(
                        max(0.0, self._dodge_remaining_seconds), 2
                    )

            se_events_list = list(self._se_events)
            return {
                "screen": self._screen.value,
                "difficulty": self._difficulty.value,
                "muted": self._muted,
                "error_message": self._error_message,
                "recognized_pose": (
                    self._latest_pose.pose_id.value
                    if self._latest_pose.pose_id is not None
                    else None
                ),
                "hand_detected": self._latest_pose.hand_detected,
                "similarity": round(float(self._latest_pose.similarity), 4),
                "hold_progress": round(hold_progress, 4),
                "hold_elapsed": round(float(hold.elapsed_seconds), 2),
                "hold_required": float(hold.required_seconds),
                "battle": battle_dict,
                "se_queue": [ev["name"] for ev in se_events_list],
                "se_events": se_events_list,
                "fps": round(self._fps, 1),
            }
