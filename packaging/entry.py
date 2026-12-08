"""PyInstaller entry point for Victory Sign standalone executable."""

from __future__ import annotations

import sys

from app.web_app import run_app


def main() -> int:
    open_browser = "--no-browser" not in sys.argv[1:]
    port = 8000
    for idx, arg in enumerate(sys.argv[1:], start=1):
        if arg == "--port" and idx + 1 < len(sys.argv):
            port = int(sys.argv[idx + 1])
    return run_app(host="127.0.0.1", port=port, open_browser=open_browser)


if __name__ == "__main__":
    raise SystemExit(main())
