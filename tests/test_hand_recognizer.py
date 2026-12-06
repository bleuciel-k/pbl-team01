"""Tests for app.hand_recognizer (DES-002, DES-003, DES-004).

Covers REQ-001, REQ-004, REQ-005, REQ-006, NFR-002, NFR-003, NFR-004, NFR-005.
"""

from __future__ import annotations

import json
import math
import tempfile
import unittest
from pathlib import Path

from app.models import PoseId

from app.hand_recognizer import CameraCapture, HandPoseClassifier, PoseHoldTracker
from app.models import AssetLoadError, CameraError, HoldState, PoseId, PoseResult

REPO_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = REPO_ROOT / "data"
TEST_IMAGES_DIR = DATA_DIR / "test_images"
TEMPLATES_PATH = DATA_DIR / "pose_templates.json"
IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".bmp"}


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


class TestHandPoseClassifierClassifyAndClose(unittest.TestCase):
    """Unit and accuracy tests for HandPoseClassifier.classify_frame() and close() (DES-003)."""

    def setUp(self) -> None:
        self._tmp_dir = tempfile.TemporaryDirectory()
        self.tmp_path = Path(self._tmp_dir.name)

    def tearDown(self) -> None:
        self._tmp_dir.cleanup()

    def test_REQ_001_init_raises_asset_load_error_on_missing_invalid_json_or_missing_pose(
        self,
    ) -> None:
        """REQ-001: Missing file, JSON syntax error, missing pose, or bad schema raises AssetLoadError."""
        with patch("app.hand_recognizer.mp.solutions.hands.Hands", return_value=MagicMock()):
            # 1. Missing template file
            with self.assertRaises(AssetLoadError):
                HandPoseClassifier(self.tmp_path / "does_not_exist.json")

            # 2. Invalid JSON syntax
            broken_json = self.tmp_path / "broken.json"
            broken_json.write_text("{not valid json", encoding="utf-8")
            with self.assertRaises(AssetLoadError):
                HandPoseClassifier(broken_json)

            # 3. Missing one of the 10 required poses
            unit_vec = [0.0] * 63
            unit_vec[3] = 1.0
            missing_pose_path = self.tmp_path / "missing_pose.json"
            incomplete_templates = {
                pose.value: [unit_vec] for pose in PoseId if pose is not PoseId.PUNCH
            }
            missing_pose_path.write_text(
                json.dumps(
                    {
                        "version": "1.0",
                        "similarity_threshold": 0.85,
                        "top_k": 3,
                        "templates": incomplete_templates,
                    }
                ),
                encoding="utf-8",
            )
            with self.assertRaises(AssetLoadError):
                HandPoseClassifier(missing_pose_path)

            # 4. Empty vector list for a pose
            empty_pose_path = self.tmp_path / "empty_pose.json"
            empty_templates = {pose.value: [unit_vec] for pose in PoseId}
            empty_templates[PoseId.PEACE.value] = []
            empty_pose_path.write_text(
                json.dumps(
                    {
                        "version": "1.0",
                        "similarity_threshold": 0.85,
                        "top_k": 3,
                        "templates": empty_templates,
                    }
                ),
                encoding="utf-8",
            )
            with self.assertRaises(AssetLoadError):
                HandPoseClassifier(empty_pose_path)

            # 5. Wrong vector dimension
            bad_dim_path = self.tmp_path / "bad_dim.json"
            bad_dim_templates = {pose.value: [unit_vec] for pose in PoseId}
            bad_dim_templates[PoseId.GUN.value] = [[0.0] * 62]
            bad_dim_path.write_text(
                json.dumps(
                    {
                        "version": "1.0",
                        "similarity_threshold": 0.85,
                        "top_k": 3,
                        "templates": bad_dim_templates,
                    }
                ),
                encoding="utf-8",
            )
            with self.assertRaises(AssetLoadError):
                HandPoseClassifier(bad_dim_path)

        # 6. MediaPipe Hands initialization error
        valid_path = self.tmp_path / "valid.json"
        _write_dummy_templates(valid_path)
        with patch(
            "app.hand_recognizer.mp.solutions.hands.Hands",
            side_effect=RuntimeError("mediapipe init failure"),
        ):
            with self.assertRaises(AssetLoadError):
                HandPoseClassifier(valid_path)

    def test_REQ_005_REQ_006_classify_frame_returns_none_when_no_hand_detected(self) -> None:
        """REQ-005, REQ-006: classify_frame returns PoseResult(pose_id=None, hand_detected=False) on no hand."""
        template_path = self.tmp_path / "pose_templates.json"
        _write_dummy_templates(template_path)
        mock_hands = MagicMock()
        mock_hands.process.return_value = SimpleNamespace(multi_hand_landmarks=None)

        with patch("app.hand_recognizer.mp.solutions.hands.Hands", return_value=mock_hands):
            classifier = HandPoseClassifier(template_path)
        try:
            result = classifier.classify_frame(_make_sample_bgr_frame(48, 64))
            self.assertIsInstance(result, PoseResult)
            self.assertIsNone(result.pose_id)
            self.assertEqual(result.similarity, 0.0)
            self.assertFalse(result.hand_detected)
            self.assertIsNone(result.landmarks)
        finally:
            classifier.close()

    def test_REQ_005_REQ_006_classify_frame_returns_none_when_below_similarity_threshold(
        self,
    ) -> None:
        """REQ-005, REQ-006: Detected hand below similarity_threshold yields PoseResult(pose_id=None, ...)."""
        # Templates have energy only at index 0 (wrist x), which is always 0 after normalization.
        template_path = self.tmp_path / "pose_templates.json"
        _write_dummy_templates(template_path)

        sample = _make_sample_landmarks()
        mp_landmarks = [SimpleNamespace(x=float(x), y=float(y), z=float(z)) for x, y, z in sample]
        mock_hands = MagicMock()
        mock_hands.process.return_value = SimpleNamespace(
            multi_hand_landmarks=[SimpleNamespace(landmark=mp_landmarks)]
        )

        with patch("app.hand_recognizer.mp.solutions.hands.Hands", return_value=mock_hands):
            classifier = HandPoseClassifier(template_path, similarity_threshold=0.85)
        try:
            result = classifier.classify_frame(_make_sample_bgr_frame(48, 64))
            self.assertIsInstance(result, PoseResult)
            self.assertIsNone(result.pose_id)
            self.assertTrue(result.hand_detected)
            self.assertGreaterEqual(result.similarity, 0.0)
            self.assertLess(result.similarity, 0.85)
            self.assertIsNotNone(result.landmarks)
            assert result.landmarks is not None
            self.assertEqual(result.landmarks.shape, (21, 3))
            self.assertEqual(result.landmarks.dtype, np.float32)
        finally:
            classifier.close()

    def test_REQ_005_REQ_006_classify_frame_matches_normal_and_flip_x_highest_similarity(
        self,
    ) -> None:
        """REQ-005, REQ-006: classify_frame compares both normal and flip_x vectors and picks highest."""
        sample = _make_sample_landmarks()
        peace_vec = HandPoseClassifier.normalize_landmarks(sample, flip_x=False).tolist()
        orthogonal_vec = [0.0] * 63
        orthogonal_vec[0] = 1.0

        templates = {pose.value: [orthogonal_vec] for pose in PoseId}
        templates[PoseId.PEACE.value] = [peace_vec]

        template_path = self.tmp_path / "pose_templates.json"
        template_path.write_text(
            json.dumps(
                {
                    "version": "1.0",
                    "similarity_threshold": 0.85,
                    "top_k": 3,
                    "templates": templates,
                }
            ),
            encoding="utf-8",
        )

        mock_hands = MagicMock()
        with patch("app.hand_recognizer.mp.solutions.hands.Hands", return_value=mock_hands):
            classifier = HandPoseClassifier(template_path)
        try:
            # 1. Normal orientation matches PoseId.PEACE
            mp_normal = [SimpleNamespace(x=float(x), y=float(y), z=float(z)) for x, y, z in sample]
            mock_hands.process.return_value = SimpleNamespace(
                multi_hand_landmarks=[SimpleNamespace(landmark=mp_normal)]
            )
            res_normal = classifier.classify_frame(_make_sample_bgr_frame(48, 64))
            self.assertEqual(res_normal.pose_id, PoseId.PEACE)
            self.assertTrue(res_normal.hand_detected)
            self.assertAlmostEqual(res_normal.similarity, 1.0, places=5)

            # 2. Horizontally mirrored hand (x negated relative to wrist) also matches via flip_x=True
            mirrored = sample.copy()
            mirrored[:, 0] = 2.0 * sample[0, 0] - sample[:, 0]
            mp_mirrored = [
                SimpleNamespace(x=float(x), y=float(y), z=float(z)) for x, y, z in mirrored
            ]
            mock_hands.process.return_value = SimpleNamespace(
                multi_hand_landmarks=[SimpleNamespace(landmark=mp_mirrored)]
            )
            res_mirrored = classifier.classify_frame(_make_sample_bgr_frame(48, 64))
            self.assertEqual(res_mirrored.pose_id, PoseId.PEACE)
            self.assertTrue(res_mirrored.hand_detected)
            self.assertAlmostEqual(res_mirrored.similarity, 1.0, places=5)
        finally:
            classifier.close()

    def test_REQ_005_REQ_006_classify_frame_invalid_image_raises_value_error(self) -> None:
        """REQ-005, REQ-006: classify_frame raises ValueError for invalid BGR images."""
        template_path = self.tmp_path / "pose_templates.json"
        _write_dummy_templates(template_path)
        with patch("app.hand_recognizer.mp.solutions.hands.Hands", return_value=MagicMock()):
            classifier = HandPoseClassifier(template_path)
        try:
            for bad in (
                None,
                np.zeros((48, 64), dtype=np.uint8),
                np.zeros((48, 64, 3), dtype=np.float32),
            ):
                with self.assertRaises(ValueError):
                    classifier.classify_frame(bad)  # type: ignore[arg-type]
        finally:
            classifier.close()

    def test_REQ_005_REQ_006_close_releases_resources_and_is_idempotent(self) -> None:
        """REQ-005, REQ-006: close() releases MediaPipe Hands once and prevents later use."""
        template_path = self.tmp_path / "pose_templates.json"
        _write_dummy_templates(template_path)
        mock_hands = MagicMock()
        with patch("app.hand_recognizer.mp.solutions.hands.Hands", return_value=mock_hands):
            classifier = HandPoseClassifier(template_path)

        classifier.close()
        mock_hands.close.assert_called_once()

        # Calling close() a second time is safe and idempotent.
        classifier.close()
        mock_hands.close.assert_called_once()

        with self.assertRaises(AssetLoadError):
            classifier.classify_frame(_make_sample_bgr_frame(48, 64))

    def test_REQ_001_REQ_005_REQ_006_NFR_005_classify_frame_real_images_accuracy_90_percent(
        self,
    ) -> None:
        """REQ-001, REQ-005, REQ-006, NFR-005: All 10 poses achieve >= 9/10 accuracy and none/ returns None."""
        classifier = HandPoseClassifier(TEMPLATES_PATH)
        try:
            sample_for_determinism: tuple[np.ndarray, PoseResult] | None = None

            for pose in PoseId:
                pose_dir = TEST_IMAGES_DIR / pose.value
                image_paths = sorted(
                    p for p in pose_dir.iterdir()
                    if p.is_file() and p.suffix.lower() in IMAGE_EXTENSIONS
                )
                self.assertGreaterEqual(
                    len(image_paths),
                    10,
                    f"Expected at least 10 images in {pose_dir}",
                )

                correct = 0
                for img_path in image_paths[:10]:
                    image_bgr = cv2.imread(str(img_path))
                    self.assertIsNotNone(image_bgr, f"Failed to read image: {img_path}")
                    assert image_bgr is not None
                    result = classifier.classify_frame(image_bgr)
                    self.assertIsInstance(result, PoseResult)
                    self.assertGreaterEqual(result.similarity, 0.0)
                    self.assertLessEqual(result.similarity, 1.0)
                    if result.pose_id == pose:
                        correct += 1
                        self.assertTrue(result.hand_detected)
                        self.assertIsNotNone(result.landmarks)
                        assert result.landmarks is not None
                        self.assertEqual(result.landmarks.shape, (21, 3))
                        self.assertEqual(result.landmarks.dtype, np.float32)
                        if sample_for_determinism is None:
                            sample_for_determinism = (image_bgr, result)

                self.assertGreaterEqual(
                    correct,
                    9,
                    f"Pose '{pose.value}' accuracy {correct}/10 is below required 9/10 (90%)",
                )

            # Negative samples (no hand) must return pose_id=None.
            none_dir = TEST_IMAGES_DIR / "none"
            none_paths = sorted(
                p for p in none_dir.iterdir()
                if p.is_file() and p.suffix.lower() in IMAGE_EXTENSIONS
            )
            self.assertGreaterEqual(len(none_paths), 1)
            for img_path in none_paths:
                image_bgr = cv2.imread(str(img_path))
                self.assertIsNotNone(image_bgr, f"Failed to read negative image: {img_path}")
                assert image_bgr is not None
                result = classifier.classify_frame(image_bgr)
                self.assertIsNone(
                    result.pose_id,
                    f"Expected pose_id=None for negative image {img_path.name}, got {result.pose_id}",
                )

            # Determinism check (DES-003): re-classifying an earlier static image produces the exact same result.
            self.assertIsNotNone(sample_for_determinism)
            assert sample_for_determinism is not None
            saved_img, first_result = sample_for_determinism
            second_result = classifier.classify_frame(saved_img)
            self.assertEqual(second_result.pose_id, first_result.pose_id)
            self.assertEqual(second_result.hand_detected, first_result.hand_detected)
            self.assertAlmostEqual(second_result.similarity, first_result.similarity, places=5)
        finally:
            classifier.close()


if __name__ == "__main__":
    unittest.main()
