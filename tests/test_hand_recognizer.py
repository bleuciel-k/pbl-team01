"""Tests for app.hand_recognizer (DES-002, DES-003, DES-004).

Covers REQ-001, REQ-004, REQ-005, REQ-006, NFR-002, NFR-003, NFR-004, NFR-005.
"""

from __future__ import annotations

import json
import math
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import cv2
import numpy as np

from app.hand_recognizer import CameraCapture, HandPoseClassifier, PoseHoldTracker
from app.models import AssetLoadError, CameraError, HoldState, PoseId

REPO_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = REPO_ROOT / "data"
TEST_IMAGES_DIR = DATA_DIR / "test_images"
TEMPLATES_PATH = DATA_DIR / "pose_templates.json"
IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".bmp"}


def _make_sample_bgr_frame(height: int = 4, width: int = 6) -> np.ndarray:
    """Create a deterministic asymmetric BGR uint8 frame for mirror testing."""
    frame = np.zeros((height, width, 3), dtype=np.uint8)
    for x in range(width):
        frame[:, x, 0] = (x * 10) % 256
        frame[:, x, 1] = (x * 20) % 256
        frame[:, x, 2] = (x * 30) % 256
    return frame


class TestCameraCapture(unittest.TestCase):
    """Unit tests for CameraCapture (DES-002)."""

    def test_REQ_004_NFR_004_open_and_read_frame_returns_bgr_uint8(self) -> None:
        """REQ-004, NFR-004: open() succeeds and read_frame() returns BGR uint8 (H, W, 3)."""
        sample_frame = _make_sample_bgr_frame(48, 64)
        mock_cap = MagicMock()
        mock_cap.isOpened.return_value = True
        mock_cap.read.return_value = (True, sample_frame)

        with patch("app.hand_recognizer.cv2.VideoCapture", return_value=mock_cap) as mock_vc:
            cam = CameraCapture(device_index=0, width=640, height=480, mirror=False)
            cam.open()

            self.assertTrue(cam.is_opened())
            mock_vc.assert_called()
            mock_cap.set.assert_any_call(cv2.CAP_PROP_FRAME_WIDTH, 640)
            mock_cap.set.assert_any_call(cv2.CAP_PROP_FRAME_HEIGHT, 480)

            frame = cam.read_frame()
            self.assertIsInstance(frame, np.ndarray)
            self.assertEqual(frame.dtype, np.uint8)
            self.assertEqual(frame.shape, (48, 64, 3))
            np.testing.assert_array_equal(frame, sample_frame)

    def test_REQ_004_NFR_004_mirror_true_flips_and_mirror_false_preserves(self) -> None:
        """REQ-004, NFR-004: mirror=True flips horizontally and mirror=False does not flip."""
        sample_frame = _make_sample_bgr_frame(4, 6)
        mock_cap = MagicMock()
        mock_cap.isOpened.return_value = True
        mock_cap.read.return_value = (True, sample_frame.copy())

        with patch("app.hand_recognizer.cv2.VideoCapture", return_value=mock_cap):
            cam_mirrored = CameraCapture(mirror=True)
            cam_mirrored.open()
            mirrored_frame = cam_mirrored.read_frame()
            np.testing.assert_array_equal(mirrored_frame, np.fliplr(sample_frame))

            cam_plain = CameraCapture(mirror=False)
            cam_plain.open()
            plain_frame = cam_plain.read_frame()
            np.testing.assert_array_equal(plain_frame, sample_frame)

    def test_NFR_003_windows_backend_fallback_to_default(self) -> None:
        """NFR-003: On Windows, falls back to default backend when CAP_DSHOW fails."""
        failed_cap = MagicMock()
        failed_cap.isOpened.return_value = False
        fallback_cap = MagicMock()
        fallback_cap.isOpened.return_value = True

        with (
            patch("app.hand_recognizer.platform.system", return_value="Windows"),
            patch(
                "app.hand_recognizer.cv2.VideoCapture",
                side_effect=[failed_cap, fallback_cap],
            ) as mock_vc,
        ):
            cam = CameraCapture(device_index=1)
            cam.open()

            self.assertTrue(cam.is_opened())
            self.assertEqual(mock_vc.call_count, 2)
            self.assertEqual(mock_vc.call_args_list[0].args, (1, cv2.CAP_DSHOW))
            self.assertEqual(mock_vc.call_args_list[1].args, (1,))
            failed_cap.release.assert_called_once()

    def test_NFR_003_macos_backend_fallback_to_default(self) -> None:
        """NFR-003: On macOS, falls back to default backend when CAP_AVFOUNDATION fails."""
        failed_cap = MagicMock()
        failed_cap.isOpened.return_value = False
        fallback_cap = MagicMock()
        fallback_cap.isOpened.return_value = True

        with (
            patch("app.hand_recognizer.platform.system", return_value="Darwin"),
            patch(
                "app.hand_recognizer.cv2.VideoCapture",
                side_effect=[failed_cap, fallback_cap],
            ) as mock_vc,
        ):
            cam = CameraCapture(device_index=0)
            cam.open()

            self.assertTrue(cam.is_opened())
            self.assertEqual(mock_vc.call_count, 2)
            self.assertEqual(mock_vc.call_args_list[0].args, (0, cv2.CAP_AVFOUNDATION))
            self.assertEqual(mock_vc.call_args_list[1].args, (0,))
            failed_cap.release.assert_called_once()

    def test_REQ_004_NFR_003_open_raises_camera_error_when_unavailable(self) -> None:
        """REQ-004, NFR-003: Raises CameraError when camera is disconnected or permission denied."""
        failed_cap_os = MagicMock()
        failed_cap_os.isOpened.return_value = False
        failed_cap_default = MagicMock()
        failed_cap_default.isOpened.return_value = False

        with (
            patch("app.hand_recognizer.platform.system", return_value="Windows"),
            patch(
                "app.hand_recognizer.cv2.VideoCapture",
                side_effect=[failed_cap_os, failed_cap_default],
            ),
        ):
            cam = CameraCapture(device_index=0)
            with self.assertRaises(CameraError):
                cam.open()
            self.assertFalse(cam.is_opened())

    def test_REQ_004_read_frame_raises_camera_error_when_not_opened_or_disconnected(self) -> None:
        """REQ-004: Raises CameraError when read_frame() is called before open() or on disconnect."""
        cam = CameraCapture()
        with self.assertRaises(CameraError):
            cam.read_frame()

        mock_cap = MagicMock()
        mock_cap.isOpened.return_value = True
        mock_cap.read.return_value = (False, None)

        with patch("app.hand_recognizer.cv2.VideoCapture", return_value=mock_cap):
            cam.open()
            with self.assertRaises(CameraError):
                cam.read_frame()

    def test_REQ_004_NFR_002_release_closes_camera_and_sets_is_opened_false(self) -> None:
        """REQ-004, NFR-002: release() frees resources and sets is_opened() to False."""
        mock_cap = MagicMock()
        mock_cap.isOpened.return_value = True

        with patch("app.hand_recognizer.cv2.VideoCapture", return_value=mock_cap):
            cam = CameraCapture()
            cam.open()
            self.assertTrue(cam.is_opened())

            cam.release()
            self.assertFalse(cam.is_opened())
            mock_cap.release.assert_called_once()

            # Calling release() again should be safe and not fail.
            cam.release()
            self.assertFalse(cam.is_opened())


