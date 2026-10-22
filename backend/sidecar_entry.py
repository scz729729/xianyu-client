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

DEPTH_ENV = "XIANYU_SIDECAR_DEPTH"


def _err(msg: str) -> None:
    """Windowed (console=False) Windows builds have sys.stderr = None."""
    stream = sys.stderr or sys.__stderr__
    if stream is not None:
        try:
            stream.write(msg)
        except Exception:  # noqa: BLE001
            pass


def _handle_reexec() -> None:
    """Never let a re-exec of the frozen binary start a second server.

    * ``fastapi-server -c <code> args...`` (deps like goofish-cli's
      browser_cookie run ``[sys.executable, "-c", ...]``): emulate python -c
      and exit.
    * Any other launch while DEPTH_ENV is already set means we are a child of
      a running sidecar -> exit immediately.
    """
    if len(sys.argv) >= 3 and sys.argv[1] == "-c":
        code = sys.argv[2]
        sys.argv = ["-c", *sys.argv[3:]]
        os.environ[DEPTH_ENV] = str(int(os.environ.get(DEPTH_ENV, "0") or 0) + 1)
        _prepare_env()
        # windowed build: stdio is None even when the caller passed pipes
        for fd, name in ((1, "stdout"), (2, "stderr")):
            if getattr(sys, name) is None:
                try:
                    setattr(sys, name, open(fd, "w", encoding="utf-8", closefd=False))  # noqa: SIM115
                except OSError:
                    pass
        g = {"__name__": "__main__"}
        exec(compile(code, "<string>", "exec"), g)  # noqa: S102
        sys.exit(0)
    if os.environ.get(DEPTH_ENV):
        _err(f"[xianyu-sidecar] refusing to start: {DEPTH_ENV}={os.environ[DEPTH_ENV]} (child re-exec)\n")
        sys.exit(0)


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


if __name__ == "__main__":
    _handle_reexec()
    os.environ[DEPTH_ENV] = "1"  # inherited by every child process

def _setup_js_runtime() -> None:
    """PyExecJS (goofish sign/device_id) needs Node. A GUI-launched app has no
    node on PATH, so execjs falls back to macOS JavaScriptCore which cannot run
    goofish's JS (require/const). Prefer the Node binary shipped inside the
    Playwright driver; fall back to common system locations. That node is a
    plain Node.js executable, not this sidecar, so it cannot re-exec us.
    """
    exe = "node.exe" if os.name == "nt" else "node"
    dirs: list[Path] = []
    if getattr(sys, "frozen", False):
        meipass = Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
        dirs.append(meipass / "playwright" / "driver")
    else:
        try:
            import importlib.util

            spec = importlib.util.find_spec("playwright")
            if spec and spec.origin:
                dirs.append(Path(spec.origin).parent / "driver")
        except Exception:  # noqa: BLE001
            pass
    if os.name == "nt":
        dirs += [Path(os.environ.get("PROGRAMFILES", r"C:\Program Files")) / "nodejs"]
    else:
        dirs += [Path("/opt/homebrew/bin"), Path("/usr/local/bin")]
    path = os.environ.get("PATH", "")
    found = [str(d) for d in dirs if (d / exe).is_file()]
    if found:
        os.environ["PATH"] = os.pathsep.join(found + ([path] if path else []))
        os.environ["EXECJS_RUNTIME"] = "Node"
        os.environ.setdefault("XIANYU_NODE_PATH", str(Path(found[0]) / exe))


_prepare_env()
_setup_js_runtime()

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
        _err("[xianyu-sidecar] port 8000 already in use, exiting\n")
        sys.exit(0)
    _check_playwright()
    from backend.app.lifecycle import start_parent_watchdog

    start_parent_watchdog()
    uvicorn.run(app, host="127.0.0.1", port=8000, reload=False, log_config=None, access_log=False)


if __name__ == "__main__":
    main()
