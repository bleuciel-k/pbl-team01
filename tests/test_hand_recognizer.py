"""Tests for CameraCapture in app.hand_recognizer (DES-002).

Covers REQ-004, NFR-002, NFR-003, NFR-004.
"""

from __future__ import annotations

import unittest
from unittest.mock import MagicMock, patch

import cv2
import numpy as np

from app.hand_recognizer import CameraCapture
from app.models import CameraError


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


if __name__ == "__main__":
    unittest.main()
