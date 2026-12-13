"""Web server and game session controller module (DES-009, DES-010)."""

from __future__ import annotations

from collections import deque
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import mimetypes
import re
import sys
import threading
import time
import urllib.parse
import webbrowser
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
    PoseId,
    PoseResult,
    ScreenState,
)


_DEFAULT_HOLD_SECONDS = 2.5
_PLAYER_ACTION_WAIT_SECONDS = 2.0
_ENEMY_ATTACK_ANNOUNCE_SECONDS = 1.5
_ENEMY_ACTION_WAIT_SECONDS = 1.0
_TIME_EPS = 1e-9

_TRANSITION_WAIT_DURATIONS: dict[GamePhase, float] = {
    GamePhase.PLAYER_ACTION_WAIT: _PLAYER_ACTION_WAIT_SECONDS,
    GamePhase.ENEMY_ATTACK_ANNOUNCE: _ENEMY_ATTACK_ANNOUNCE_SECONDS,
    GamePhase.ENEMY_ACTION_WAIT: _ENEMY_ACTION_WAIT_SECONDS,
}

_BGM_DIFFICULTY_SUFFIX: dict[Difficulty, str] = {
    Difficulty.EASY: "Easy",
    Difficulty.NORMAL: "Normal",
    Difficulty.HARD: "Hard",
}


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
        self._camera_injected: bool = camera is not None
        self._camera_index: int = 0
        self._classifier: HandPoseClassifier | None = classifier
        self._tracker: PoseHoldTracker = (
            tracker
            if tracker is not None
            else PoseHoldTracker(hold_seconds=_DEFAULT_HOLD_SECONDS)
        )
        self._engine: BattleEngine | None = engine

        self._lock = threading.RLock()
        self._screen: ScreenState = ScreenState.TITLE
        self._difficulty: Difficulty = Difficulty.NORMAL
        self._muted: bool = False
        self._bgm_enabled: bool = True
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
        self._vfx_seq: int = 0
        self._vfx_events: deque[dict[str, Any]] = deque(maxlen=32)

        self._dodge_remaining_seconds: float | None = None
        self._dodge_last_timestamp: float | None = None
        self._transition_wait_phase: GamePhase | None = None
        self._transition_wait_remaining_seconds: float | None = None
        self._transition_wait_last_timestamp: float | None = None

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
                    self._camera = CameraCapture(device_index=self._camera_index)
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

    def _enqueue_vfx(
        self,
        effect: str,
        target_type: str,
        target_id: str | None = None,
        *,
        hit: bool = True,
        damage: int = 0,
        killed: bool = False,
        heavy: bool = False,
        heal: int = 0,
    ) -> None:
        self._vfx_seq += 1
        self._vfx_events.append(
            {
                "id": self._vfx_seq,
                "effect": effect,
                "target_type": target_type,
                "target_id": target_id,
                "hit": hit,
                "damage": damage,
                "killed": killed,
                "heavy": heavy,
                "heal": heal,
            }
        )

    def _execute_player_pose_with_vfx(self, pose_id: PoseId, now: float) -> None:
        if self._engine is None:
            return
        before_snap = self._engine.get_snapshot()
        before_hp = {e.instance_id: e.hp for e in before_snap.enemies}
        before_player_hp = before_snap.player.hp
        before_wave = before_snap.wave_index
        alive_before = [e.instance_id for e in before_snap.enemies if e.alive]
        selected_id: str | None = None
        if 0 <= before_snap.selected_target_index < len(before_snap.enemies):
            selected_id = before_snap.enemies[before_snap.selected_target_index].instance_id
        elif alive_before:
            selected_id = alive_before[0]

        res = self._engine.execute_player_pose(pose_id)
        self._enqueue_sound_events(res.sound_events)
        self._tracker.reset()

        if res.accepted:
            wave_cleared = (
                res.snapshot.wave_index != before_wave
                or res.snapshot.phase == GamePhase.WIN
            )
            damage_map: dict[str, int] = {}
            killed_set: set[str] = set()
            if wave_cleared:
                if pose_id in (PoseId.PEACE, PoseId.PUNCH):
                    if selected_id is not None:
                        damage_map[selected_id] = max(1, before_hp.get(selected_id, 0))
                        killed_set.add(selected_id)
                elif pose_id in (PoseId.GUN, PoseId.SMASH):
                    for eid in alive_before:
                        damage_map[eid] = max(1, before_hp.get(eid, 0))
                        killed_set.add(eid)
            else:
                for enemy in res.snapshot.enemies:
                    prev = before_hp.get(enemy.instance_id, enemy.hp)
                    if enemy.hp < prev:
                        damage_map[enemy.instance_id] = prev - enemy.hp
                        if not enemy.alive:
                            killed_set.add(enemy.instance_id)

            damaged_ids = list(damage_map.keys())
            damaged_set = set(damaged_ids)
            if pose_id == PoseId.PEACE:
                if damaged_ids:
                    for eid in damaged_ids:
                        self._enqueue_vfx(
                            "sword-slash",
                            "enemy",
                            eid,
                            hit=True,
                            damage=damage_map[eid],
                            killed=(eid in killed_set),
                        )
                elif selected_id is not None:
                    self._enqueue_vfx("sword-slash", "enemy", selected_id, hit=False)
            elif pose_id == PoseId.PUNCH:
                if damaged_ids:
                    for eid in damaged_ids:
                        self._enqueue_vfx(
                            "blunt-hit",
                            "enemy",
                            eid,
                            hit=True,
                            damage=damage_map[eid],
                            killed=(eid in killed_set),
                        )
                elif selected_id is not None:
                    self._enqueue_vfx("blunt-hit", "enemy", selected_id, hit=False)
            elif pose_id == PoseId.GUN:
                for eid in alive_before:
                    self._enqueue_vfx(
                        "arcane-missiles",
                        "enemy",
                        eid,
                        hit=(eid in damaged_set),
                        damage=damage_map.get(eid, 0),
                        killed=(eid in killed_set),
                    )
            elif pose_id == PoseId.HEART:
                healed = max(0, res.snapshot.player.hp - before_player_hp)
                self._enqueue_vfx("heal", "player", None, hit=True, heal=healed)
            elif pose_id == PoseId.GUARD:
                self._enqueue_vfx("shield-block", "player", None, hit=True)
            elif pose_id == PoseId.PHONE:
                self._enqueue_vfx("spell-charge", "player", None, hit=True)
            elif pose_id == PoseId.SMASH:
                main_id = selected_id if selected_id in damaged_set else (damaged_ids[0] if damaged_ids else selected_id)
                if main_id is not None:
                    self._enqueue_vfx(
                        "heavy-cleave",
                        "enemy",
                        main_id,
                        hit=(main_id in damaged_set),
                        damage=damage_map.get(main_id, 0),
                        killed=(main_id in killed_set),
                        heavy=True,
                    )
                for eid in damaged_ids:
                    if eid != main_id:
                        self._enqueue_vfx(
                            "sword-slash",
                            "enemy",
                            eid,
                            hit=True,
                            damage=damage_map[eid],
                            killed=(eid in killed_set),
                            heavy=True,
                        )

        if res.snapshot.phase == GamePhase.PLAYER_ACTION_WAIT:
            self._start_transition_wait(GamePhase.PLAYER_ACTION_WAIT, now)
            self._sync_screen_with_battle_phase()
        elif res.snapshot.phase == GamePhase.ENEMY_TURN_PREPARE:
            self._advance_enemy_prepare(now)
        else:
            self._sync_screen_with_battle_phase()

    def _resolve_enemy_dodge_with_vfx(
        self,
        is_dodged: bool,
        now: float,
        *,
        fast_dodge: bool = False,
    ) -> None:
        if self._engine is None:
            return
        before_hp = self._engine.get_snapshot().player.hp
        res = self._engine.resolve_enemy_dodge(is_dodged, fast_dodge=fast_dodge)
        if is_dodged and "dodge_success" in res.sound_events:
            self._enqueue_vfx("shield-block", "player", None)
        elif res.snapshot.player.hp < before_hp:
            self._enqueue_vfx(
                "blunt-hit",
                "player",
                None,
                damage=before_hp - res.snapshot.player.hp,
            )
        self._handle_dodge_resolution(res, now)

    def _reset_pose_recognition_state(self) -> None:
        self._tracker.reset()
        self._latest_pose = PoseResult(
            pose_id=None,
            similarity=0.0,
            hand_detected=False,
            landmarks=None,
        )

    def _start_transition_wait(self, phase: GamePhase, now: float) -> None:
        duration = _TRANSITION_WAIT_DURATIONS.get(phase)
        if duration is None:
            self._clear_transition_wait()
            return
        self._transition_wait_phase = phase
        self._transition_wait_remaining_seconds = duration
        self._transition_wait_last_timestamp = now

    def _clear_transition_wait(self) -> None:
        self._transition_wait_phase = None
        self._transition_wait_remaining_seconds = None
        self._transition_wait_last_timestamp = None

    def _pause_battle_timers(self) -> None:
        self._dodge_last_timestamp = None
        self._transition_wait_last_timestamp = None

    def _resolve_current_bgm(self) -> str | None:
        """Determine the active BGM filename for the current screen, difficulty, wave, and setting."""
        if not self._bgm_enabled:
            return None
        if self._screen in (
            ScreenState.STARTUP_ERROR,
            ScreenState.RESULT_LOSE,
        ):
            return None
        if self._screen == ScreenState.RESULT_WIN:
            return "Victory.wav"
        if self._screen in (
            ScreenState.TITLE,
            ScreenState.TITLE_HELP,
            ScreenState.TITLE_SETTINGS,
        ):
            return "BGM_Title.mp3"
        if self._screen in (
            ScreenState.BATTLE,
            ScreenState.BATTLE_HELP,
            ScreenState.BATTLE_SETTINGS,
            ScreenState.BATTLE_CAMERA_ERROR,
        ):
            difficulty = self._difficulty
            wave_index = 1
            if self._battle_active and self._engine is not None:
                snapshot = self._engine.get_snapshot()
                if snapshot.phase == GamePhase.WIN:
                    return "Victory.wav"
                if snapshot.phase == GamePhase.LOSE:
                    return None
                difficulty = snapshot.difficulty
                wave_index = snapshot.wave_index
            suffix = _BGM_DIFFICULTY_SUFFIX[difficulty]
            prefix = "BGM_Boss" if wave_index >= 3 else "BGM_Battle"
            return f"{prefix}_{suffix}.mp3"
        return None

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
            self._clear_transition_wait()
            self._reset_pose_recognition_state()
        elif snapshot.phase == GamePhase.LOSE:
            self._screen = ScreenState.RESULT_LOSE
            self._dodge_remaining_seconds = None
            self._dodge_last_timestamp = None
            self._clear_transition_wait()
            self._reset_pose_recognition_state()
        elif snapshot.phase == GamePhase.ENEMY_DODGE and snapshot.dodge_prompt is not None:
            self._clear_transition_wait()
            if self._dodge_remaining_seconds is None:
                self._dodge_remaining_seconds = float(
                    snapshot.dodge_prompt.time_limit_seconds
                )
        elif snapshot.phase in _TRANSITION_WAIT_DURATIONS:
            self._dodge_remaining_seconds = None
            self._dodge_last_timestamp = None
        else:
            self._dodge_remaining_seconds = None
            self._dodge_last_timestamp = None
            self._clear_transition_wait()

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
                    self._pause_battle_timers()
                    self._enqueue_sound_events(["select"])
                return self.get_state()

            if command == "close_help":
                if self._screen == ScreenState.TITLE_HELP:
                    self._screen = ScreenState.TITLE
                    self._enqueue_sound_events(["select"])
                elif self._screen == ScreenState.BATTLE_HELP:
                    self._reset_pose_recognition_state()
                    self._pause_battle_timers()
                    self._screen = ScreenState.BATTLE
                    self._sync_screen_with_battle_phase()
                    self._enqueue_sound_events(["select"])
                return self.get_state()

            if command == "open_settings":
                if self._screen == ScreenState.TITLE:
                    self._screen = ScreenState.TITLE_SETTINGS
                    self._enqueue_sound_events(["select"])
                elif self._screen == ScreenState.BATTLE:
                    self._screen = ScreenState.BATTLE_SETTINGS
                    self._pause_battle_timers()
                    self._enqueue_sound_events(["select"])
                return self.get_state()

            if command == "close_settings":
                if self._screen == ScreenState.TITLE_SETTINGS:
                    self._screen = ScreenState.TITLE
                    self._enqueue_sound_events(["select"])
                elif self._screen == ScreenState.BATTLE_SETTINGS:
                    self._reset_pose_recognition_state()
                    self._pause_battle_timers()
                    self._screen = ScreenState.BATTLE
                    self._sync_screen_with_battle_phase()
                    self._enqueue_sound_events(["select"])
                return self.get_state()

            if command == "toggle_mute" and self._screen in (
                ScreenState.TITLE,
                ScreenState.TITLE_SETTINGS,
                ScreenState.BATTLE,
                ScreenState.BATTLE_SETTINGS,
            ):
                self._muted = not self._muted
                return self.get_state()

            if command == "toggle_bgm" and self._screen in (
                ScreenState.TITLE_SETTINGS,
                ScreenState.BATTLE_SETTINGS,
            ):
                self._bgm_enabled = not self._bgm_enabled
                return self.get_state()

            if command == "start_game" and self._screen == ScreenState.TITLE:
                if self._engine is None:
                    return self.get_state()
                self._reset_pose_recognition_state()
                self._dodge_remaining_seconds = None
                self._dodge_last_timestamp = None
                self._clear_transition_wait()
                self._latest_jpeg = None
                self._vfx_events.clear()
                snapshot = self._engine.start_battle(self._difficulty)
                self._battle_active = True
                self._enqueue_sound_events(snapshot.sound_events)
                try:
                    if self._camera is None:
                        self._camera = CameraCapture(device_index=self._camera_index)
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
                        self._camera = CameraCapture(device_index=self._camera_index)
                    self._camera.open()
                except CameraError as exc:
                    self._error_message = (
                        f"カメラが接続されていません／映像の取得に失敗しました: {exc}"
                    )
                    return self.get_state()

                self._error_message = ""
                self._reset_pose_recognition_state()
                self._pause_battle_timers()
                self._screen = ScreenState.BATTLE
                self._sync_screen_with_battle_phase()
                return self.get_state()

            if command == "switch_camera" and self._screen in (
                ScreenState.TITLE,
                ScreenState.BATTLE,
                ScreenState.BATTLE_SETTINGS,
                ScreenState.BATTLE_CAMERA_ERROR,
            ):
                raw_idx = args.get("device_index")
                if isinstance(raw_idx, int) and not isinstance(raw_idx, bool) and raw_idx >= 0:
                    self._camera_index = raw_idx
                else:
                    self._camera_index = 1 if self._camera_index == 0 else 0

                if not self._camera_injected:
                    self._release_camera_safely()
                    if self._screen == ScreenState.TITLE:
                        self._camera = None
                    else:
                        self._camera = CameraCapture(device_index=self._camera_index)
                        try:
                            self._camera.open()
                        except CameraError as exc:
                            self._screen = ScreenState.BATTLE_CAMERA_ERROR
                            self._pause_battle_timers()
                            self._error_message = (
                                f"カメラ#{self._camera_index}を開けませんでした: {exc}"
                            )
                            return self.get_state()
                        self._error_message = ""
                        if self._screen == ScreenState.BATTLE_CAMERA_ERROR:
                            self._reset_pose_recognition_state()
                            self._pause_battle_timers()
                            self._screen = ScreenState.BATTLE
                            self._sync_screen_with_battle_phase()
                self._enqueue_sound_events(["select"])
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
                self._vfx_events.clear()
                self._dodge_remaining_seconds = None
                self._dodge_last_timestamp = None
                self._clear_transition_wait()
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
        """Step enemy preparation into announce/wait/dodge or round end."""
        if self._engine is None:
            return
        while self._engine.get_snapshot().phase == GamePhase.ENEMY_TURN_PREPARE:
            res = self._engine.prepare_next_enemy_action()
            self._enqueue_sound_events(res.sound_events)
            if not res.accepted:
                break

        snapshot = self._engine.get_snapshot()
        if snapshot.phase in (
            GamePhase.ENEMY_ATTACK_ANNOUNCE,
            GamePhase.ENEMY_ACTION_WAIT,
        ):
            self._start_transition_wait(snapshot.phase, now)
        elif snapshot.phase == GamePhase.ENEMY_DODGE and snapshot.dodge_prompt is not None:
            self._clear_transition_wait()
            self._dodge_remaining_seconds = float(snapshot.dodge_prompt.time_limit_seconds)
            self._dodge_last_timestamp = now
        else:
            self._clear_transition_wait()
        self._sync_screen_with_battle_phase()

    def _tick_transition_wait(self, phase: GamePhase, now: float) -> bool:
        """Decrement active transition wait timer; return True once elapsed."""
        if (
            self._transition_wait_phase != phase
            or self._transition_wait_remaining_seconds is None
        ):
            self._start_transition_wait(phase, now)
            return False
        if self._transition_wait_last_timestamp is None:
            self._transition_wait_last_timestamp = now
            return False
        dt = max(0.0, now - self._transition_wait_last_timestamp)
        self._transition_wait_last_timestamp = now
        self._transition_wait_remaining_seconds = max(
            0.0, self._transition_wait_remaining_seconds - dt
        )
        return self._transition_wait_remaining_seconds <= _TIME_EPS

    def _complete_transition_wait(self, phase: GamePhase, now: float) -> None:
        """Invoke the engine transition corresponding to a completed wait phase."""
        if self._engine is None:
            return
        self._clear_transition_wait()
        self._tracker.reset()

        if phase == GamePhase.PLAYER_ACTION_WAIT:
            res = self._engine.complete_player_action_wait()
            self._enqueue_sound_events(res.sound_events)
            if res.snapshot.phase == GamePhase.ENEMY_TURN_PREPARE:
                self._advance_enemy_prepare(now)
            else:
                self._sync_screen_with_battle_phase()
        elif phase == GamePhase.ENEMY_ATTACK_ANNOUNCE:
            res = self._engine.begin_enemy_dodge()
            self._enqueue_sound_events(res.sound_events)
            if (
                res.snapshot.phase == GamePhase.ENEMY_DODGE
                and res.snapshot.dodge_prompt is not None
            ):
                self._dodge_remaining_seconds = float(
                    res.snapshot.dodge_prompt.time_limit_seconds
                )
                self._dodge_last_timestamp = now
            self._sync_screen_with_battle_phase()
        elif phase == GamePhase.ENEMY_ACTION_WAIT:
            res = self._engine.resolve_enemy_non_attack_action()
            self._enqueue_sound_events(res.sound_events)
            if res.snapshot.phase == GamePhase.ENEMY_TURN_PREPARE:
                self._advance_enemy_prepare(now)
            else:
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
            self._clear_transition_wait()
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
            snapshot = self._engine.get_snapshot()

            if snapshot.phase in _TRANSITION_WAIT_DURATIONS:
                self._tracker.reset()
                if self._tick_transition_wait(snapshot.phase, now):
                    self._complete_transition_wait(snapshot.phase, now)
            elif snapshot.phase == GamePhase.ENEMY_TURN_PREPARE:
                self._tracker.reset()
                self._advance_enemy_prepare(now)
            elif snapshot.phase == GamePhase.PLAYER_TURN:
                hold_state = self._tracker.update(pose_result.pose_id, now)
                if hold_state.confirmed_pose is not None:
                    self._execute_player_pose_with_vfx(hold_state.confirmed_pose, now)
            elif (
                snapshot.phase == GamePhase.ENEMY_DODGE
                and snapshot.dodge_prompt is not None
            ):
                hold_state = self._tracker.update(pose_result.pose_id, now)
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
                timed_out = self._dodge_remaining_seconds <= _TIME_EPS
                timeout_match = timed_out and (pose_result.pose_id == target_pose)

                if held_match and not timed_out:
                    self._resolve_enemy_dodge_with_vfx(True, now, fast_dodge=True)
                elif timeout_match or held_match:
                    self._resolve_enemy_dodge_with_vfx(True, now, fast_dodge=False)
                elif timed_out:
                    self._resolve_enemy_dodge_with_vfx(False, now, fast_dodge=False)
            else:
                self._tracker.reset()
                self._sync_screen_with_battle_phase()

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
                        self._pause_battle_timers()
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
                "bgm_enabled": self._bgm_enabled,
                "current_bgm": self._resolve_current_bgm(),
                "camera_index": self._camera_index,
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
                "vfx_events": list(self._vfx_events),
                "fps": round(self._fps, 1),
            }


