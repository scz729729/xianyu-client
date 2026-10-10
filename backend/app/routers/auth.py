from __future__ import annotations

from typing import Optional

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


@router.post("/login/qr")
def login_qr(body: Optional[QrLoginRequest] = None) -> ApiResponse:
    """Trigger Playwright QR login (blocking; may take up to timeout seconds).

    Requires system Google Chrome + bundled Playwright driver.
    Holds the HTTP connection open while waiting for scan (client timeout ~120s).
    """
    timeout = body.timeout if body else None
    try:
        result = get_service().login_qr(timeout=timeout)
        add_log(
            "auth.login.qr",
            params_summary=summarize_params({"timeout": timeout}),
            success=True,
        )
        return ApiResponse(ok=True, data=result)
    except Exception as e:
        # Service already maps Playwright/Chrome/timeout into Chinese GoofishError
        # messages; re-raise so global handlers return {ok:false, error:...}.
        add_log(
            "auth.login.qr",
            params_summary=summarize_params({"timeout": timeout}),
            success=False,
            error=str(e),
        )
        raise


@router.post("/reset-guard")
def reset_guard() -> ApiResponse:
    try:
        result = get_service().reset_guard()
        add_log("auth.reset_guard", success=True)
        return ApiResponse(ok=True, data=result)
    except Exception as e:
        add_log("auth.reset_guard", success=False, error=str(e))
        raise
