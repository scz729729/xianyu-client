"""PyInstaller runtime hook: make bundled Playwright driver discoverable."""
from __future__ import annotations

import os
import sys
from pathlib import Path


def _setup() -> None:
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
