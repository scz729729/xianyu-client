from __future__ import annotations

from fastapi import APIRouter, Query

from backend.app.db import add_log, summarize_params
from backend.app.models.schemas import ApiResponse, PublishRequest
from backend.app.services import get_service

router = APIRouter(prefix="/api/items", tags=["items"])


@router.get("")
def list_items(limit: int = Query(default=50, ge=1, le=100)) -> ApiResponse:
    try:
        data = get_service().list_items(limit=limit)
        add_log("item.list", params_summary=summarize_params({"limit": limit}), success=True)
        return ApiResponse(ok=True, data=data)
    except Exception as e:
        add_log(
            "item.list",
            params_summary=summarize_params({"limit": limit}),
            success=False,
            error=str(e),
        )
        raise


@router.get("/{item_id}")
def get_item(item_id: str) -> ApiResponse:
    data = get_service().get_item(item_id)
    return ApiResponse(ok=True, data=data)


@router.post("/publish")
def publish(body: PublishRequest) -> ApiResponse:
    params = {
        "title": body.title[:40],
        "price": body.price,
        "images_count": len(body.images),
        "delivery": body.delivery,
    }
    try:
        # Surface guard before write so clients can confirm
        guard = get_service().get_guard_status()
        if guard.get("circuit_open"):
            add_log(
                "item.publish",
                params_summary=summarize_params(params),
                success=False,
                error="circuit_open",
            )
            return ApiResponse(
                ok=False,
                error=f"风控熔断中，剩余 {guard.get('circuit_remaining_seconds')}s",
                error_type="RiskControlError",
                data={"guard": guard},
            )
        if guard.get("write_remaining", 0) <= 0:
            add_log(
                "item.publish",
                params_summary=summarize_params(params),
                success=False,
                error="rate_limited",
            )
            return ApiResponse(
                ok=False,
                error="本机写操作预算已用尽，请稍后再试",
                error_type="RateLimitedError",
                data={"guard": guard},
            )

        result = get_service().publish_item(
            title=body.title,
            desc=body.desc,
            price=body.price,
            images=body.images,
            images_json=body.images_json,
            original_price=body.original_price,
            delivery=body.delivery,
            post_price=body.post_price,
            can_self_pickup=body.can_self_pickup,
        )
        add_log("item.publish", params_summary=summarize_params(params), success=True)
        return ApiResponse(ok=True, data=result)
    except Exception as e:
        add_log(
            "item.publish",
            params_summary=summarize_params(params),
            success=False,
            error=str(e),
        )
        raise


@router.delete("/{item_id}")
def delete_item(item_id: str) -> ApiResponse:
    params = {"item_id": item_id}
    try:
        guard = get_service().get_guard_status()
        if guard.get("circuit_open"):
            return ApiResponse(
                ok=False,
                error=f"风控熔断中，剩余 {guard.get('circuit_remaining_seconds')}s",
                error_type="RiskControlError",
                data={"guard": guard},
            )
        result = get_service().delete_item(item_id)
        add_log("item.delete", params_summary=summarize_params(params), success=True)
        return ApiResponse(ok=True, data=result)
    except Exception as e:
        add_log(
            "item.delete",
            params_summary=summarize_params(params),
            success=False,
            error=str(e),
        )
        raise
