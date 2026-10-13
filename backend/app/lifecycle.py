"""Exit the sidecar when the Tauri parent dies (crash / force quit).

Tauri passes its pid in XIANYU_PARENT_PID. PyInstaller onefile adds a
bootloader process between Tauri and us, and a SIGKILL from Tauri only hits
that bootloader, so we watch the real app pid ourselves.
"""
from __future__ import annotations

import os
import threading
import time

from loguru import logger


def _alive(pid: int) -> bool:
    if os.name == "nt":
        import ctypes

        k = ctypes.windll.kernel32  # type: ignore[attr-defined]
        h = k.OpenProcess(0x1000 | 0x00100000, False, pid)  # QUERY_LIMITED_INFORMATION | SYNCHRONIZE
        if not h:
            return False
        try:
            return k.WaitForSingleObject(h, 0) == 0x102  # WAIT_TIMEOUT -> still running
        finally:
            k.CloseHandle(h)
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True


def start_parent_watchdog(interval: float = 2.0) -> None:
    raw = os.environ.get("XIANYU_PARENT_PID", "")
    if not raw.isdigit():
        return
    pid = int(raw)

    def loop() -> None:
        while True:
            time.sleep(interval)
            if not _alive(pid):
                logger.warning(f"parent app pid {pid} gone, sidecar exiting")
                os._exit(0)

    threading.Thread(target=loop, name="parent-watchdog", daemon=True).start()
    logger.info(f"parent watchdog on pid {pid}")
