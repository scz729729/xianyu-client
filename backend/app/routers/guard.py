from __future__ import annotations

from fastapi import APIRouter, Query

from backend.app.models.schemas import ApiResponse
from backend.app.services import get_service

router = APIRouter(prefix="/api/guard", tags=["guard"])


@router.get("/status")
def guard_status(account: str = Query(default="")) -> ApiResponse:
    # account defaults to the local cookie's unb inside get_guard_status
    # (previously this did a full network auth_status: ~2s, up to 12s when the
    # session was expired because goofish then tries a Playwright refresh)
    data = get_service().get_guard_status(account=account)
    return ApiResponse(ok=True, data=data)
