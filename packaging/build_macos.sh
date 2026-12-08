#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
cd "${REPO_ROOT}"

PYTHON_BIN="${PYTHON_BIN:-.venv/bin/python}"
if [ ! -x "${PYTHON_BIN}" ]; then
  PYTHON_BIN="python3"
fi

"${PYTHON_BIN}" -m pip install --upgrade pyinstaller
"${PYTHON_BIN}" -m PyInstaller --clean --noconfirm packaging/victory_sign.spec

echo "Built macOS artifacts:"
ls -lh dist/VictorySign dist/VictorySign.app/Contents/MacOS/VictorySign
