"""Read-only IM endpoints. No send endpoint on purpose."""
from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Query
from starlette.concurrency import run_in_threadpool

from backend.app.db import add_log, list_saved_messages
from backend.app.models.schemas import ApiResponse
from backend.app.services import message_service as ms

router = APIRouter(prefix="/api/messages", tags=["messages"])


@router.get("/chats")
async def chats(limit: int = Query(default=50, ge=1, le=100), deep: bool = False) -> ApiResponse:
    data = await run_in_threadpool(ms.list_chats, limit, deep)
    return ApiResponse(ok=True, data=data)


@router.get("/chats/{cid}/history")
async def chat_history(cid: str, limit: int = Query(default=30, ge=1, le=100),
                       before: Optional[str] = Query(default=None, max_length=32)) -> ApiResponse:
    data = await run_in_threadpool(ms.history, cid, limit, before)
    return ApiResponse(ok=True, data=data)


@router.post("/watch/start")
def watch_start() -> ApiResponse:
    st = ms.WATCHER.start()
    add_log("messages.watch.start", success=True)
    return ApiResponse(ok=True, data=st)


@router.post("/watch/stop")
async def watch_stop() -> ApiResponse:
    st = await run_in_threadpool(ms.WATCHER.stop)
    add_log("messages.watch.stop", success=True)
    return ApiResponse(ok=True, data=st)


@router.get("/watch/status")
def watch_status() -> ApiResponse:
    return ApiResponse(ok=True, data=ms.WATCHER.status())


@router.get("/events")
def events(after: int = Query(default=0, ge=0), limit: int = Query(default=200, ge=1, le=500)) -> ApiResponse:
    """Poll the in-memory ring buffer (cap 500) for events with seq > after."""
    return ApiResponse(ok=True, data=ms.WATCHER.events(after, limit))


@router.get("/received")
def received(limit: int = Query(default=200, ge=1, le=500), cid: Optional[str] = Query(default=None, max_length=64)) -> ApiResponse:
    """Messages received by the watcher, persisted in SQLite (bounded to 5000)."""
    return ApiResponse(ok=True, data={"messages": list_saved_messages(limit, cid)})
