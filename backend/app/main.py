"""FastAPI entrypoint for xianyu-client sidecar."""
from __future__ import annotations

import sys
from pathlib import Path

# Allow `uvicorn backend.app.main:app` from repo root
_ROOT = Path(__file__).resolve().parents[2]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from backend.app.db import ensure_data_dir, init_db
from backend.app.errors import register_exception_handlers
from backend.app.models.schemas import ApiResponse
from backend.app.routers import auth, guard, items, logs, media
from backend.app.services import get_service

app = FastAPI(
    title="Xianyu Client API",
    description="Desktop sidecar wrapping goofish-cli",
    version="0.1.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:1420",
        "http://127.0.0.1:1420",
        "tauri://localhost",
        "https://tauri.localhost",
        "http://tauri.localhost",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

register_exception_handlers(app)

app.include_router(auth.router)
app.include_router(items.router)
app.include_router(media.router)
app.include_router(guard.router)
app.include_router(logs.router)


@app.on_event("startup")
def on_startup() -> None:
    ensure_data_dir()
    init_db()
    # Probe login state early (no crash if missing)
    try:
        get_service().auth_status()
    except Exception:  # noqa: BLE001
        pass


@app.get("/api/health")
def health() -> ApiResponse:
    return ApiResponse(ok=True, data=get_service().health())


def run() -> None:
    import uvicorn

    # Pass the app object (not a module string) so PyInstaller onefile works.
    uvicorn.run(app, host="127.0.0.1", port=8000, reload=False)


if __name__ == "__main__":
    run()
