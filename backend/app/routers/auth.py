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
        content = (await cookie_file.read()).decode("utf-8")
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


@router.post("/login/qr")
def login_qr(body: Optional[QrLoginRequest] = None) -> ApiResponse:
    """Start async QR login; poll GET /login/qr/{task_id}."""
    timeout = (body.timeout if body else None) or 180
    with _qr_lock:
        for tid, t in _qr_tasks.items():
            if t["status"] == "pending":
                return ApiResponse(ok=True, data={"task_id": tid, **t})
        task_id = uuid.uuid4().hex[:12]
        _qr_tasks[task_id] = {"status": "pending", "stage": "准备中", "error": None,
                              "result": None, "timeout": timeout, "started_at": time.time()}

    def stage(s: str) -> None:
        _qr_tasks[task_id]["stage"] = s

    def worker() -> None:
        try:
            result = get_service().login_qr(timeout=timeout, on_stage=stage)
            _qr_tasks[task_id].update(status="success", result=result, stage="完成")
            add_log("auth.login.qr", params_summary=summarize_params({"timeout": timeout}), success=True)
        except Exception as e:  # noqa: BLE001
            logger.exception(f"[qr] task {task_id} failed")
            _qr_tasks[task_id].update(status="failed", error=str(e) or type(e).__name__)
            add_log("auth.login.qr", params_summary=summarize_params({"timeout": timeout}),
                    success=False, error=str(e))

    threading.Thread(target=worker, name=f"qr-{task_id}", daemon=True).start()
    logger.info(f"[qr] task {task_id} started timeout={timeout}")
    return ApiResponse(ok=True, data={"task_id": task_id, **_qr_tasks[task_id]})


@router.get("/login/qr/{task_id}")
def login_qr_status(task_id: str) -> ApiResponse:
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