def _build_placeholder_jpeg() -> bytes:
    """Create a minimal black JPEG image for MJPEG stream before camera frames arrive."""
    blank = np.zeros((240, 320, 3), dtype=np.uint8)
    ok, buf = cv2.imencode(".jpg", blank, [int(cv2.IMWRITE_JPEG_QUALITY), 70])
    return buf.tobytes() if ok else b""


def _safe_resolve_under(base_dir: Path, raw_rel_path: str) -> Path | None:
    """Resolve a URL subpath safely under base_dir, rejecting traversal attempts."""
    decoded = urllib.parse.unquote(raw_rel_path).lstrip("/")
    if not decoded or "\\" in decoded:
        return None
    parts = Path(decoded).parts
    if any(part in ("..", "") for part in parts):
        return None
    base_resolved = base_dir.resolve()
    candidate = (base_resolved / decoded).resolve()
    try:
        if not candidate.is_relative_to(base_resolved):
            return None
    except AttributeError:
        return None
    if not candidate.is_file():
        return None
    return candidate


def _guess_content_type(path: Path) -> str:
    suffix = path.suffix.lower()
    if suffix == ".html":
        return "text/html; charset=utf-8"
    if suffix == ".css":
        return "text/css; charset=utf-8"
    if suffix == ".js":
        return "application/javascript; charset=utf-8"
    if suffix in (".jpg", ".jpeg"):
        return "image/jpeg"
    if suffix == ".png":
        return "image/png"
    if suffix == ".wav":
        return "audio/wav"
    if suffix == ".mp3":
        return "audio/mpeg"
    if suffix == ".mp4":
        return "video/mp4"
    guessed, _ = mimetypes.guess_type(str(path))
    return guessed or "application/octet-stream"


