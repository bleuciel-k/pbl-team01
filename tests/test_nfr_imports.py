"""Static NFR checks for allowed libraries and Python 3.10+ compatibility (T-016)."""

from __future__ import annotations

import ast
import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
APP_DIR = REPO_ROOT / "app"

ALLOWED_TOP_LEVEL_MODULES: frozenset[str] = frozenset(
    {
        "cv2",
        "numpy",
        "PyQt5",
        "mediapipe",
        "app",
        "__future__",
    }
    | set(sys.stdlib_module_names)
)


def collect_disallowed_imports(source: str, filename: str = "<string>") -> set[str]:
    """Return top-level module names imported in source that violate NFR-002."""
    tree = ast.parse(source, filename=filename)
    disallowed: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                top_level = alias.name.split(".")[0]
                if top_level not in ALLOWED_TOP_LEVEL_MODULES:
                    disallowed.add(top_level)
        elif isinstance(node, ast.ImportFrom):
            if node.level > 0:
                continue
            if node.module:
                top_level = node.module.split(".")[0]
                if top_level not in ALLOWED_TOP_LEVEL_MODULES:
                    disallowed.add(top_level)
    return disallowed


def check_python310_ast(source: str, filename: str = "<string>") -> ast.AST:
    """Parse source using Python 3.10 grammar to verify NFR-001 syntax compatibility."""
    return ast.parse(source, filename=filename, feature_version=(3, 10))


def _iter_app_python_files() -> list[Path]:
    return sorted(APP_DIR.rglob("*.py"))


class TestNfrStaticCheckT016(unittest.TestCase):
    """T-016: Static verification of NFR-001 (Python 3.10+) and NFR-002 (allowed imports)."""

    def test_NFR_001_runtime_python_version_is_at_least_3_10(self) -> None:
        """NFR-001: Runtime Python version is 3.10+ and expected app modules exist."""
        self.assertGreaterEqual(sys.version_info[:2], (3, 10))
        app_files = {p.name for p in _iter_app_python_files()}
        for expected in (
            "__init__.py",
            "models.py",
            "hand_recognizer.py",
            "battle_engine.py",
            "web_app.py",
        ):
            self.assertIn(expected, app_files)

    def test_NFR_001_all_app_files_parse_with_python_3_10_grammar(self) -> None:
        """NFR-001: Every .py file under app/ parses with Python 3.10 grammar and compiles cleanly."""
        py_files = _iter_app_python_files()
        self.assertGreater(len(py_files), 0)
        for py_file in py_files:
            with self.subTest(file=str(py_file.relative_to(REPO_ROOT))):
                source = py_file.read_text(encoding="utf-8")
                tree = check_python310_ast(source, filename=str(py_file))
                compile(tree, str(py_file), "exec")

        with self.assertRaises(SyntaxError):
            check_python310_ast("type Point = tuple[int, int]\n", filename="py312_only.py")

    def test_NFR_002_all_app_files_import_only_allowed_libraries(self) -> None:
        """NFR-002: Every .py file under app/ imports only cv2, numpy, PyQt5, mediapipe, stdlib, or app."""
        py_files = _iter_app_python_files()
        self.assertGreater(len(py_files), 0)
        for py_file in py_files:
            with self.subTest(file=str(py_file.relative_to(REPO_ROOT))):
                source = py_file.read_text(encoding="utf-8")
                disallowed = collect_disallowed_imports(source, filename=str(py_file))
                self.assertEqual(
                    disallowed,
                    set(),
                    f"Disallowed imports in {py_file.relative_to(REPO_ROOT)}: {sorted(disallowed)}",
                )

    def test_NFR_002_detector_catches_disallowed_third_party_imports(self) -> None:
        """NFR-002: Static import checker flags forbidden packages while permitting allowed ones."""
        allowed_sample = "\n".join(
            [
                "from __future__ import annotations",
                "import json",
                "import threading",
                "from http.server import ThreadingHTTPServer",
                "from pathlib import Path",
                "import cv2",
                "import numpy as np",
                "from PyQt5.QtWidgets import QApplication",
                "import mediapipe as mp",
                "from app.models import PoseId",
                "from . import models",
            ]
        )
        self.assertEqual(collect_disallowed_imports(allowed_sample), set())

        forbidden_sample = "\n".join(
            [
                "import requests",
                "from PIL import Image",
                "import pygame",
                "from scipy import spatial",
                "import flask",
            ]
        )
        self.assertEqual(
            collect_disallowed_imports(forbidden_sample),
            {"requests", "PIL", "pygame", "scipy", "flask"},
        )


if __name__ == "__main__":
    unittest.main()
