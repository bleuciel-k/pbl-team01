"""Project 63-D hand pose template vectors into 2D using multiple dimensionality reduction methods."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
import numpy as np
import umap
from sklearn.decomposition import PCA
from sklearn.discriminant_analysis import LinearDiscriminantAnalysis
from sklearn.manifold import Isomap, MDS, TSNE

REPO_ROOT = Path(__file__).resolve().parent.parent


def load_pose_vectors(input_path: Path) -> tuple[np.ndarray, np.ndarray, list[str]]:
    """Load and L2-normalize 63-D pose vectors and integer class labels from JSON."""
    payload = json.loads(input_path.read_text(encoding="utf-8"))
    raw_templates: dict[str, list[list[float]]] = payload["templates"]

    class_names = list(raw_templates.keys())
    vectors_list: list[np.ndarray] = []
    labels_list: list[np.ndarray] = []

    for class_idx, pose_name in enumerate(class_names):
        arr = np.asarray(raw_templates[pose_name], dtype=np.float64)
        if arr.ndim != 2 or arr.shape[1] != 63:
            raise ValueError(
                f"Expected shape (N, 63) for pose '{pose_name}', got {arr.shape}."
            )
        norms = np.linalg.norm(arr, axis=1, keepdims=True)
        arr = np.where(norms > 1e-12, arr / np.maximum(norms, 1e-12), arr)
        vectors_list.append(arr)
        labels_list.append(np.full(arr.shape[0], class_idx, dtype=np.int64))

    X = np.vstack(vectors_list)
    y = np.concatenate(labels_list)
    return X, y, class_names


def flip_x_vectors(X: np.ndarray) -> np.ndarray:
    """Return a copy of 63-D landmark vectors with all x-coordinates negated."""
    flipped = X.copy()
    flipped[:, 0::3] = -flipped[:, 0::3]
    return flipped


def canonicalize_flip_x(X: np.ndarray) -> np.ndarray:
    """Normalize left/right hand orientation in 63-D vectors without using labels."""
    x_sums = np.sum(X[:, 0::3], axis=1)
    needs_flip = x_sums < 0.0
    canonical = X.copy()
    canonical[needs_flip, 0::3] = -canonical[needs_flip, 0::3]
    return canonical


def compute_cosine_distance_matrix(X: np.ndarray) -> np.ndarray:
    """Compute a symmetric mirror-invariant pairwise cosine distance matrix in [0, 2]."""
    sim = np.maximum(X @ X.T, X @ flip_x_vectors(X).T)
    dist = np.clip(1.0 - sim, 0.0, 2.0)
    dist = 0.5 * (dist + dist.T)
    np.fill_diagonal(dist, 0.0)
    return dist


def run_projections(
    X: np.ndarray,
    y: np.ndarray,
    random_state: int,
) -> dict[str, tuple[np.ndarray, str, str]]:
    """Run 6 dimensionality reduction methods and return (2D coords, title, axis prefix)."""
    vec_input = canonicalize_flip_x(X)
    dist_matrix = compute_cosine_distance_matrix(X)

    # Coordinate-based linear projections use x-canonicalized vectors;
    # manifold/distance methods use exact mirror-invariant cosine distances.
    methods: list[tuple[str, str, str, np.ndarray]] = [
        (
            "pca",
            "PCA (Mirror-Invariant)",
            "PC",
            PCA(n_components=2, random_state=random_state).fit_transform(vec_input),
        ),
        (
            "tsne",
            "t-SNE (Mirror-Invariant, Cosine)",
            "t-SNE",
            TSNE(
                n_components=2,
                metric="precomputed",
                init="random",
                perplexity=30.0,
                random_state=random_state,
            ).fit_transform(dist_matrix),
        ),
        (
            "umap",
            "UMAP (Mirror-Invariant, Cosine)",
            "UMAP",
            umap.UMAP(
                n_components=2,
                metric="precomputed",
                n_neighbors=15,
                min_dist=0.1,
                n_jobs=1,
                random_state=random_state,
            ).fit_transform(dist_matrix),
        ),
        (
            "isomap",
            "Isomap (Mirror-Invariant, Cosine)",
            "Isomap",
            Isomap(
                n_components=2,
                n_neighbors=15,
                metric="precomputed",
            ).fit_transform(dist_matrix),
        ),
        (
            "mds",
            "MDS (Mirror-Invariant, Cosine)",
            "MDS",
            MDS(
                n_components=2,
                metric="precomputed",
                n_init=1,
                random_state=random_state,
            ).fit_transform(dist_matrix),
        ),
        (
            "lda",
            "LDA (Supervised, Mirror-Invariant)",
            "LD",
            LinearDiscriminantAnalysis(n_components=2).fit_transform(vec_input, y),
        ),
    ]

    return {key: (coords, title, axis_prefix) for key, title, axis_prefix, coords in methods}


def save_scatter_plot(
    coords_2d: np.ndarray,
    y: np.ndarray,
    class_names: list[str],
    title: str,
    axis_prefix: str,
    output_path: Path,
) -> None:
    """Save a 2D scatter plot colored by hand pose class."""
    fig, ax = plt.subplots(figsize=(8.8, 6.4), dpi=200)
    cmap = plt.get_cmap("tab10")

    for class_idx, pose_name in enumerate(class_names):
        mask = y == class_idx
        ax.scatter(
            coords_2d[mask, 0],
            coords_2d[mask, 1],
            color=cmap(class_idx % 10),
            label=pose_name,
            s=22,
            alpha=0.78,
            edgecolors="white",
            linewidths=0.35,
        )

    ax.set_title(title, fontsize=13, fontweight="bold", pad=10)
    ax.set_xlabel(f"{axis_prefix} 1", fontsize=11)
    ax.set_ylabel(f"{axis_prefix} 2", fontsize=11)
    ax.grid(True, linestyle="--", alpha=0.25)
    ax.legend(
        title="Hand Pose",
        loc="upper left",
        bbox_to_anchor=(1.02, 1.0),
        frameon=True,
        markerscale=1.4,
        fontsize=9.5,
        title_fontsize=10,
    )

    fig.tight_layout()
    output_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(output_path, bbox_inches="tight")
    plt.close(fig)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """Parse CLI arguments."""
    parser = argparse.ArgumentParser(
        description="Visualize 63-D hand pose templates in 2D with multiple methods."
    )
    parser.add_argument(
        "--input",
        type=Path,
        default=REPO_ROOT / "data" / "pose_templates.json",
        help="Path to pose_templates.json (default: data/pose_templates.json).",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=REPO_ROOT / "util" / "outputs",
        help="Output directory for PNG images (default: util/outputs).",
    )
    parser.add_argument(
        "--seed",
        type=int,
        default=42,
        help="Random seed for stochastic projection methods (default: 42).",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    """CLI entry point."""
    args = parse_args(argv)
    X, y, class_names = load_pose_vectors(args.input)
    print(f"Loaded {X.shape[0]} vectors ({X.shape[1]}-D) across {len(class_names)} poses.")

    results = run_projections(X, y, random_state=args.seed)
    for method_key, (coords_2d, title, axis_prefix) in results.items():
        out_path = args.output_dir / f"mirror_{method_key}.png"
        save_scatter_plot(
            coords_2d=coords_2d,
            y=y,
            class_names=class_names,
            title=title,
            axis_prefix=axis_prefix,
            output_path=out_path,
        )
        print(f"Saved {out_path}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
