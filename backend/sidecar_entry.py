"""PyInstaller onefile entry for the FastAPI sidecar.

Pass the app object directly to uvicorn.run so the frozen binary does not try
to re-import ``backend.app.main:app`` by module path (which breaks under
onefile extraction).
"""
from __future__ import annotations

import sys
from pathlib import Path

if getattr(sys, "frozen", False):
    meipass = Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
    if str(meipass) not in sys.path:
        sys.path.insert(0, str(meipass))
else:
    root = Path(__file__).resolve().parents[1]
    if str(root) not in sys.path:
        sys.path.insert(0, str(root))

import uvicorn

from backend.app.main import app


def main() -> None:
    uvicorn.run(app, host="127.0.0.1", port=8000, reload=False)


if __name__ == "__main__":
    main()
