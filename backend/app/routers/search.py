from __future__ import annotations

import threading
import time
import uuid
from typing import Optional

from fastapi import APIRouter
from loguru import logger
from pydantic import BaseModel, Field

from backend.app.db import add_log, summarize_params
from backend.app.models.schemas import ApiResponse
from backend.app.services import get_service
from backend.app.services.browser_lock import BROWSER_LOCK
from backend.app.services import search_service as ss

router = APIRouter(prefix="/api/search", tags=["search"])

MIN_INTERVAL = 10  # seconds between searches (anti risk-control)
_tasks: dict[str, dict] = {}
_lock = threading.Lock()
_last_start = 0.0


class SearchRequest(BaseModel):
    keyword: str = Field(min_length=1, max_length=60)
    pages: int = Field(default=1, ge=1, le=ss.MAX_PAGES)
    price_min: Optional[float] = Field(default=None, ge=0)
    price_max: Optional[float] = Field(default=None, ge=0)
    exclude: list[str] = Field(default_factory=list, max_length=20)
    sort: str = Field(default="default", pattern="^(default|price_asc|price_desc)$")
    headless: bool = False


def _gc() -> None:
    now = time.time()
    for tid in list(_tasks):
        t = _tasks[tid]
        if t["status"] == "pending" and now - t["started_at"] > ss.HARD_TIMEOUT + 60:
            t.update(status="failed", error="搜索任务卡死，已放弃")
        elif t["status"] != "pending" and now - t["started_at"] > 600:
            del _tasks[tid]


@router.post("")
def start_search(body: SearchRequest) -> ApiResponse:
    global _last_start
    keyword = body.keyword.strip()
    if not keyword:
        return ApiResponse(ok=False, error="请输入关键词", error_type="ValidationError")
    guard = get_service().get_guard_status()
    if guard.get("circuit_open"):
        return ApiResponse(ok=False, error=f"风控熔断中，剩余 {guard.get('circuit_remaining_seconds')}s，请稍后再搜",
                           error_type="RiskControlError")
    with _lock:
        _gc()
        for tid, t in _tasks.items():
            if t["status"] == "pending":
                return ApiResponse(ok=False, error="已有搜索在进行中，请等待完成", error_type="Busy",
                                   data={"task_id": tid})
        wait = MIN_INTERVAL - (time.time() - _last_start)
        if wait > 0:
            return ApiResponse(ok=False, error=f"搜索太频繁，请 {int(wait) + 1}s 后再试", error_type="RateLimitedError",
                               retry_after=int(wait) + 1)
        if not BROWSER_LOCK.acquire(blocking=False):
            return ApiResponse(ok=False, error="浏览器正被扫码登录占用，请稍后", error_type="Busy")
        _last_start = time.time()
        tid = uuid.uuid4().hex[:12]
        _tasks[tid] = {"status": "pending", "stage": "准备中", "error": None, "warning": None,
                       "result": None, "started_at": time.time()}

    def stage(s: str) -> None:
        with _lock:
            _tasks[tid]["stage"] = s

    params = summarize_params({"keyword": keyword, "pages": body.pages})

    def worker() -> None:
        try:
            r = ss.run_search(keyword, body.pages, body.headless, on_stage=stage)
            raw = r["raw"]
            items = ss.normalize_items(raw.get("items") or [])
            filtered = ss.apply_filters(items, price_min=body.price_min, price_max=body.price_max,
                                        exclude=body.exclude, sort=body.sort)
            result = {"items": filtered, "total_raw": len(items), "total": len(filtered),
                      "pages_fetched": raw.get("pages_fetched"), "pages_total": raw.get("pages_total"),
                      "result_kind": raw.get("result_kind"), "keyword": keyword}
            with _lock:
                _tasks[tid].update(status="success", result=result, warning=r["partial_error"], stage="完成")
            add_log("search", params_summary=params, success=True)
        except BaseException as e:  # noqa: BLE001
            logger.exception(f"[search] task {tid} failed")
            msg = str(e) or type(e).__name__
            if "AuthRequired" in type(e).__name__ or "cookie" in msg.lower():
                msg = ss.ERROR_TEXT["authentication_required"] + f"（{msg}）"
            with _lock:
                _tasks[tid].update(status="failed", error=msg)
            try:
                add_log("search", params_summary=params, success=False, error=msg)
            except Exception:  # noqa: BLE001
                pass
        finally:
            BROWSER_LOCK.release()

    threading.Thread(target=worker, name=f"search-{tid}", daemon=True).start()
    return ApiResponse(ok=True, data={"task_id": tid, **_tasks[tid]})


@router.get("/{task_id}")
def search_status(task_id: str) -> ApiResponse:
    with _lock:
        _gc()
        t = _tasks.get(task_id)
        if not t:
            return ApiResponse(ok=False, error=f"任务不存在：{task_id}", error_type="NotFound")
        return ApiResponse(ok=True, data={"task_id": task_id, **t})
