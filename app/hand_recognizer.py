"""Camera capture and hand pose recognition module (DES-002)."""

from __future__ import annotations

import platform

import cv2
import numpy as np

from app.models import CameraError


def _get_os_preferred_backend() -> int | None:
    """Return the preferred OpenCV VideoCapture backend for the current OS."""
    system_name = platform.system()
    if system_name == "Windows":
        return getattr(cv2, "CAP_DSHOW", None)
    if system_name == "Darwin":
        return getattr(cv2, "CAP_AVFOUNDATION", None)
    return None


class CameraCapture:
    """Cross-platform OpenCV camera capture wrapper (DES-002)."""

    def __init__(
        self,
        device_index: int = 0,
        width: int = 640,
        height: int = 480,
        mirror: bool = True,
    ) -> None:
        self.device_index = device_index
        self.width = width
        self.height = height
        self.mirror = mirror
        self._cap: cv2.VideoCapture | None = None

    def open(self) -> None:
        """Open the camera device with OS-specific backend fallback."""
        self.release()

        cap: cv2.VideoCapture | None = None
        preferred_backend = _get_os_preferred_backend()
        if preferred_backend is not None:
            candidate = cv2.VideoCapture(self.device_index, preferred_backend)
            if candidate is not None and candidate.isOpened():
                cap = candidate
            elif candidate is not None:
                candidate.release()

        if cap is None:
            candidate = cv2.VideoCapture(self.device_index)
            if candidate is not None and candidate.isOpened():
                cap = candidate
            else:
                if candidate is not None:
                    candidate.release()
                raise CameraError(
                    f"Failed to open camera device {self.device_index}."
                )

        cap.set(cv2.CAP_PROP_FRAME_WIDTH, self.width)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, self.height)
        self._cap = cap

    def read_frame(self) -> np.ndarray:
        """Capture and return a BGR uint8 frame of shape (H, W, 3)."""
        if not self.is_opened() or self._cap is None:
            raise CameraError("Camera is not opened.")

        ret, frame = self._cap.read()
        if not ret or frame is None or not isinstance(frame, np.ndarray) or frame.size == 0:
            raise CameraError("Failed to read frame from camera.")

        if frame.ndim != 3 or frame.shape[2] != 3 or frame.dtype != np.uint8:
            raise CameraError("Captured frame must be BGR uint8 with shape (H, W, 3).")

        if self.mirror:
            frame = cv2.flip(frame, 1)

        return frame

    def is_opened(self) -> bool:
        """Return True if the underlying camera capture is currently open."""
        return bool(self._cap is not None and self._cap.isOpened())

    def release(self) -> None:
        """Release the underlying camera capture resource."""
        if self._cap is not None:
            try:
                self._cap.release()
            finally:
                self._cap = None
