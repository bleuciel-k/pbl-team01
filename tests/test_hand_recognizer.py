"""Tests for pose templates and test image dataset (T-004, DES-003).

Covers REQ-001, REQ-005, REQ-006, NFR-005.
"""

from __future__ import annotations

import json
import math
import unittest
from pathlib import Path

from app.models import PoseId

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


if __name__ == "__main__":
    unittest.main()
