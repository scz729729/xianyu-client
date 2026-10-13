"""PyInstaller onefile entry for the FastAPI sidecar.

Pass the app object directly to uvicorn.run so the frozen binary does not try
to re-import ``backend.app.main:app`` by module path (which breaks under
onefile extraction).
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

import multiprocessing

# Must run before anything else in a frozen build: multiprocessing helper
# processes (e.g. resource_tracker) re-exec sys.executable; without this they
# would boot another full server, which boots another... (fork bomb).
if __name__ == "__main__":
    multiprocessing.freeze_support()


def _prepare_env() -> None:
    if getattr(sys, "frozen", False):
        meipass = Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
        if str(meipass) not in sys.path:
            sys.path.insert(0, str(meipass))
        for candidate in (
            meipass / "ms-playwright",
            meipass / "playwright" / "driver" / "package" / ".local-browsers",
        ):
            if candidate.is_dir():
                os.environ.setdefault("PLAYWRIGHT_BROWSERS_PATH", str(candidate))
                break
    else:
        root = Path(__file__).resolve().parents[1]
        if str(root) not in sys.path:
            sys.path.insert(0, str(root))


_prepare_env()

import uvicorn

from backend.app.main import app


def _check_playwright() -> None:
    """Log a clear hint if playwright is missing (QR login will fail)."""
    try:
        import playwright  # noqa: F401
        from playwright.async_api import async_playwright  # noqa: F401
    except Exception as exc:  # noqa: BLE001
        from loguru import logger

        logger.exception(f"[xianyu-sidecar] Playwright 不可用，扫码登录将失败：{exc}")


def _port_in_use(port: int) -> bool:
    import socket

    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.3)
        return s.connect_ex(("127.0.0.1", port)) == 0


def main() -> None:
    # Single-instance guard: if a backend already owns the port, exit quietly
    # instead of starting another heavy process.
    if _port_in_use(8000):
        sys.stderr.write("[xianyu-sidecar] port 8000 already in use, exiting\n")
        sys.exit(0)
    _check_playwright()
    uvicorn.run(app, host="127.0.0.1", port=8000, reload=False, log_config=None)


if __name__ == "__main__":
    main()
