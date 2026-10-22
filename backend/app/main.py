"""FastAPI entrypoint for xianyu-client sidecar."""
from __future__ import annotations

import sys
from pathlib import Path

# Allow `uvicorn backend.app.main:app` from repo root
_ROOT = Path(__file__).resolve().parents[2]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

import os
import threading
import time

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from loguru import logger

from backend.app.logging_setup import APP_VERSION, LOG_FILE, log_startup_info, setup_logging

setup_logging()
from fastapi.middleware.cors import CORSMiddleware

from backend.app.db import ensure_data_dir, init_db
from backend.app.errors import register_exception_handlers
from backend.app.models.schemas import ApiResponse
from backend.app.routers import auth, guard, items, logs, media, messages, search
from backend.app.services import get_service

app = FastAPI(
    title="Xianyu Client API",
    description="Desktop sidecar wrapping goofish-cli",
    version=APP_VERSION,
)

ALLOWED_ORIGINS = [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:1420",
        "http://127.0.0.1:1420",
        "tauri://localhost",
        "https://tauri.localhost",
        "http://tauri.localhost",
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

register_exception_handlers(app)


@app.middleware("http")
async def _origin_guard(request: Request, call_next):
    # CORS alone does not stop "simple" cross-site POSTs (multipart forms) from
    # a random web page hitting 127.0.0.1:8000. Reject foreign Origins outright.
    origin = request.headers.get("origin")
    if origin and origin not in ALLOWED_ORIGINS:
        logger.warning(f"blocked request from origin {origin}: {request.method} {request.url.path}")
        return JSONResponse(status_code=403, content={"ok": False, "error": "forbidden origin"})
    return await call_next(request)


@app.middleware("http")
async def _access_log(request: Request, call_next):
    start = time.perf_counter()
    try:
        response = await call_next(request)
    except Exception:
        logger.exception(f"{request.method} {request.url.path} crashed")
        raise
    ms = (time.perf_counter() - start) * 1000
    path = request.url.path
    if not (path.startswith("/api/logs/runtime") or path == "/api/messages/events"
            or path == "/api/messages/watch/status") or response.status_code >= 400 or ms > 3000:
        logger.info(f"{request.method} {request.url.path} -> {response.status_code} {ms:.0f}ms")
    return response

app.include_router(auth.router)
app.include_router(items.router)
app.include_router(media.router)
app.include_router(guard.router)
app.include_router(logs.router)
app.include_router(search.router)
app.include_router(messages.router)


@app.on_event("startup")
def on_startup() -> None:
    log_startup_info()
    ensure_data_dir()
    init_db()
    from backend.app.db import init_messages_table

    init_messages_table()
    _cleanup_stale_profiles()
    # Local-only login probe. A network probe here runs ON the event loop:
    # goofish's expired-session refresh then fails with "asyncio.run() cannot be
    # called from a running event loop" and blocks startup for seconds.
    logger.info(f"startup: saved session unb={get_service().local_unb() or '-'}")


def _cleanup_stale_profiles() -> None:
    """Remove Chrome temp profiles left behind by killed runs (>1h old)."""
    import shutil

    parent = Path.home() / ".goofish-cli" / "profiles"
    if not parent.is_dir():
        return
    now = time.time()
    for d in parent.glob("chrome-*"):
        try:
            if d.is_dir() and now - d.stat().st_mtime > 3600:
                shutil.rmtree(d, ignore_errors=True)
                logger.info(f"removed stale chrome profile {d}")
        except OSError:
            pass


@app.on_event("shutdown")
def on_shutdown() -> None:
    from backend.app.services.message_service import WATCHER

    WATCHER.stop(timeout=3)


@app.get("/api/health")
def health() -> ApiResponse:
    data = get_service().health()
    data.update(app="xianyu-client", version=APP_VERSION, pid=os.getpid(), log_file=str(LOG_FILE))
    return ApiResponse(ok=True, data=data)


@app.get("/api/diag/js")
def diag_js() -> ApiResponse:
    """Local-only check that the execjs signing runtime works (no network)."""
    import execjs

    from goofish_cli.core.sign import generate_device_id

    rt = execjs.get()
    dev = generate_device_id("1234567890")
    return ApiResponse(ok=True, data={"runtime": rt.name, "node": os.environ.get("XIANYU_NODE_PATH"),
                                      "device_id_len": len(dev)})


@app.post("/api/shutdown")
def shutdown(request: Request):
    host = request.client.host if request.client else ""
    if host not in ("127.0.0.1", "::1", "localhost") or request.headers.get("x-xianyu-shutdown") != "1":
        return JSONResponse(status_code=403, content={"ok": False, "error": "forbidden"})
    logger.warning(f"shutdown requested by {host}")
    try:
        from backend.app.services.message_service import WATCHER

        WATCHER.stop(timeout=2)
    except Exception:  # noqa: BLE001
        logger.exception("watcher stop on shutdown failed")
    threading.Timer(0.3, lambda: os._exit(0)).start()
    return {"ok": True, "data": {"pid": os.getpid()}}


def run() -> None:
    import uvicorn

    # Pass the app object (not a module string) so PyInstaller onefile works.
    uvicorn.run(app, host="127.0.0.1", port=8000, reload=False, workers=1)


if __name__ == "__main__":
    run()