def _write_dummy_templates(path: Path) -> None:
    """Create a minimal valid pose_templates.json covering all 10 PoseId values."""
    unit_vec = [0.0] * 63
    unit_vec[0] = 1.0
    payload = {
        "version": "1.0",
        "similarity_threshold": 0.85,
        "top_k": 3,
        "templates": {pose.value: [unit_vec] for pose in PoseId},
    }
    path.write_text(json.dumps(payload), encoding="utf-8")


def _make_sample_landmarks() -> np.ndarray:
    """Create deterministic (21, 3) float32 hand landmarks with non-zero wrist-to-MCP9."""
    coords = np.zeros((21, 3), dtype=np.float32)
    coords[0] = [0.4, 0.7, 0.05]
    for i in range(1, 21):
        coords[i] = [0.4 + 0.02 * i, 0.7 - 0.03 * i, -0.01 * i]
    return coords


class TestHandPoseClassifierNormalizationAndExtraction(unittest.TestCase):
    """Unit tests for HandPoseClassifier extraction & normalization (DES-003)."""

    def setUp(self) -> None:
        self._tmp_dir = tempfile.TemporaryDirectory()
        self.template_path = Path(self._tmp_dir.name) / "pose_templates.json"
        _write_dummy_templates(self.template_path)

    def tearDown(self) -> None:
        self._tmp_dir.cleanup()

    def _create_classifier(self) -> tuple[HandPoseClassifier, MagicMock]:
        mock_hands = MagicMock()
        with patch("app.hand_recognizer.mp.solutions.hands.Hands", return_value=mock_hands):
            classifier = HandPoseClassifier(self.template_path)
        return classifier, mock_hands

    def test_REQ_004_REQ_005_REQ_006_NFR_002_normalize_translation_scale_and_l2_unit(
        self,
    ) -> None:
        """REQ-004, REQ-005, REQ-006, NFR-002: Translation/scale invariant 63D L2 unit vector."""
        classifier, _ = self._create_classifier()
        try:
            base = _make_sample_landmarks()
            translated = base + np.array([10.0, -5.0, 2.5], dtype=np.float32)
            scaled = base[0] + (base - base[0]) * 3.5

            vec_base = classifier.normalize_landmarks(base, flip_x=False)
            vec_translated = classifier.normalize_landmarks(translated, flip_x=False)
            vec_scaled = classifier.normalize_landmarks(scaled, flip_x=False)

            self.assertEqual(vec_base.shape, (63,))
            self.assertEqual(vec_base.dtype, np.float32)
            self.assertAlmostEqual(float(np.linalg.norm(vec_base)), 1.0, places=5)
            # Point 0 (wrist) must be translated to the origin (0, 0, 0).
            np.testing.assert_allclose(vec_base[:3], [0.0, 0.0, 0.0], atol=1e-6)
            np.testing.assert_allclose(vec_base, vec_translated, atol=1e-5)
            np.testing.assert_allclose(vec_base, vec_scaled, atol=1e-5)
        finally:
            classifier.close()

    def test_REQ_005_REQ_006_normalize_zero_distance_prevents_zero_division(self) -> None:
        """REQ-005, REQ-006: Zero distance between point 0 and point 9 uses eps=1e-6 safely."""
        classifier, _ = self._create_classifier()
        try:
            degenerate = np.zeros((21, 3), dtype=np.float32)
            degenerate[:] = np.array([0.5, 0.5, 0.0], dtype=np.float32)
            # Point 0 and point 9 coincide, while point 1 differs slightly.
            degenerate[1] = np.array([0.5, 0.6, 0.0], dtype=np.float32)

            vec = classifier.normalize_landmarks(degenerate, flip_x=False)
            self.assertEqual(vec.shape, (63,))
            self.assertEqual(vec.dtype, np.float32)
            self.assertTrue(np.all(np.isfinite(vec)))
            self.assertAlmostEqual(float(np.linalg.norm(vec)), 1.0, places=5)

            all_same = np.ones((21, 3), dtype=np.float32) * 0.25
            vec_zero = classifier.normalize_landmarks(all_same, flip_x=False)
            self.assertEqual(vec_zero.shape, (63,))
            self.assertEqual(vec_zero.dtype, np.float32)
            self.assertTrue(np.all(np.isfinite(vec_zero)))
        finally:
            classifier.close()

    def test_REQ_005_REQ_006_normalize_flip_x_mirrors_x_coordinates(self) -> None:
        """REQ-005, REQ-006: flip_x=True negates x-coordinates while preserving y and z."""
        classifier, _ = self._create_classifier()
        try:
            landmarks = _make_sample_landmarks()
            vec_normal = classifier.normalize_landmarks(landmarks, flip_x=False).reshape(21, 3)
            vec_flipped = classifier.normalize_landmarks(landmarks, flip_x=True).reshape(21, 3)

            np.testing.assert_allclose(vec_flipped[:, 0], -vec_normal[:, 0], atol=1e-6)
            np.testing.assert_allclose(vec_flipped[:, 1:], vec_normal[:, 1:], atol=1e-6)
        finally:
            classifier.close()

    def test_REQ_004_NFR_002_normalize_invalid_input_raises_value_error(self) -> None:
        """REQ-004, NFR-002: Invalid landmark shape, dtype, or NaN/Inf raises ValueError."""
        classifier, _ = self._create_classifier()
        try:
            invalid_inputs = [
                None,
                np.zeros((20, 3), dtype=np.float32),
                np.zeros((21, 2), dtype=np.float32),
                np.zeros((63,), dtype=np.float32),
                np.array([["a", "b", "c"]] * 21),
                np.zeros((21, 3), dtype=bool),
                np.full((21, 3), np.nan, dtype=np.float32),
            ]
            for bad in invalid_inputs:
                with self.assertRaises(ValueError):
                    classifier.normalize_landmarks(bad)  # type: ignore[arg-type]
        finally:
            classifier.close()

    def test_REQ_004_NFR_004_extract_landmarks_detected_and_undetected(self) -> None:
        """REQ-004, NFR-004: extract_landmarks returns (21, 3) float32 on hit and None on miss."""
        classifier, mock_hands = self._create_classifier()
        try:
            sample = _make_sample_landmarks()
            mp_landmarks = [SimpleNamespace(x=float(x), y=float(y), z=float(z)) for x, y, z in sample]
            mock_hands.process.return_value = SimpleNamespace(
                multi_hand_landmarks=[SimpleNamespace(landmark=mp_landmarks)]
            )

            frame_bgr = _make_sample_bgr_frame(48, 64)
            extracted = classifier.extract_landmarks(frame_bgr)
            self.assertIsNotNone(extracted)
            assert extracted is not None
            self.assertEqual(extracted.shape, (21, 3))
            self.assertEqual(extracted.dtype, np.float32)
            np.testing.assert_allclose(extracted, sample, atol=1e-6)

            mock_hands.process.return_value = SimpleNamespace(multi_hand_landmarks=None)
            self.assertIsNone(classifier.extract_landmarks(frame_bgr))
        finally:
            classifier.close()

    def test_REQ_004_NFR_002_extract_landmarks_invalid_image_raises_value_error(self) -> None:
        """REQ-004, NFR-002: extract_landmarks raises ValueError for None or invalid shape/dtype."""
        classifier, _ = self._create_classifier()
        try:
            invalid_images = [
                None,
                np.zeros((48, 64), dtype=np.uint8),
                np.zeros((48, 64, 4), dtype=np.uint8),
                np.zeros((0, 64, 3), dtype=np.uint8),
                np.zeros((48, 64, 3), dtype=np.float32),
            ]
            for bad in invalid_images:
                with self.assertRaises(ValueError):
                    classifier.extract_landmarks(bad)  # type: ignore[arg-type]
        finally:
            classifier.close()

    def test_REQ_004_init_raises_asset_load_error_when_template_missing(self) -> None:
        """REQ-004: HandPoseClassifier raises AssetLoadError if template_path is missing."""
        missing = Path(self._tmp_dir.name) / "missing.json"
        with patch("app.hand_recognizer.mp.solutions.hands.Hands", return_value=MagicMock()):
            with self.assertRaises(AssetLoadError):
                HandPoseClassifier(missing)


