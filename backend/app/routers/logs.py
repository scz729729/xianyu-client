from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Query

from backend.app.db import list_logs
from backend.app.models.schemas import ApiResponse

router = APIRouter(prefix="/api/logs", tags=["logs"])


@router.get("")
def get_logs(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=200),
    action: Optional[str] = None,
) -> ApiResponse:
    data = list_logs(page=page, page_size=page_size, action=action)
    return ApiResponse(ok=True, data=data)


@router.get("/runtime")
def runtime_log(lines: int = Query(default=500, ge=1, le=5000)) -> ApiResponse:
    from backend.app.logging_setup import LOG_DIR, LOG_FILE, tail_log

    return ApiResponse(ok=True, data={"path": str(LOG_FILE), "dir": str(LOG_DIR), "content": tail_log(lines)})
