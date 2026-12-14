"""Generate data/pose_templates.json from labeled images under data/test_images/."""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
from pathlib import Path

import cv2

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from app.hand_recognizer import HandPoseClassifier  # noqa: E402
from app.models import PoseId  # noqa: E402

IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".bmp"}


def _create_dummy_templates_file(tmp_dir: Path) -> Path:
    """Create a minimal valid pose_templates.json so HandPoseClassifier can initialize."""
    dummy_vec = [1.0] + [0.0] * 62
    dummy_payload = {
        "version": "1.0",
        "similarity_threshold": 0.85,
        "top_k": 3,
        "templates": {pose.value: [dummy_vec] for pose in PoseId},
    }
    dummy_path = tmp_dir / "dummy_pose_templates.json"
    dummy_path.write_text(json.dumps(dummy_payload), encoding="utf-8")
    return dummy_path


def generate_pose_templates(
    input_dir: Path,
    output_path: Path,
    similarity_threshold: float = 0.85,
    top_k: int = 3,
    min_detection_confidence: float = 0.5,
    delete_failed: bool = False,
) -> dict[str, tuple[int, int]]:
    """Extract normalized 63-D hand landmark templates for all PoseId classes.

    Returns a mapping of pose_id -> (extracted_count, total_image_count).
    """
    templates: dict[str, list[list[float]]] = {}
    stats: dict[str, tuple[int, int]] = {}

    with tempfile.TemporaryDirectory() as tmp:
        dummy_path = _create_dummy_templates_file(Path(tmp))
        classifier = HandPoseClassifier(
            template_path=dummy_path,
            min_detection_confidence=min_detection_confidence,
        )
        try:
            for pose in PoseId:
                pose_dir = input_dir / pose.value
                if not pose_dir.is_dir():
                    raise FileNotFoundError(f"Pose directory not found: {pose_dir}")

                image_files = sorted(
                    p
                    for p in pose_dir.iterdir()
                    if p.is_file() and p.suffix.lower() in IMAGE_EXTS
                )
                vectors: list[list[float]] = []
                failed_files: list[Path] = []

                for image_path in image_files:
                    image_bgr = cv2.imread(str(image_path))
                    if image_bgr is None:
                        failed_files.append(image_path)
                        continue
                    landmarks = classifier.extract_landmarks(image_bgr)
                    if landmarks is None:
                        failed_files.append(image_path)
                        continue
                    vec = classifier.normalize_landmarks(landmarks)
                    vectors.append([float(x) for x in vec])

                if delete_failed:
                    for failed_path in failed_files:
                        failed_path.unlink(missing_ok=True)
                        print(f"[DELETED] {failed_path}")
                elif failed_files:
                    names = ", ".join(p.name for p in failed_files)
                    print(f"[SKIPPED] {pose.value}: {len(failed_files)} file(s) ({names})")

                if not vectors:
                    raise RuntimeError(
                        f"No valid hand landmarks extracted for pose '{pose.value}' in {pose_dir}"
                    )

                templates[pose.value] = vectors
                stats[pose.value] = (len(vectors), len(image_files))
                print(f"{pose.value}: {len(vectors)}/{len(image_files)} extracted")
        finally:
            classifier.close()

    payload = {
        "version": "1.0",
        "similarity_threshold": similarity_threshold,
        "top_k": top_k,
        "templates": templates,
    }
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return stats


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """Parse CLI arguments."""
    parser = argparse.ArgumentParser(
        description="Generate pose_templates.json from labeled hand pose images."
    )
    parser.add_argument(
        "--input-dir",
        type=Path,
        default=REPO_ROOT / "data" / "test_images",
        help="Root directory containing <pose_id>/ subdirectories (default: data/test_images).",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=REPO_ROOT / "data" / "pose_templates.json",
        help="Output JSON path (default: data/pose_templates.json).",
    )
    parser.add_argument(
        "--similarity-threshold",
        type=float,
        default=0.85,
        help="Cosine similarity threshold stored in output JSON (default: 0.85).",
    )
    parser.add_argument(
        "--top-k",
        type=int,
        default=3,
        help="top_k value stored in output JSON (default: 3).",
    )
    parser.add_argument(
        "--min-detection-confidence",
        type=float,
        default=0.5,
        help="MediaPipe Hands min_detection_confidence (default: 0.5).",
    )
    parser.add_argument(
        "--delete-failed",
        action="store_true",
        help="Delete images where hand detection fails instead of only skipping them.",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    """CLI entry point."""
    args = parse_args(argv)
    generate_pose_templates(
        input_dir=args.input_dir,
        output_path=args.output,
        similarity_threshold=args.similarity_threshold,
        top_k=args.top_k,
        min_detection_confidence=args.min_detection_confidence,
        delete_failed=args.delete_failed,
    )
    print(f"Saved {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
