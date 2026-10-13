from __future__ import annotations

import threading
import time
import uuid
from typing import Optional

from loguru import logger

from fastapi import APIRouter, File, UploadFile

from backend.app.db import add_log, summarize_params
from backend.app.models.schemas import ApiResponse, LoginRequest, QrLoginRequest
from backend.app.services import get_service
from goofish_cli.core.errors import GoofishError

router = APIRouter(prefix="/api/auth", tags=["auth"])


@router.get("/status")
def auth_status() -> ApiResponse:
    data = get_service().auth_status()
    return ApiResponse(ok=True, data=data)


@router.post("/login")
def login(body: LoginRequest) -> ApiResponse:
    """Import cookie via JSON body (raw string / json text / file path / browser)."""
    svc = get_service()
    params = {
        "has_cookie": body.cookie is not None,
        "has_cookie_json": body.cookie_json is not None,
        "file_path": body.file_path,
        "from_browser": body.from_browser,
    }
    try:
        result = svc.login(
            cookie=body.cookie,
            cookie_json=body.cookie_json,
            file_path=body.file_path,
            from_browser=body.from_browser,
            browser=body.browser,
        )
        add_log("auth.login", params_summary=summarize_params(params), success=True)
        return ApiResponse(ok=True, data=result)
    except Exception as e:
        add_log(
            "auth.login",
            params_summary=summarize_params(params),
            success=False,
            error=str(e),
        )
        raise


@router.post("/login/upload")
async def login_upload(cookie_file: UploadFile = File(...)) -> ApiResponse:
    """Import cookie from an uploaded JSON file."""
    params = {"source": "upload", "filename": cookie_file.filename}
    try:
        raw = await cookie_file.read(2 * 1024 * 1024 + 1)
        if len(raw) > 2 * 1024 * 1024:
            raise GoofishError("cookies.json 过大（上限 2MB）")
        content = raw.decode("utf-8")
        result = get_service().login(cookie_json=content)
        add_log("auth.login", params_summary=summarize_params(params), success=True)
        return ApiResponse(ok=True, data=result)
    except Exception as e:
        add_log(
            "auth.login",
            params_summary=summarize_params(params),
            success=False,
            error=str(e),
        )
        raise


_qr_tasks: dict[str, dict] = {}
_qr_lock = threading.Lock()
_QR_MAX_TIMEOUT = 600
_QR_GRACE = 90  # seconds beyond timeout before a stuck worker is declared dead


def _expire_tasks() -> None:
    """Called under _qr_lock: fail stuck tasks, drop finished ones older than 10 min."""
    now = time.time()
    for tid in list(_qr_tasks):
        t = _qr_tasks[tid]
        age = now - t["started_at"]
        if t["status"] == "pending" and age > t["timeout"] + _QR_GRACE:
            t.update(status="failed", error="扫码任务超时未结束（worker 卡死），请重试", stage="超时")
            logger.error(f"[qr] task {tid} watchdog-expired after {age:.0f}s")
        elif t["status"] != "pending" and age > 600:
            del _qr_tasks[tid]


@router.post("/login/qr")
def login_qr(body: Optional[QrLoginRequest] = None) -> ApiResponse:
    """Start async QR login; poll GET /login/qr/{task_id}. Only one task at a time."""
    timeout = int((body.timeout if body else None) or 180)
    timeout = max(30, min(timeout, _QR_MAX_TIMEOUT))
    with _qr_lock:
        _expire_tasks()
        for tid, t in _qr_tasks.items():
            if t["status"] == "pending":
                logger.info(f"[qr] reuse running task {tid}")
                return ApiResponse(ok=True, data={"task_id": tid, **t})
        from backend.app.services.browser_lock import BROWSER_LOCK

        if not BROWSER_LOCK.acquire(blocking=False):
            return ApiResponse(ok=False, error="浏览器正被搜索占用，请等待搜索完成", error_type="Busy")
        task_id = uuid.uuid4().hex[:12]
        _qr_tasks[task_id] = {"status": "pending", "stage": "准备中", "error": None,
                              "result": None, "timeout": timeout, "started_at": time.time()}

    def stage(s: str) -> None:
        with _qr_lock:
            if _qr_tasks.get(task_id, {}).get("status") == "pending":
                _qr_tasks[task_id]["stage"] = s

    def worker() -> None:
        try:
            result = get_service().login_qr(timeout=timeout, on_stage=stage)
            with _qr_lock:
                _qr_tasks[task_id].update(status="success", result=result, stage="完成")
            add_log("auth.login.qr", params_summary=summarize_params({"timeout": timeout}), success=True)
        except BaseException as e:  # noqa: BLE001
            logger.exception(f"[qr] task {task_id} failed")
            with _qr_lock:
                _qr_tasks[task_id].update(status="failed", error=str(e) or type(e).__name__)
            try:
                add_log("auth.login.qr", params_summary=summarize_params({"timeout": timeout}),
                        success=False, error=str(e))
            except Exception:  # noqa: BLE001
                logger.exception("[qr] add_log failed")
        finally:
            from backend.app.services.browser_lock import BROWSER_LOCK

            BROWSER_LOCK.release()

    threading.Thread(target=worker, name=f"qr-{task_id}", daemon=True).start()
    logger.info(f"[qr] task {task_id} started timeout={timeout}")
    return ApiResponse(ok=True, data={"task_id": task_id, **_qr_tasks[task_id]})


@router.get("/login/qr/{task_id}")
def login_qr_status(task_id: str) -> ApiResponse:
    with _qr_lock:
        _expire_tasks()
        t = _qr_tasks.get(task_id)
        if not t:
            return ApiResponse(ok=False, error=f"任务不存在：{task_id}", error_type="NotFound")
        return ApiResponse(ok=True, data={"task_id": task_id, **t})


@router.post("/reset-guard")
def reset_guard() -> ApiResponse:
    try:
        result = get_service().reset_guard()
        add_log("auth.reset_guard", success=True)
        return ApiResponse(ok=True, data=result)
    except Exception as e:
        add_log("auth.reset_guard", success=False, error=str(e))
        raise