class BattleWebServer(ThreadingHTTPServer):
    """Local HTTP server for Victory Sign SPA, REST API, and MJPEG stream (DES-010)."""

    daemon_threads = True
    allow_reuse_address = True

    def __init__(
        self,
        server_address: tuple[str, int],
        RequestHandlerClass: type[BaseHTTPRequestHandler],
        *,
        controller: GameSessionController,
        static_dir: Path,
        data_dir: Path,
    ) -> None:
        self.controller = controller
        self.static_dir = static_dir
        self.data_dir = data_dir
        self.placeholder_jpeg = _build_placeholder_jpeg()
        super().__init__(server_address, RequestHandlerClass)


class _BattleRequestHandler(BaseHTTPRequestHandler):
    """HTTP request handler for Victory Sign endpoints."""

    server: BattleWebServer

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        return

    def _send_bytes(
        self,
        status: int,
        content_type: str,
        body: bytes,
        *,
        cache_control: str = "no-cache",
        headers: dict[str, str] | None = None,
    ) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", cache_control)
        for name, value in (headers or {}).items():
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(body)

    def _send_json(self, status: int, payload: dict[str, Any]) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self._send_bytes(
            status,
            "application/json; charset=utf-8",
            body,
            cache_control="no-store",
        )

    def _serve_file(self, file_path: Path | None) -> None:
        if file_path is None:
            self._send_json(
                HTTPStatus.NOT_FOUND,
                {"error": "File not found"},
            )
            return
        try:
            data = file_path.read_bytes()
        except OSError:
            self._send_json(
                HTTPStatus.INTERNAL_SERVER_ERROR,
                {"error": "Failed to read file"},
            )
            return
        content_type = _guess_content_type(file_path)
        if content_type in ("video/mp4", "audio/mpeg", "audio/wav"):
            self._send_media(data, content_type)
        else:
            self._send_bytes(HTTPStatus.OK, content_type, data)

    def _send_media(self, data: bytes, content_type: str) -> None:
        # Browsers can request a byte range when loading, seeking, or looping video/audio.
        headers = {"Accept-Ranges": "bytes"}
        requested = re.fullmatch(
            r"bytes=([0-9]{0,20})-([0-9]{0,20})", self.headers.get("Range", "")
        )
        if requested is None or not any(requested.groups()):
            self._send_bytes(HTTPStatus.OK, content_type, data, headers=headers)
            return

        first, last = requested.groups()
        size = len(data)
        if first:
            start = int(first)
            end = min(int(last), size - 1) if last else size - 1
        else:
            start = max(0, size - int(last))
            end = size - 1

        if start > end:
            headers["Content-Range"] = f"bytes */{size}"
            self._send_bytes(
                HTTPStatus.REQUESTED_RANGE_NOT_SATISFIABLE, content_type, b"", headers=headers
            )
            return

        headers["Content-Range"] = f"bytes {start}-{end}/{size}"
        self._send_bytes(
            HTTPStatus.PARTIAL_CONTENT, content_type, data[start : end + 1], headers=headers
        )

    def do_GET(self) -> None:  # noqa: N802
        parsed_path = urllib.parse.urlsplit(self.path).path

        if parsed_path == "/":
            index_path = self.server.static_dir / "index.html"
            if not index_path.is_file():
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "index.html not found"})
                return
            self._serve_file(index_path)
            return

        if parsed_path.startswith("/static/"):
            rel_path = parsed_path[len("/static/") :]
            resolved = _safe_resolve_under(self.server.static_dir, rel_path)
            self._serve_file(resolved)
            return

        if parsed_path.startswith("/assets/"):
            rel_path = parsed_path[len("/assets/") :]
            resolved = _safe_resolve_under(self.server.data_dir, rel_path)
            self._serve_file(resolved)
            return

        if parsed_path == "/api/state":
            self._send_json(HTTPStatus.OK, self.server.controller.get_state())
            return

        if parsed_path == "/video_feed":
            self.send_response(HTTPStatus.OK)
            self.send_header(
                "Content-Type",
                "multipart/x-mixed-replace; boundary=frame",
            )
            self.send_header("Cache-Control", "no-cache, no-store, must-revalidate")
            self.end_headers()
            try:
                while not self.server.controller._stop_event.is_set():
                    jpeg = (
                        self.server.controller.get_latest_jpeg()
                        or self.server.placeholder_jpeg
                    )
                    header = (
                        b"--frame\r\n"
                        b"Content-Type: image/jpeg\r\n"
                        + f"Content-Length: {len(jpeg)}\r\n\r\n".encode("ascii")
                    )
                    self.wfile.write(header + jpeg + b"\r\n")
                    self.wfile.flush()
                    time.sleep(0.05)
            except (BrokenPipeError, ConnectionResetError, OSError):
                return
            return

        self._send_json(HTTPStatus.NOT_FOUND, {"error": "Not found"})

    def do_POST(self) -> None:  # noqa: N802
        parsed_path = urllib.parse.urlsplit(self.path).path
        if parsed_path != "/api/command":
            self._send_json(HTTPStatus.NOT_FOUND, {"error": "Not found"})
            return

        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Invalid Content-Length"})
            return

        raw_body = self.rfile.read(max(0, length))
        try:
            body = json.loads(raw_body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Invalid JSON body"})
            return

        if not isinstance(body, dict) or not isinstance(body.get("command"), str):
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                {"error": "Request body must be a JSON object with string 'command'"},
            )
            return

        payload = body.get("payload")
        if payload is not None and not isinstance(payload, dict):
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                {"error": "'payload' must be a JSON object when provided"},
            )
            return

        updated_state = self.server.controller.handle_command(body["command"], payload)
        self._send_json(HTTPStatus.OK, updated_state)


