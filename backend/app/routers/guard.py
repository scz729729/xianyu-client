from __future__ import annotations

from fastapi import APIRouter, Query

from backend.app.models.schemas import ApiResponse
from backend.app.services import get_service

router = APIRouter(prefix="/api/guard", tags=["guard"])


@router.get("/status")
def guard_status(account: str = Query(default="")) -> ApiResponse:
    if not account:
        # Best-effort: use current session unb if logged in
        status = get_service().auth_status()
        if status.get("logged_in"):
            account = status.get("unb") or ""
    data = get_service().get_guard_status(account=account)
    return ApiResponse(ok=True, data=data)
