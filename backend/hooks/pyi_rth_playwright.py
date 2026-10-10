"""PyInstaller runtime hook: make bundled Playwright driver discoverable."""
from __future__ import annotations

import os
import sys
from pathlib import Path


def _fix_driver() -> None:
    """Restore exec bit on bundled playwright/driver/node (datas may lose it)."""
    if not getattr(sys, "frozen", False) or os.name == "nt":
        return
    meipass = Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
    node = meipass / "playwright" / "driver" / "node"
    try:
        if node.exists():
            node.chmod(0o755)
            os.environ.setdefault("PLAYWRIGHT_NODEJS_PATH", str(node))
    except OSError:
        pass


def _setup() -> None:
    _fix_driver()
    if not getattr(sys, "frozen", False):
        return
    meipass = Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
    # Prefer an explicitly shipped ms-playwright tree if present (optional).
    for candidate in (
        meipass / "ms-playwright",
        meipass / "playwright" / "driver" / "package" / ".local-browsers",
    ):
        if candidate.is_dir():
            os.environ.setdefault("PLAYWRIGHT_BROWSERS_PATH", str(candidate))
            break
    # Ensure MEIPASS is on sys.path so `import playwright` resolves to bundled datas.
    if str(meipass) not in sys.path:
        sys.path.insert(0, str(meipass))


_setup()
