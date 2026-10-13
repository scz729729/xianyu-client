"""Map goofish-cli / app exceptions to clear JSON responses."""
from __future__ import annotations

from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from loguru import logger
from goofish_cli.core.errors import (
    AuthRequiredError,
    GoofishError,
    PartialResultError,
    RateLimitedError,
    RiskControlError,
)


def _payload(
    *,
    error: str,
    error_type: str,
    status_code: int,
    hint: str | None = None,
    retry_after: float | None = None,
    detail: Any = None,
) -> JSONResponse:
    logger.error(f"[api] {error_type} -> {status_code}: {error}")
    body: dict[str, Any] = {
        "ok": False,
        "error": error,
        "error_type": error_type,
    }
    if hint:
        body["hint"] = hint
    if retry_after is not None:
        body["retry_after"] = retry_after
    if detail is not None:
        body["detail"] = detail
    return JSONResponse(status_code=status_code, content=body)


def register_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(AuthRequiredError)
    async def _auth(request: Request, exc: AuthRequiredError) -> JSONResponse:
        return _payload(
            error=str(exc),
            error_type="AuthRequiredError",
            status_code=401,
            hint=getattr(exc, "hint", None),
        )

    @app.exception_handler(RateLimitedError)
    async def _rate(request: Request, exc: RateLimitedError) -> JSONResponse:
        return _payload(
            error=str(exc),
            error_type="RateLimitedError",
            status_code=429,
            retry_after=getattr(exc, "retry_after", None),
            hint="写操作触发本机限流，请等待后重试",
        )

    @app.exception_handler(RiskControlError)
    async def _risk(request: Request, exc: RiskControlError) -> JSONResponse:
        return _payload(
            error=str(exc),
            error_type="RiskControlError",
            status_code=403,
            hint="账号可能触发平台风控，请冷却或使用 reset-guard",
        )

    try:
        from execjs import Error as ExecJSError
    except Exception:  # noqa: BLE001
        ExecJSError = None  # type: ignore[assignment]

    if ExecJSError is not None:
        @app.exception_handler(ExecJSError)
        async def _execjs(request: Request, exc: Exception) -> JSONResponse:
            return _payload(
                error=f"签名脚本执行失败（JS 运行时异常）：{str(exc)[:300]}",
                error_type="JSRuntimeError",
                status_code=503,
                hint="内置 Node 运行时不可用，请重装应用或查看运行日志",
            )

    @app.exception_handler(PartialResultError)
    async def _partial(request: Request, exc: PartialResultError) -> JSONResponse:
        return _payload(
            error=str(exc),
            error_type="PartialResultError",
            status_code=422,
            detail={"data": exc.data, "error": exc.error},
            hint="操作未完成但有部分结果，请勿盲目重试写操作",
        )

    @app.exception_handler(GoofishError)
    async def _goofish(request: Request, exc: GoofishError) -> JSONResponse:
        logger.opt(exception=exc).warning(f"[api] GoofishError on {request.url.path}")
        return _payload(
            error=str(exc),
            error_type=type(exc).__name__,
            status_code=400,
            hint=getattr(exc, "hint", None),
        )

    @app.exception_handler(ValueError)
    async def _value(request: Request, exc: ValueError) -> JSONResponse:
        return _payload(error=str(exc), error_type="ValueError", status_code=400)

    @app.exception_handler(Exception)
    async def _any(request: Request, exc: Exception) -> JSONResponse:
        logger.opt(exception=exc).error(f"[api] unhandled on {request.method} {request.url.path}")
        return _payload(
            error=str(exc) or "internal error",
            error_type=type(exc).__name__,
            status_code=500,
        )