class TestPoseHoldTracker(unittest.TestCase):
    """Unit tests for PoseHoldTracker (DES-004)."""

    def test_REQ_005_REQ_006_invalid_hold_seconds_raises_value_error(self) -> None:
        """REQ-005, REQ-006: PoseHoldTracker raises ValueError when hold_seconds <= 0."""
        for invalid in (0.0, -0.1, -3.0):
            with self.assertRaises(ValueError):
                PoseHoldTracker(hold_seconds=invalid)

    def test_REQ_005_REQ_006_confirms_pose_after_continuous_3_seconds(self) -> None:
        """REQ-005, REQ-006: Same non-None pose held >= 3.0s sets confirmed_pose."""
        tracker = PoseHoldTracker(hold_seconds=3.0)

        state0 = tracker.update(PoseId.PEACE, timestamp=10.0)
        self.assertIsInstance(state0, HoldState)
        self.assertEqual(state0.current_pose, PoseId.PEACE)
        self.assertAlmostEqual(state0.elapsed_seconds, 0.0)
        self.assertEqual(state0.required_seconds, 3.0)
        self.assertIsNone(state0.confirmed_pose)

        state1 = tracker.update(PoseId.PEACE, timestamp=12.9)
        self.assertEqual(state1.current_pose, PoseId.PEACE)
        self.assertAlmostEqual(state1.elapsed_seconds, 2.9)
        self.assertIsNone(state1.confirmed_pose)

        state2 = tracker.update(PoseId.PEACE, timestamp=13.0)
        self.assertEqual(state2.current_pose, PoseId.PEACE)
        self.assertAlmostEqual(state2.elapsed_seconds, 3.0)
        self.assertEqual(state2.confirmed_pose, PoseId.PEACE)

        state3 = tracker.update(PoseId.PEACE, timestamp=14.5)
        self.assertEqual(state3.current_pose, PoseId.PEACE)
        self.assertAlmostEqual(state3.elapsed_seconds, 4.5)
        self.assertEqual(state3.confirmed_pose, PoseId.PEACE)

    def test_REQ_005_REQ_006_resets_immediately_on_pose_change_or_none_at_2_9_seconds(
        self,
    ) -> None:
        """REQ-005, REQ-006: Switching pose or receiving None at 2.9s resets immediately."""
        tracker = PoseHoldTracker(hold_seconds=3.0)

        tracker.update(PoseId.PEACE, timestamp=0.0)
        mid = tracker.update(PoseId.PEACE, timestamp=2.9)
        self.assertAlmostEqual(mid.elapsed_seconds, 2.9)
        self.assertIsNone(mid.confirmed_pose)

        # Switching to another pose resets elapsed_seconds and confirmed_pose.
        switched = tracker.update(PoseId.PUNCH, timestamp=3.0)
        self.assertEqual(switched.current_pose, PoseId.PUNCH)
        self.assertAlmostEqual(switched.elapsed_seconds, 0.0)
        self.assertIsNone(switched.confirmed_pose)

        # Hold new pose for 2.9s, then receive None -> immediate reset.
        tracker.update(PoseId.PUNCH, timestamp=5.9)
        cleared = tracker.update(None, timestamp=6.0)
        self.assertIsNone(cleared.current_pose)
        self.assertAlmostEqual(cleared.elapsed_seconds, 0.0)
        self.assertIsNone(cleared.confirmed_pose)

    def test_REQ_005_REQ_006_reset_and_get_state_return_initial_hold_state(self) -> None:
        """REQ-005, REQ-006: get_state() reflects current HoldState and reset() clears all."""
        tracker = PoseHoldTracker(hold_seconds=3.0)

        initial = tracker.get_state()
        self.assertEqual(
            initial,
            HoldState(
                current_pose=None,
                elapsed_seconds=0.0,
                required_seconds=3.0,
                confirmed_pose=None,
            ),
        )

        tracker.update(PoseId.GUN, timestamp=1.0)
        tracker.update(PoseId.GUN, timestamp=4.2)
        confirmed_state = tracker.get_state()
        self.assertEqual(confirmed_state.current_pose, PoseId.GUN)
        self.assertAlmostEqual(confirmed_state.elapsed_seconds, 3.2)
        self.assertEqual(confirmed_state.required_seconds, 3.0)
        self.assertEqual(confirmed_state.confirmed_pose, PoseId.GUN)

        tracker.reset()
        after_reset = tracker.get_state()
        self.assertEqual(
            after_reset,
            HoldState(
                current_pose=None,
                elapsed_seconds=0.0,
                required_seconds=3.0,
                confirmed_pose=None,
            ),
        )