def create_server(
    controller: GameSessionController,
    host: str = "127.0.0.1",
    port: int = 8000,
) -> BattleWebServer:
    """Create and bind a ThreadingHTTPServer for Victory Sign (DES-010)."""
    static_dir = Path(__file__).resolve().parent / "static"
    return BattleWebServer(
        (host, port),
        _BattleRequestHandler,
        controller=controller,
        static_dir=static_dir,
        data_dir=controller.data_dir,
    )


def run_app(
    host: str = "127.0.0.1",
    port: int = 8000,
    open_browser: bool = True,
    *,
    data_dir: Path | None = None,
) -> int:
    """Run the Victory Sign local web server and background recognition loop (DES-010)."""
    resolved_data_dir = (
        Path(data_dir)
        if data_dir is not None
        else Path(__file__).resolve().parent.parent / "data"
    )
    controller = GameSessionController(resolved_data_dir)
    if not controller.startup():
        state = controller.get_state()
        print(
            f"[Victory Sign] Startup error: {state['error_message']}",
            file=sys.stderr,
        )
        return 1

    try:
        try:
            server = create_server(controller, host=host, port=port)
        except OSError:
            if port == 0:
                raise
            server = create_server(controller, host=host, port=0)
    except OSError as exc:
        print(f"[Victory Sign] Failed to bind HTTP server: {exc}", file=sys.stderr)
        controller.stop()
        return 1

    controller.start_background_loop()
    actual_port = server.server_address[1]
    url = f"http://{host}:{actual_port}/"
    print(f"[Victory Sign] Listening on {url}")
    if open_browser:
        webbrowser.open(url)

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        controller.stop()
    return 0


if __name__ == "__main__":
    raise SystemExit(run_app())
