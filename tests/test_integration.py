"""Cross-module integration tests for CR-001..CR-006 and DES-001..DES-010 (T-028).

Wires together real app.models, app.hand_recognizer, app.battle_engine,
app.web_app, static UI assets, and repository data/ assets end-to-end.

Covers REQ-001 through REQ-009, NFR-001 through NFR-005.
"""

from __future__ import annotations

import http.client
import json
import random
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

import numpy as np

from app.battle_engine import (
    REQUIRED_BGM_FILES,
    REQUIRED_SE_FILES,
    BattleDataLoader,
    BattleEngine,
)
from app.hand_recognizer import HandPoseClassifier, PoseHoldTracker
from app.models import (
    ALL_DODGE_POSES,
    SKILL_POSE_MAP,
    Difficulty,
    GamePhase,
    HoldState,
    PlayerState,
    PoseId,
    PoseResult,
    ScreenState,
)
from app.web_app import GameSessionController, create_server
from tests.test_nfr_imports import check_python310_ast, collect_disallowed_imports

REPO_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = REPO_ROOT / "data"
APP_DIR = REPO_ROOT / "app"
STATIC_DIR = APP_DIR / "static"


class _StubCamera:
    """Minimal in-memory CameraCapture stand-in for hardware-free integration tests."""

    def __init__(self) -> None:
        self._opened = False

    def open(self) -> None:
        self._opened = True

    def read_frame(self) -> np.ndarray:
        return np.zeros((48, 64, 3), dtype=np.uint8)

    def is_opened(self) -> bool:
        return self._opened

    def release(self) -> None:
        self._opened = False


class _ScriptedClassifier:
    """Deterministic pose provider for driving multi-wave integration flows."""

    def __init__(self) -> None:
        self.current_pose: PoseId | None = None
        self.closed = False

    def classify_frame(self, image_bgr: np.ndarray) -> PoseResult:
        if self.current_pose is None:
            return PoseResult(
                pose_id=None,
                similarity=0.0,
                hand_detected=False,
                landmarks=None,
            )
        return PoseResult(
            pose_id=self.current_pose,
            similarity=0.96,
            hand_detected=True,
            landmarks=np.zeros((21, 3), dtype=np.float32),
        )

    def close(self) -> None:
        self.closed = True


def _http_get_json(url: str) -> dict[str, Any]:
    with urllib.request.urlopen(url, timeout=5.0) as resp:
        assert resp.status == 200
        return json.loads(resp.read().decode("utf-8"))


def _http_post_command(
    base_url: str, command: str, payload: dict[str, Any] | None = None
) -> dict[str, Any]:
    body = json.dumps({"command": command, "payload": payload or {}}).encode("utf-8")
    req = urllib.request.Request(
        f"{base_url}/api/command",
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=5.0) as resp:
        assert resp.status == 200
        return json.loads(resp.read().decode("utf-8"))


def _start_server(
    controller: GameSessionController,
) -> tuple[Any, threading.Thread, str]:
    server = create_server(controller, host="127.0.0.1", port=0)
    port = server.server_address[1]
    thread = threading.Thread(
        target=server.serve_forever,
        kwargs={"poll_interval": 0.05},
        daemon=True,
    )
    thread.start()
    return server, thread, f"http://127.0.0.1:{port}"


