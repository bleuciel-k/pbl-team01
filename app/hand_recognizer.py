"""Camera capture and hand pose recognition module (DES-002, DES-003, DES-004)."""

from __future__ import annotations

import json
import math
import platform
from pathlib import Path

import cv2
import mediapipe as mp
import numpy as np

from app.models import AssetLoadError, CameraError, HoldState, PoseId, PoseResult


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


def _load_pose_templates(
    template_path: Path,
) -> tuple[dict[PoseId, np.ndarray], float, int]:
    """Load and validate pose template vectors from JSON."""
    path = Path(template_path)
    if not path.is_file():
        raise AssetLoadError(f"Pose template file not found: {path}")

    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise AssetLoadError(f"Failed to load pose templates from {path}: {exc}") from exc

    if not isinstance(payload, dict) or not isinstance(payload.get("templates"), dict):
        raise AssetLoadError(f"Invalid pose template schema in {path}.")

    raw_templates = payload["templates"]
    templates: dict[PoseId, np.ndarray] = {}
    for pose in PoseId:
        vectors = raw_templates.get(pose.value)
        if not isinstance(vectors, list) or not vectors:
            raise AssetLoadError(
                f"Missing or empty template vectors for pose '{pose.value}' in {path}."
            )
        try:
            arr = np.asarray(vectors, dtype=np.float32)
        except (TypeError, ValueError) as exc:
            raise AssetLoadError(
                f"Invalid template vectors for pose '{pose.value}' in {path}: {exc}"
            ) from exc
        if arr.ndim != 2 or arr.shape[1] != 63 or not np.all(np.isfinite(arr)):
            raise AssetLoadError(
                f"Invalid template vector shape for pose '{pose.value}' in {path}."
            )
        norms = np.linalg.norm(arr, axis=1, keepdims=True)
        arr = np.where(norms > 1e-6, arr / np.maximum(norms, 1e-6), arr).astype(np.float32)
        templates[pose] = arr

    try:
        default_threshold = float(payload.get("similarity_threshold", 0.85))
        top_k = int(payload.get("top_k", 3))
    except (TypeError, ValueError) as exc:
        raise AssetLoadError(f"Invalid pose template metadata in {path}: {exc}") from exc
    return templates, default_threshold, top_k


