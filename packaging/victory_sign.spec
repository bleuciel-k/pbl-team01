# -*- mode: python ; coding: utf-8 -*-
"""Cross-platform PyInstaller spec for Victory Sign (macOS & Windows)."""

import sys
from pathlib import Path
from PyInstaller.utils.hooks import collect_data_files

SPEC_DIR = Path(SPECPATH).resolve()
REPO_ROOT = SPEC_DIR.parent

datas = [
    (str(REPO_ROOT / "app" / "static"), "app/static"),
    (str(REPO_ROOT / "data" / "enemy"), "data/enemy"),
    (str(REPO_ROOT / "data" / "hand_sign"), "data/hand_sign"),
    (str(REPO_ROOT / "data" / "se"), "data/se"),
    (str(REPO_ROOT / "data" / "pose_templates.json"), "data"),
]
datas += collect_data_files("mediapipe")

a = Analysis(
    [str(SPEC_DIR / "entry.py")],
    pathex=[str(REPO_ROOT)],
    binaries=[],
    datas=datas,
    hiddenimports=[
        "cv2",
        "numpy",
        "mediapipe",
        "mediapipe.python.solutions.hands",
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["PyQt5", "pytest"],
    noarchive=False,
    optimize=0,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="VictorySign",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=True,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)

if sys.platform == "darwin":
    app = BUNDLE(
        exe,
        name="VictorySign.app",
        icon=None,
        bundle_identifier="com.pblteam01.victorysign",
        info_plist={
            "CFBundleDisplayName": "Victory Sign",
            "CFBundleShortVersionString": "1.0.0",
            "NSCameraUsageDescription": "Victory Sign uses the camera to recognize hand signs during battle.",
        },
    )