class TestCrossModuleIntegrationT028(unittest.TestCase):
    """T-028: End-to-end integration tests across DES-001..DES-010 and CR-001..CR-006."""

    def test_REQ_001_REQ_002_REQ_004_REQ_008_NFR_003_real_startup_classifier_and_http_assets(
        self,
    ) -> None:
        """REQ-001, REQ-002, REQ-004, REQ-008, NFR-003: Real startup validates all 46 assets, initializes MediaPipe classifier, and serves SE/BGM (incl. Victory.wav Range) over HTTP."""
        controller = GameSessionController(DATA_DIR, camera=_StubCamera())
        self.assertTrue(controller.startup())
        server, thread, base_url = _start_server(controller)
        port = server.server_address[1]
        try:
            state = _http_get_json(f"{base_url}/api/state")
            self.assertEqual(state["screen"], ScreenState.TITLE.value)
            self.assertEqual(state["difficulty"], Difficulty.NORMAL.value)
            self.assertTrue(state["bgm_enabled"])
            self.assertEqual(state["current_bgm"], "BGM_Title.mp3")
            self.assertEqual(state["hold_required"], 2.5)

            # Real HandPoseClassifier is initialized and classifies a blank BGR frame safely.
            self.assertIsInstance(controller._classifier, HandPoseClassifier)
            assert controller._classifier is not None
            blank_result = controller._classifier.classify_frame(
                np.zeros((64, 64, 3), dtype=np.uint8)
            )
            self.assertIsNone(blank_result.pose_id)
            self.assertFalse(blank_result.hand_detected)
            self.assertEqual(blank_result.similarity, 0.0)

            # All 8 required BGM assets are served with expected MIME type and Range support.
            for bgm_file in REQUIRED_BGM_FILES:
                expected_mime = "audio/wav" if bgm_file.endswith(".wav") else "audio/mpeg"
                with self.subTest(bgm=bgm_file):
                    req = urllib.request.Request(
                        f"{base_url}/assets/bgm/{bgm_file}",
                        headers={"Range": "bytes=0-11"},
                    )
                    with urllib.request.urlopen(req, timeout=5.0) as resp:
                        self.assertEqual(resp.status, 206)
                        self.assertEqual(resp.headers.get("Content-Type"), expected_mime)
                        self.assertEqual(resp.headers.get("Accept-Ranges"), "bytes")
                        chunk = resp.read()
                        self.assertEqual(len(chunk), 12)
                        if bgm_file == "Victory.wav":
                            self.assertTrue(chunk.startswith(b"RIFF"))
                            self.assertEqual(chunk[8:12], b"WAVE")

            # All 8 required SE assets are served as audio/wav, and removed victory.wav returns 404 (CR-006).
            for se_file in REQUIRED_SE_FILES:
                with self.subTest(se=se_file):
                    with urllib.request.urlopen(
                        f"{base_url}/assets/se/{se_file}", timeout=5.0
                    ) as resp:
                        self.assertEqual(resp.status, 200)
                        self.assertEqual(resp.headers.get("Content-Type"), "audio/wav")
                        self.assertTrue(resp.read(12).startswith(b"RIFF"))

            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5.0)
            try:
                conn.request("GET", "/assets/se/victory.wav")
                resp = conn.getresponse()
                resp.read()
                self.assertEqual(resp.status, 404)
            finally:
                conn.close()
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2.0)
            controller.stop()

    def test_REQ_002_REQ_003_REQ_004_REQ_005_REQ_006_REQ_008_cr001_to_cr006_full_battle_to_victory_via_http(
        self,
    ) -> None:
        """REQ-002..REQ-006, REQ-008: Full 3-wave battle with real BattleDataLoader/BattleEngine/PoseHoldTracker/GameSessionController/BattleWebServer exercises CR-001..CR-006 through RESULT_WIN and return_title."""
        loader = BattleDataLoader(DATA_DIR)
        monsters = loader.load_monsters()
        patterns = loader.load_patterns()
        # Use real easy_1 pattern from patterns.json: Wave1=[slime, slime], Wave2=[mummy], Wave3=[ghost_knight]
        easy_patterns = {
            Difficulty.EASY: [patterns[Difficulty.EASY][0]],
            Difficulty.NORMAL: patterns[Difficulty.NORMAL],
            Difficulty.HARD: patterns[Difficulty.HARD],
        }
        engine = BattleEngine(monsters, easy_patterns, rng=random.Random(7))
        classifier = _ScriptedClassifier()
        tracker = PoseHoldTracker()  # Real default 2.5s tracker (CR-003)
        controller = GameSessionController(
            DATA_DIR,
            camera=_StubCamera(),
            classifier=classifier,  # type: ignore[arg-type]
            tracker=tracker,
            engine=engine,
            data_loader=loader,
        )
        self.assertTrue(controller.startup())
        server, thread, base_url = _start_server(controller)
        frame = np.zeros((48, 64, 3), dtype=np.uint8)
        now = 100.0

        def step_frame(pose: PoseId | None, dt: float) -> dict[str, Any]:
            nonlocal now
            now += dt
            classifier.current_pose = pose
            return controller.process_frame(frame, now)

        try:
            # Title settings & BGM toggle (CR-004)
            st = _http_post_command(base_url, "open_settings")
            self.assertEqual(st["screen"], ScreenState.TITLE_SETTINGS.value)
            st = _http_post_command(base_url, "toggle_bgm")
            self.assertFalse(st["bgm_enabled"])
            self.assertIsNone(st["current_bgm"])
            st = _http_post_command(base_url, "toggle_bgm")
            self.assertTrue(st["bgm_enabled"])
            self.assertEqual(st["current_bgm"], "BGM_Title.mp3")
            st = _http_post_command(base_url, "close_settings")
            self.assertEqual(st["screen"], ScreenState.TITLE.value)

            # Start Easy battle -> Wave 1, SPD=25, MP=10, BGM_Battle_Easy.mp3
            _http_post_command(base_url, "set_difficulty", {"difficulty": "easy"})
            st = _http_post_command(base_url, "start_game")
            self.assertEqual(st["screen"], ScreenState.BATTLE.value)
            self.assertEqual(st["current_bgm"], "BGM_Battle_Easy.mp3")
            self.assertEqual(st["hold_required"], 2.5)
            self.assertEqual(st["battle"]["wave_index"], 1)
            self.assertEqual(st["battle"]["player"]["hp"], 30)
            self.assertEqual(st["battle"]["player"]["mp"], 10)
            self.assertEqual(st["battle"]["player"]["spd"], 25)
            self.assertEqual(len(st["battle"]["enemies"]), 2)

            # CR-003: 2.4s hold does NOT execute; pose switch resets; 2.5s executes 一刀両断
            st = step_frame(PoseId.PEACE, 0.0)
            st = step_frame(PoseId.PEACE, 2.4)
            self.assertEqual(st["battle"]["phase"], GamePhase.PLAYER_TURN.value)
            st = step_frame(PoseId.PUNCH, 0.1)
            self.assertEqual(st["hold_elapsed"], 0.0)

            st = step_frame(PoseId.PEACE, 0.1)
            st = step_frame(PoseId.PEACE, 2.5)
            self.assertEqual(st["battle"]["phase"], GamePhase.PLAYER_ACTION_WAIT.value)

            # CR-002: During 2.0s PLAYER_ACTION_WAIT, help modal pauses timer and poses are ignored
            st = step_frame(PoseId.PEACE, 1.0)
            self.assertEqual(st["battle"]["phase"], GamePhase.PLAYER_ACTION_WAIT.value)
            st = _http_post_command(base_url, "open_help")
            self.assertEqual(st["screen"], ScreenState.BATTLE_HELP.value)
            step_frame(PoseId.PEACE, 5.0)  # Must not advance timer while help is open
            st = _http_post_command(base_url, "close_help")
            self.assertEqual(st["screen"], ScreenState.BATTLE.value)
            self.assertEqual(st["battle"]["phase"], GamePhase.PLAYER_ACTION_WAIT.value)

            # Re-anchor timer timestamp on first frame after resume, then elapse remaining 1.0s
            st = step_frame(None, 0.1)
            self.assertEqual(st["battle"]["phase"], GamePhase.PLAYER_ACTION_WAIT.value)
            st = step_frame(None, 1.0)
            # Surviving slime attacks -> ENEMY_ATTACK_ANNOUNCE (1.5s wait, dodge_prompt hidden)
            self.assertEqual(st["battle"]["phase"], GamePhase.ENEMY_ATTACK_ANNOUNCE.value)
            self.assertIsNone(st["battle"]["dodge_prompt"])

            # CR-002: 1.4s still announcing, 1.5s starts ENEMY_DODGE with 5.0s timer
            st = step_frame(PoseId.PEACE, 1.4)
            self.assertEqual(st["battle"]["phase"], GamePhase.ENEMY_ATTACK_ANNOUNCE.value)
            self.assertIsNone(st["battle"]["dodge_prompt"])
            st = step_frame(None, 0.1)
            self.assertEqual(st["battle"]["phase"], GamePhase.ENEMY_DODGE.value)
            self.assertIsNotNone(st["battle"]["dodge_prompt"])
            self.assertAlmostEqual(
                st["battle"]["dodge_prompt"]["time_limit_seconds"], 5.0, places=2
            )

            # CR-001 Fast Sign Bonus: dodge with remaining > 0 (2.5s continuous match) gives +2 MP (+1 HP cap 30)
            target_pose = PoseId(st["battle"]["dodge_prompt"]["target_pose"])
            mp_before_dodge = st["battle"]["player"]["mp"]
            st = step_frame(target_pose, 0.1)
            st = step_frame(target_pose, 2.5)
            self.assertEqual(st["battle"]["phase"], GamePhase.PLAYER_TURN.value)
            # Fast Sign Bonus (+2 MP) + next turn start (+10 MP)
            self.assertEqual(st["battle"]["player"]["mp"], mp_before_dodge + 12)
            self.assertTrue(any("Fast Sign Bonus" in line for line in st["battle"]["logs"]))

            # Drive through the remaining waves to victory, checking Wave 2 MP+10 carryover and Wave 3 Boss BGM
            seen_wave2 = False
            seen_wave3_boss_bgm = False
            seen_zero_sec_dodge = False
            seen_non_attack_wait = False

            for _ in range(250):
                st = _http_get_json(f"{base_url}/api/state")
                if st["screen"] == ScreenState.RESULT_WIN.value:
                    break
                self.assertEqual(st["screen"], ScreenState.BATTLE.value)
                battle = st["battle"]
                phase = battle["phase"]

                if battle["wave_index"] == 2:
                    seen_wave2 = True
                    self.assertEqual(st["current_bgm"], "BGM_Battle_Easy.mp3")
                elif battle["wave_index"] == 3:
                    seen_wave3_boss_bgm = True
                    self.assertEqual(st["current_bgm"], "BGM_Boss_Easy.mp3")

                if phase == GamePhase.PLAYER_TURN.value:
                    mp_before_wave_clear = battle["player"]["mp"]
                    wave_before = battle["wave_index"]
                    # Use 一刀両断 (PEACE, 0 MP) on alive target
                    st = step_frame(PoseId.PEACE, 0.1)
                    st = step_frame(PoseId.PEACE, 2.5)
                    self.assertEqual(
                        st["battle"]["phase"], GamePhase.PLAYER_ACTION_WAIT.value
                    )
                    st = step_frame(None, 2.0)
                    # CR-001: If enemy-less wave clear happened, verify MP increased by +10 (cap 100)
                    if (
                        st["screen"] == ScreenState.BATTLE.value
                        and st["battle"]["wave_index"] == wave_before + 1
                    ):
                        self.assertEqual(
                            st["battle"]["player"]["mp"],
                            min(100, mp_before_wave_clear + 10),
                        )
                elif phase == GamePhase.PLAYER_ACTION_WAIT.value:
                    step_frame(None, 2.0)
                elif phase == GamePhase.ENEMY_ATTACK_ANNOUNCE.value:
                    self.assertIsNone(battle["dodge_prompt"])
                    step_frame(None, 1.5)
                elif phase == GamePhase.ENEMY_ACTION_WAIT.value:
                    seen_non_attack_wait = True
                    step_frame(None, 1.0)
                elif phase == GamePhase.ENEMY_DODGE.value:
                    t_pose = PoseId(battle["dodge_prompt"]["target_pose"])
                    if not seen_zero_sec_dodge:
                        # Exercise 0-second timeout match (no Fast Sign Bonus)
                        seen_zero_sec_dodge = True
                        mp_before = battle["player"]["mp"]
                        st = step_frame(None, 4.9)
                        st = step_frame(t_pose, 0.2)
                        if st["battle"]["phase"] == GamePhase.PLAYER_TURN.value:
                            # Only +10 turn start MP, no +2 Fast Sign Bonus
                            self.assertEqual(
                                st["battle"]["player"]["mp"], min(100, mp_before + 10)
                            )
                    else:
                        step_frame(t_pose, 0.1)
                        step_frame(t_pose, 2.5)
                else:
                    self.fail(f"Unexpected battle phase during victory loop: {phase}")

            final_state = _http_get_json(f"{base_url}/api/state")
            self.assertTrue(seen_wave2, "Expected to progress through Wave 2")
            self.assertTrue(seen_wave3_boss_bgm, "Expected Wave 3 with BGM_Boss_Easy.mp3")
            self.assertEqual(final_state["screen"], ScreenState.RESULT_WIN.value)
            # CR-006: Victory BGM is Victory.wav and 'victory' is NOT emitted as SE
            self.assertEqual(final_state["current_bgm"], "Victory.wav")
            self.assertNotIn("victory", final_state["se_queue"])

            # REQ-009 / AC-009-3: Poses are ignored after RESULT_WIN
            after_pose = step_frame(PoseId.PEACE, 3.0)
            self.assertEqual(after_pose["screen"], ScreenState.RESULT_WIN.value)

            # REQ-008 / AC-008-2: return_title switches from Victory.wav back to BGM_Title.mp3
            returned = _http_post_command(base_url, "return_title")
            self.assertEqual(returned["screen"], ScreenState.TITLE.value)
            self.assertEqual(returned["current_bgm"], "BGM_Title.mp3")
            # Keep lint/coverage awareness of whether ghost knight rolled non-attack
            self.assertIsInstance(seen_non_attack_wait, bool)
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2.0)
            controller.stop()

    def test_REQ_004_REQ_006_REQ_009_cr002_cr004_cr006_non_attack_wait_and_defeat_flow(
        self,
    ) -> None:
        """REQ-004, REQ-006, REQ-009: Real Ghost Knight non-attack waits 1.0s before applying buff/SE (CR-002), and defeat stops BGM, emits defeat SE, ignores poses, and restores BGM_Title.mp3 on return_title."""
        loader = BattleDataLoader(DATA_DIR)
        monsters = loader.load_monsters()
        # Use real ghost_knight_05 from monsters.json; force deterministic 100% non-attack then lethal attack via custom wrapper pattern
        gk_non_attack = dict(monsters["ghost_knight_05"])
        gk_non_attack["skills"] = [
            s for s in monsters["ghost_knight_05"]["skills"] if s["name"] == "守りがため"
        ]
        self.assertEqual(len(gk_non_attack["skills"]), 1)
        killer = dict(monsters["demon_king_17"])
        killer["skills"] = [
            {"name": "こうげき", "rate": 100, "powerRate": 10.0, "description": "致死攻撃"}
        ]
        custom_monsters = {
            **monsters,
            "test_gk_buff": gk_non_attack,
            "test_killer": killer,
        }
        custom_patterns = {
            Difficulty.EASY: [[["test_gk_buff", "test_killer"], ["slime_01"], ["slime_01"]]],
            Difficulty.NORMAL: [[["test_gk_buff", "test_killer"], ["slime_01"], ["slime_01"]]],
            Difficulty.HARD: [[["test_gk_buff", "test_killer"], ["slime_01"], ["slime_01"]]],
        }
        engine = BattleEngine(custom_monsters, custom_patterns, rng=random.Random(1))
        classifier = _ScriptedClassifier()
        controller = GameSessionController(
            DATA_DIR,
            camera=_StubCamera(),
            classifier=classifier,  # type: ignore[arg-type]
            tracker=PoseHoldTracker(),
            engine=engine,
            data_loader=loader,
        )
        self.assertTrue(controller.startup())
        server, thread, base_url = _start_server(controller)
        frame = np.zeros((48, 64, 3), dtype=np.uint8)
        now = 200.0

        def step_frame(pose: PoseId | None, dt: float) -> dict[str, Any]:
            nonlocal now
            now += dt
            classifier.current_pose = pose
            return controller.process_frame(frame, now)

        try:
            st = _http_post_command(base_url, "start_game")
            self.assertEqual(st["current_bgm"], "BGM_Battle_Normal.mp3")

            # Player uses 力だめ (PHONE, 0 MP) -> 2.0s PLAYER_ACTION_WAIT -> Ghost Knight announces 守りがため (ENEMY_ACTION_WAIT)
            step_frame(PoseId.PHONE, 0.0)
            st = step_frame(PoseId.PHONE, 2.5)
            self.assertEqual(st["battle"]["phase"], GamePhase.PLAYER_ACTION_WAIT.value)
            st = step_frame(None, 2.0)
            self.assertEqual(st["battle"]["phase"], GamePhase.ENEMY_ACTION_WAIT.value)

            # CR-002 (AC-006-4): Before 1.0s elapses, DEF_UP buff and buff SE must NOT be applied yet
            buff_se_before = st["se_queue"].count("buff")
            st = step_frame(PoseId.PEACE, 0.9)
            self.assertEqual(st["battle"]["phase"], GamePhase.ENEMY_ACTION_WAIT.value)
            self.assertEqual(st["battle"]["enemies"][0]["statuses"], [])
            self.assertEqual(st["se_queue"].count("buff"), buff_se_before)

            # At 1.0s elapsed: buff and buff SE are applied, and next enemy announces its attack
            st = step_frame(None, 0.1)
            self.assertEqual(st["se_queue"].count("buff"), buff_se_before + 1)
            self.assertTrue(
                any(
                    s["status_type"] == "def_up"
                    for s in st["battle"]["enemies"][0]["statuses"]
                )
            )
            self.assertEqual(st["battle"]["phase"], GamePhase.ENEMY_ATTACK_ANNOUNCE.value)

            # Wait 1.5s announce -> ENEMY_DODGE -> fail dodge (timeout with wrong pose) -> lethal damage -> RESULT_LOSE
            st = step_frame(None, 1.5)
            self.assertEqual(st["battle"]["phase"], GamePhase.ENEMY_DODGE.value)
            st = step_frame(None, 5.1)

            self.assertEqual(st["screen"], ScreenState.RESULT_LOSE.value)
            self.assertEqual(st["battle"]["player"]["hp"], 0)
            self.assertIsNone(st["current_bgm"])
            self.assertIn("defeat", st["se_queue"])
            self.assertNotIn("victory", st["se_queue"])

            # REQ-009 (AC-009-3): Poses after RESULT_LOSE do not execute actions
            after_pose = step_frame(PoseId.PEACE, 3.0)
            self.assertEqual(after_pose["screen"], ScreenState.RESULT_LOSE.value)

            # REQ-009 (AC-009-2): return_title returns to TITLE and resumes BGM_Title.mp3
            returned = _http_post_command(base_url, "return_title")
            self.assertEqual(returned["screen"], ScreenState.TITLE.value)
            self.assertEqual(returned["current_bgm"], "BGM_Title.mp3")
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2.0)
            controller.stop()

    def test_REQ_001_to_REQ_009_NFR_001_NFR_002_NFR_003_cross_module_contracts_and_static_checks(
        self,
    ) -> None:
        """REQ-001..REQ-009, NFR-001..NFR-003: Verify DES-001..DES-010 contracts, asset case sensitivity, UI markers, and AST static checks."""
        # DES-001 & DES-004 defaults
        self.assertEqual(len(ALL_DODGE_POSES), 10)
        self.assertEqual(len(SKILL_POSE_MAP), 7)
        self.assertEqual(PlayerState().spd, 25)
        self.assertEqual(HoldState(current_pose=None, elapsed_seconds=0.0).required_seconds, 2.5)
        self.assertEqual(PoseHoldTracker().get_state().required_seconds, 2.5)

        # DES-005 & NFR-003 exact filename match in data/se and data/bgm
        loader = BattleDataLoader(DATA_DIR)
        validated = loader.validate_required_assets()
        self.assertEqual(len(validated), 46)
        self.assertEqual(len(REQUIRED_SE_FILES), 8)
        self.assertNotIn("victory.wav", REQUIRED_SE_FILES)
        self.assertEqual(len(REQUIRED_BGM_FILES), 8)
        self.assertIn("Victory.wav", REQUIRED_BGM_FILES)
        actual_bgm_names = {p.name for p in (DATA_DIR / "bgm").iterdir() if p.is_file()}
        for name in REQUIRED_BGM_FILES:
            self.assertIn(name, actual_bgm_names)
        self.assertFalse((DATA_DIR / "se" / "victory.wav").exists())

        # NFR-001 & NFR-002 across all app/*.py modules
        for py_file in sorted(APP_DIR.rglob("*.py")):
            source = py_file.read_text(encoding="utf-8")
            check_python310_ast(source, filename=str(py_file))
            self.assertEqual(collect_disallowed_imports(source, filename=str(py_file)), set())

        # DES-010 static UI checks for CR-001..CR-006
        html = (STATIC_DIR / "index.html").read_text(encoding="utf-8")
        js = (STATIC_DIR / "app.js").read_text(encoding="utf-8")
        self.assertIn("Fast Sign Bonus", html)
        self.assertIn("2.5秒キープ", html)
        self.assertNotIn("btn-toggle-dialog", html)
        self.assertIn('id="btn-title-settings"', html)
        self.assertIn('id="btn-toggle-bgm"', html)
        self.assertIn("/assets/bgm/${encodeURIComponent(desired)}", js)


if __name__ == "__main__":
    unittest.main()
