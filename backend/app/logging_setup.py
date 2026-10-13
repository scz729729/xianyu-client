"""Runtime file logging for the sidecar (loguru, rotating)."""
from __future__ import annotations

import logging
import os
import platform
import sys
from pathlib import Path

from loguru import logger

APP_VERSION = "0.2.1"
LOG_DIR = Path.home() / ".xianyu-client" / "logs"  # Windows: %USERPROFILE%\.xianyu-client\logs
LOG_FILE = LOG_DIR / "app.log"

_configured = False


class _InterceptHandler(logging.Handler):
    def emit(self, record: logging.LogRecord) -> None:
        try:
            level = logger.level(record.levelname).name
        except ValueError:
            level = record.levelno
        logger.opt(depth=6, exception=record.exc_info).log(level, record.getMessage())


class _StreamToLogger:
    def __init__(self, level: str, orig) -> None:
        self.level = level
        self.orig = orig
        self._buf = ""

    def write(self, msg: str) -> int:
        if self.orig is not None:
            try:
                self.orig.write(msg)
            except Exception:  # noqa: BLE001
                pass
        self._buf += msg
        while "\n" in self._buf:
            line, self._buf = self._buf.split("\n", 1)
            if line.strip():
                logger.opt(depth=1).log(self.level, "[{}] {}", "stdout" if self.level == "INFO" else "stderr", line)
        return len(msg)

    def flush(self) -> None:
        if self.orig is not None:
            try:
                self.orig.flush()
            except Exception:  # noqa: BLE001
                pass

    def isatty(self) -> bool:
        return False


def setup_logging() -> None:
    global _configured
    if _configured:
        return
    _configured = True
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    orig_err = sys.__stderr__
    logger.remove()
    if orig_err is not None:
        logger.add(orig_err, level="INFO")
    logger.add(
        str(LOG_FILE),
        level="DEBUG",
        rotation="10 MB",
        retention=7,
        encoding="utf-8",
        enqueue=False,  # True uses multiprocessing -> re-exec loop in frozen app
        backtrace=True,
        diagnose=False,
    )
    logging.basicConfig(handlers=[_InterceptHandler()], level=logging.INFO, force=True)
    for name in ("uvicorn", "uvicorn.error", "uvicorn.access", "fastapi"):
        lg = logging.getLogger(name)
        lg.handlers = [_InterceptHandler()]
        lg.propagate = False
    sys.stdout = _StreamToLogger("INFO", sys.__stdout__)  # type: ignore[assignment]
    sys.stderr = _StreamToLogger("ERROR", None)  # type: ignore[assignment]


def log_startup_info() -> None:
    from backend.app.services.playwright_check import chrome_path, driver_info

    logger.info("=" * 60)
    logger.info(f"xianyu-client sidecar v{APP_VERSION} starting, pid={os.getpid()}")
    logger.info(f"platform={platform.platform()} python={sys.version.split()[0]}")
    logger.info(f"frozen={getattr(sys, 'frozen', False)} executable={sys.executable} meipass={getattr(sys, '_MEIPASS', None)}")
    for k in ("EXECJS_RUNTIME", "XIANYU_NODE_PATH", "PLAYWRIGHT_BROWSERS_PATH", "PLAYWRIGHT_DRIVER_PATH", "PLAYWRIGHT_NODEJS_PATH", "GOOFISH_HEADLESS"):
        logger.info(f"env {k}={os.environ.get(k)}")
    try:
        logger.info(f"playwright driver: {driver_info()}")
    except Exception:  # noqa: BLE001
        logger.exception("playwright driver probe failed")
    logger.info(f"chrome detected: {chrome_path()}")
    logger.info(f"log file: {LOG_FILE}")


def tail_log(lines: int = 500) -> str:
    if not LOG_FILE.exists():
        return ""
    with LOG_FILE.open("rb") as f:
        f.seek(0, 2)
        size = f.tell()
        block = 64 * 1024
        data = b""
        pos = size
        while pos > 0 and data.count(b"\n") <= lines:
            step = min(block, pos)
            pos -= step
            f.seek(pos)
            data = f.read(step) + data
    return "\n".join(data.decode("utf-8", "replace").splitlines()[-lines:])
