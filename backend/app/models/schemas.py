"""Unified request/response schemas."""
from __future__ import annotations

from typing import Any, Generic, Optional, TypeVar

from pydantic import BaseModel, Field

T = TypeVar("T")


class ApiResponse(BaseModel, Generic[T]):
    ok: bool = True
    data: Optional[T] = None
    error: Optional[str] = None
    error_type: Optional[str] = None
    hint: Optional[str] = None
    retry_after: Optional[float] = None


class ErrorBody(BaseModel):
    ok: bool = False
    error: str
    error_type: str = "Error"
    hint: Optional[str] = None
    retry_after: Optional[float] = None
    detail: Optional[Any] = None


class LoginRequest(BaseModel):
    """Import login state.

    Provide exactly one of:
    - cookie: raw "k=v; k=v" string
    - cookie_json: JSON text (list of CookieRecord or flat dict)
    - file_path: path to a cookies JSON file on disk
    - from_browser: true to auto-detect from local browsers
    """

    cookie: Optional[str] = None
    cookie_json: Optional[str] = None
    file_path: Optional[str] = None
    from_browser: bool = False
    browser: str = "auto"


class QrLoginRequest(BaseModel):
    timeout: Optional[int] = Field(default=None, ge=30, le=600)


class PublishRequest(BaseModel):
    title: str
    desc: str
    price: float
    images: list[str] = Field(default_factory=list, description="Local image paths")
    images_json: Optional[str] = Field(
        default=None, description="JSON array of already-uploaded image receipts"
    )
    original_price: Optional[float] = None
    delivery: str = "无需邮寄"
    post_price: float = 0
    can_self_pickup: bool = True


class AuthStatusData(BaseModel):
    logged_in: bool
    unb: str = ""
    tracknick: str = ""
    nick: str = ""
    valid: bool = False
    cookie_path: str = ""
    error: Optional[str] = None


class GuardStatusData(BaseModel):
    circuit_open: bool = False
    circuit_remaining_seconds: int = 0
    write_rpm: int = 1
    media_rpm: int = 9
    write_used_in_window: int = 0
    media_used_in_window: int = 0
    write_remaining: int = 1
    media_remaining: int = 9
    account: str = ""


class HealthData(BaseModel):
    status: str = "ok"
    goofish_cli: bool = False
    goofish_cli_version: str = ""
    data_dir: str = ""