class HandPoseClassifier:
    """MediaPipe Hands landmark extractor and pose classifier (DES-003)."""

    _EPS = 1e-6

    def __init__(
        self,
        template_path: Path,
        min_detection_confidence: float = 0.5,
        similarity_threshold: float | None = None,
    ) -> None:
        self._templates, default_threshold, self._top_k = _load_pose_templates(
            Path(template_path)
        )
        self.similarity_threshold = (
            float(similarity_threshold)
            if similarity_threshold is not None
            else default_threshold
        )
        self._hands = None
        try:
            self._hands = mp.solutions.hands.Hands(
                static_image_mode=True,
                max_num_hands=1,
                min_detection_confidence=min_detection_confidence,
            )
        except Exception as exc:
            raise AssetLoadError(
                f"Failed to initialize MediaPipe Hands: {exc}"
            ) from exc

    def extract_landmarks(self, image_bgr: np.ndarray) -> np.ndarray | None:
        """Extract 21 3D hand landmarks of shape (21, 3) float32 from a BGR uint8 image."""
        if (
            image_bgr is None
            or not isinstance(image_bgr, np.ndarray)
            or image_bgr.ndim != 3
            or image_bgr.shape[0] <= 0
            or image_bgr.shape[1] <= 0
            or image_bgr.shape[2] != 3
            or image_bgr.dtype != np.uint8
        ):
            raise ValueError(
                "image_bgr must be a non-empty uint8 numpy.ndarray with shape (H, W, 3)."
            )

        if self._hands is None:
            raise AssetLoadError("MediaPipe Hands is not initialized or already closed.")

        image_rgb = cv2.cvtColor(image_bgr, cv2.COLOR_BGR2RGB)
        results = self._hands.process(image_rgb)
        if results is not None and getattr(results, "multi_hand_landmarks", None):
            hand_landmarks = results.multi_hand_landmarks[0]
            coords = np.array(
                [[lm.x, lm.y, lm.z] for lm in hand_landmarks.landmark],
                dtype=np.float32,
            )
        else:
            # Fallback with border padding for hands close to frame edges/camera.
            h, w = image_rgb.shape[:2]
            pad_y = max(1, h // 4)
            pad_x = max(1, w // 4)
            padded_rgb = cv2.copyMakeBorder(
                image_rgb,
                pad_y,
                pad_y,
                pad_x,
                pad_x,
                cv2.BORDER_CONSTANT,
                value=(0, 0, 0),
            )
            results = self._hands.process(padded_rgb)
            if results is None or not getattr(results, "multi_hand_landmarks", None):
                return None

            ph, pw = padded_rgb.shape[:2]
            scale_x = pw / float(w)
            hand_landmarks = results.multi_hand_landmarks[0]
            coords = np.array(
                [
                    [
                        (lm.x * pw - pad_x) / float(w),
                        (lm.y * ph - pad_y) / float(h),
                        lm.z * scale_x,
                    ]
                    for lm in hand_landmarks.landmark
                ],
                dtype=np.float32,
            )

        if coords.shape != (21, 3):
            raise ValueError(
                f"Expected 21 hand landmarks of shape (21, 3), got {coords.shape}."
            )
        return coords

    @staticmethod
    def normalize_landmarks(
        landmarks: np.ndarray, flip_x: bool = False
    ) -> np.ndarray:
        """Normalize (21, 3) landmarks into a 63-D L2 unit vector (float32)."""
        if (
            landmarks is None
            or not isinstance(landmarks, np.ndarray)
            or landmarks.shape != (21, 3)
            or not np.issubdtype(landmarks.dtype, np.number)
            or landmarks.dtype == np.bool_
            or not np.all(np.isfinite(landmarks))
        ):
            raise ValueError(
                "landmarks must be a finite numeric numpy.ndarray with shape (21, 3)."
            )

        coords = landmarks.astype(np.float32, copy=True)
        coords = coords - coords[0]
        scale = float(np.linalg.norm(coords[9]))
        coords = coords / max(scale, HandPoseClassifier._EPS)
        if flip_x:
            coords[:, 0] = -coords[:, 0]

        vec = coords.reshape(-1).astype(np.float32)
        norm = float(np.linalg.norm(vec))
        if norm > HandPoseClassifier._EPS:
            vec = (vec / norm).astype(np.float32)
        return vec

    def classify_frame(self, image_bgr: np.ndarray) -> PoseResult:
        """Classify a BGR uint8 frame into one of the 10 poses or None (DES-003)."""
        landmarks = self.extract_landmarks(image_bgr)
        if landmarks is None:
            return PoseResult(
                pose_id=None,
                similarity=0.0,
                hand_detected=False,
                landmarks=None,
            )

        vec_normal = self.normalize_landmarks(landmarks, flip_x=False)
        vec_flipped = self.normalize_landmarks(landmarks, flip_x=True)

        best_pose: PoseId | None = None
        best_sim = -1.0
        for pose, template_matrix in self._templates.items():
            sim_normal = float(np.max(template_matrix @ vec_normal))
            sim_flipped = float(np.max(template_matrix @ vec_flipped))
            pose_sim = max(sim_normal, sim_flipped)
            if pose_sim > best_sim:
                best_sim = pose_sim
                best_pose = pose

        similarity = float(max(0.0, min(1.0, best_sim)))
        matched_pose = (
            best_pose if similarity >= self.similarity_threshold else None
        )
        return PoseResult(
            pose_id=matched_pose,
            similarity=similarity,
            hand_detected=True,
            landmarks=landmarks,
        )

    def close(self) -> None:
        """Release MediaPipe Hands resources."""
        if self._hands is not None:
            try:
                self._hands.close()
            finally:
                self._hands = None


class PoseHoldTracker:
    """Track continuous hand pose hold duration and confirmation (DES-004)."""

    _TIME_EPS = 1e-9

    def __init__(self, hold_seconds: float = 3.0) -> None:
        if (
            isinstance(hold_seconds, bool)
            or not isinstance(hold_seconds, (int, float))
            or not math.isfinite(hold_seconds)
            or hold_seconds <= 0.0
        ):
            raise ValueError("hold_seconds must be a finite number > 0.")

        self._hold_seconds = float(hold_seconds)
        self._current_pose: PoseId | None = None
        self._start_timestamp: float | None = None
        self._elapsed_seconds: float = 0.0
        self._confirmed_pose: PoseId | None = None
        self._last_timestamp: float | None = None

    def update(self, pose_id: PoseId | None, timestamp: float) -> HoldState:
        """Update hold state with the latest recognized pose and monotonic timestamp."""
        if (
            isinstance(timestamp, bool)
            or not isinstance(timestamp, (int, float))
            or not math.isfinite(timestamp)
        ):
            raise ValueError("timestamp must be a finite number.")

        ts = float(timestamp)
        if self._last_timestamp is not None and ts < self._last_timestamp:
            raise ValueError("timestamp must be monotonically non-decreasing.")

        self._last_timestamp = ts

        if pose_id is None:
            self._current_pose = None
            self._start_timestamp = None
            self._elapsed_seconds = 0.0
            self._confirmed_pose = None
            return self.get_state()

        if pose_id != self._current_pose:
            self._current_pose = pose_id
            self._start_timestamp = ts
            self._elapsed_seconds = 0.0
            self._confirmed_pose = None
            return self.get_state()

        assert self._start_timestamp is not None
        self._elapsed_seconds = ts - self._start_timestamp
        if self._elapsed_seconds + self._TIME_EPS >= self._hold_seconds:
            self._confirmed_pose = pose_id
        else:
            self._confirmed_pose = None
        return self.get_state()

    def reset(self) -> None:
        """Reset all tracked pose hold state to initial values."""
        self._current_pose = None
        self._start_timestamp = None
        self._elapsed_seconds = 0.0
        self._confirmed_pose = None
        self._last_timestamp = None

    def get_state(self) -> HoldState:
        """Return the current HoldState snapshot."""
        return HoldState(
            current_pose=self._current_pose,
            elapsed_seconds=self._elapsed_seconds,
            required_seconds=self._hold_seconds,
            confirmed_pose=self._confirmed_pose,
        )
