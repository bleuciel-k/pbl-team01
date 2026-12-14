"""Detect hand landmarks on an image using the project's model and draw points and edges."""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

import cv2
import mediapipe as mp
import numpy as np

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from app.hand_recognizer import HandPoseClassifier  # noqa: E402
from app.models import PoseId  # noqa: E402

DEFAULT_TEMPLATE_PATH = REPO_ROOT / "data" / "pose_templates.json"
HAND_CONNECTIONS = tuple(mp.solutions.hands.HAND_CONNECTIONS)


@contextmanager
def _resolve_template_path(template_path: Path) -> Iterator[tuple[Path, bool]]:
    """Yield an existing pose_templates.json path and whether it is real (non-dummy)."""
    if template_path.is_file():
        yield template_path, True
        return

    dummy_vec = [1.0] + [0.0] * 62
    dummy_payload = {
        "version": "1.0",
        "similarity_threshold": 0.85,
        "top_k": 3,
        "templates": {pose.value: [dummy_vec] for pose in PoseId},
    }
    with tempfile.TemporaryDirectory() as tmp_dir:
        dummy_path = Path(tmp_dir) / "dummy_pose_templates.json"
        dummy_path.write_text(json.dumps(dummy_payload), encoding="utf-8")
        yield dummy_path, False


def draw_hand_landmarks_on_image(
    image_bgr: np.ndarray,
    landmarks: np.ndarray,
) -> np.ndarray:
    """Draw 21 hand landmarks (points) and HAND_CONNECTIONS (edges) on a BGR image."""
    if landmarks.shape != (21, 3):
        raise ValueError(f"Expected landmarks shape (21, 3), got {landmarks.shape}.")

    output = image_bgr.copy()
    height, width = output.shape[:2]
    points = [
        (int(round(float(x) * width)), int(round(float(y) * height)))
        for x, y, _ in landmarks
    ]

    scale = max(1, min(width, height) // 240)
    line_thickness = max(2, scale)
    point_radius = max(4, scale * 2)
    outline_thickness = max(1, scale // 2)

    for start_idx, end_idx in HAND_CONNECTIONS:
        cv2.line(
            output,
            points[start_idx],
            points[end_idx],
            color=(0, 255, 0),
            thickness=line_thickness,
            lineType=cv2.LINE_AA,
        )

    for pt in points:
        cv2.circle(
            output,
            pt,
            radius=point_radius + outline_thickness,
            color=(255, 255, 255),
            thickness=-1,
            lineType=cv2.LINE_AA,
        )
        cv2.circle(
            output,
            pt,
            radius=point_radius,
            color=(0, 0, 255),
            thickness=-1,
            lineType=cv2.LINE_AA,
        )

    return output


def default_output_path(input_path: Path) -> Path:
    """Return the default output path next to the input image."""
    return input_path.with_name(f"{input_path.stem}_landmarks{input_path.suffix}")


def process_image(
    input_path: Path,
    output_path: Path,
    template_path: Path = DEFAULT_TEMPLATE_PATH,
    min_detection_confidence: float = 0.5,
) -> bool:
    """Detect hand landmarks in input_path and save the annotated image to output_path."""
    if not input_path.is_file():
        raise FileNotFoundError(f"Input image not found: {input_path}")

    image_bgr = cv2.imread(str(input_path))
    if image_bgr is None:
        raise ValueError(f"Failed to read image file: {input_path}")

    with _resolve_template_path(template_path) as (resolved_template, has_real_templates):
        classifier = HandPoseClassifier(
            template_path=resolved_template,
            min_detection_confidence=min_detection_confidence,
        )
        try:
            result = classifier.classify_frame(image_bgr)
        finally:
            classifier.close()

    if not result.hand_detected or result.landmarks is None:
        return False

    annotated = draw_hand_landmarks_on_image(image_bgr, result.landmarks)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    if not cv2.imwrite(str(output_path), annotated):
        raise OSError(f"Failed to write output image: {output_path}")

    if has_real_templates:
        pose_label = result.pose_id.value if result.pose_id is not None else "unknown"
        print(
            f"Saved: {output_path} "
            f"(pose={pose_label}, similarity={result.similarity:.4f})"
        )
    else:
        print(f"Saved: {output_path}")
    return True


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """Parse CLI arguments."""
    parser = argparse.ArgumentParser(
        description="Detect hand landmarks on an image and draw points and edges."
    )
    parser.add_argument(
        "input_image",
        type=Path,
        help="Path to the input image file.",
    )
    parser.add_argument(
        "-o",
        "--output",
        type=Path,
        default=None,
        help="Path to the output image file (default: <input_stem>_landmarks<ext>).",
    )
    parser.add_argument(
        "--template-path",
        type=Path,
        default=DEFAULT_TEMPLATE_PATH,
        help=f"Path to pose_templates.json (default: {DEFAULT_TEMPLATE_PATH}).",
    )
    parser.add_argument(
        "--min-detection-confidence",
        type=float,
        default=0.5,
        help="MediaPipe Hands min_detection_confidence (default: 0.5).",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    """CLI entry point."""
    args = parse_args(argv)
    output_path = args.output if args.output is not None else default_output_path(args.input_image)
    detected = process_image(
        input_path=args.input_image,
        output_path=output_path,
        template_path=args.template_path,
        min_detection_confidence=args.min_detection_confidence,
    )
    if not detected:
        print(f"No hand detected in: {args.input_image}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