class TestPoseTemplatesAndTestImages(unittest.TestCase):
    """Validate test image dataset and pose_templates.json schema (DES-003)."""

    def test_REQ_001_NFR_005_test_images_exist_and_counts(self) -> None:
        """REQ-001, NFR-005: data/test_images/ has 10 images per pose and none/ negative samples."""
        self.assertTrue(TEST_IMAGES_DIR.is_dir(), f"Missing directory: {TEST_IMAGES_DIR}")

        for pose in PoseId:
            pose_dir = TEST_IMAGES_DIR / pose.value
            self.assertTrue(pose_dir.is_dir(), f"Missing pose directory: {pose_dir}")
            images = [
                p for p in pose_dir.iterdir()
                if p.is_file() and p.suffix.lower() in IMAGE_EXTENSIONS
            ]
            self.assertGreaterEqual(
                len(images),
                10,
                f"Expected at least 10 images in {pose_dir}, found {len(images)}",
            )

        none_dir = TEST_IMAGES_DIR / "none"
        self.assertTrue(none_dir.is_dir(), f"Missing negative sample directory: {none_dir}")
        none_images = [
            p for p in none_dir.iterdir()
            if p.is_file() and p.suffix.lower() in IMAGE_EXTENSIONS
        ]
        self.assertGreaterEqual(
            len(none_images),
            1,
            f"Expected at least 1 negative sample image in {none_dir}",
        )

    def test_REQ_001_REQ_005_REQ_006_pose_templates_schema(self) -> None:
        """REQ-001, REQ-005, REQ-006: data/pose_templates.json matches DES-003 schema."""
        self.assertTrue(TEMPLATES_PATH.is_file(), f"Missing template file: {TEMPLATES_PATH}")
        data = json.loads(TEMPLATES_PATH.read_text(encoding="utf-8"))
        self.assertIsInstance(data, dict)

        self.assertIsInstance(data.get("version"), str)
        self.assertTrue(data["version"])

        threshold = data.get("similarity_threshold")
        self.assertIsInstance(threshold, (int, float))
        self.assertGreater(float(threshold), 0.0)
        self.assertLessEqual(float(threshold), 1.0)

        top_k = data.get("top_k")
        self.assertIsInstance(top_k, int)
        self.assertGreater(top_k, 0)

        templates = data.get("templates")
        self.assertIsInstance(templates, dict)
        expected_keys = {pose.value for pose in PoseId}
        self.assertEqual(set(templates.keys()), expected_keys)

        for pose_key, vectors in templates.items():
            self.assertIsInstance(vectors, list, f"{pose_key} templates must be a list")
            self.assertGreater(len(vectors), 0, f"{pose_key} templates must not be empty")
            for idx, vec in enumerate(vectors):
                self.assertIsInstance(vec, list, f"{pose_key}[{idx}] must be a list")
                self.assertEqual(len(vec), 63, f"{pose_key}[{idx}] must have 63 dimensions")
                for val in vec:
                    self.assertIsInstance(val, (int, float))
                    self.assertTrue(math.isfinite(float(val)))
                norm = math.sqrt(sum(float(v) * float(v) for v in vec))
                self.assertAlmostEqual(
                    norm,
                    1.0,
                    places=4,
                    msg=f"{pose_key}[{idx}] must be L2-normalized (norm={norm})",
                )


if __name__ == "__main__":
    unittest.main()
