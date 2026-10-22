"""Wrap goofish-cli with real public APIs (no invented function names)."""
from __future__ import annotations

import hashlib
import math
import os
import tempfile
import time
from pathlib import Path
from typing import Any, Optional

from goofish_cli.commands.auth import login as auth_login_mod
from goofish_cli.commands.auth import reset_guard as auth_reset_mod
from goofish_cli.commands.auth import status as auth_status_mod
from goofish_cli.commands.item import delete as item_delete_mod
from goofish_cli.commands.item import get as item_get_mod
from goofish_cli.commands.item import list as item_list_mod
from goofish_cli.commands.item import publish as item_publish_mod
from goofish_cli.commands.media import upload as media_upload_mod
from goofish_cli.core.errors import AuthRequiredError, GoofishError
from goofish_cli.core.guard import STATE_PATH as GUARD_STATE_PATH
from goofish_cli.core.guard import reset as guard_reset
from goofish_cli.core.limiter import DEFAULT_MEDIA_RPM, DEFAULT_WRITE_RPM, STATE_PATH as LIMITER_STATE_PATH
from goofish_cli.core.local_state import read_json
from goofish_cli.core.session import DEFAULT_COOKIE_PATH, Session, resolve_cookie_path


def decode_nick(value: Any) -> str:
    """Cookie nicks (tracknick/_nk_) are URL-encoded and sometimes \\uXXXX escaped."""
    import re
    from urllib.parse import unquote

    if not value:
        return ""
    text = str(value)
    try:
        text = unquote(text, errors="replace")
    except Exception:  # noqa: BLE001
        pass
    if "\\u" in text:
        text = re.sub(r"\\u([0-9a-fA-F]{4})", lambda m: chr(int(m.group(1), 16)), text)
    return text


def normalize_img_url(url: Any) -> str:
    """alicdn picUrl is often protocol-relative ('//img.alicdn.com/...') or http;
    inside Tauri that resolves to tauri://img.alicdn.com and breaks."""
    u = str(url or "").strip()
    if u.startswith("//"):
        return "https:" + u
    if u.startswith("http://"):
        return "https://" + u[len("http://"):]
    return u


def _account_key(account: str) -> str:
    return hashlib.sha256(account.encode()).hexdigest()


class XianyuService:
    """Thin facade over goofish-cli command modules."""

    def cookie_path(self) -> Path:
        return resolve_cookie_path()

    def health(self) -> dict[str, Any]:
        version = ""
        available = False
        try:
            import goofish_cli

            version = getattr(goofish_cli, "__version__", "") or ""
            available = True
        except Exception:  # noqa: BLE001
            available = False
        return {
            "status": "ok",
            "goofish_cli": available,
            "goofish_cli_version": version,
            "data_dir": str(Path.home() / ".xianyu-client"),
            "cookie_path": str(self.cookie_path()),
        }

    def local_unb(self) -> str:
        """unb from the saved cookie file; no network, no browser refresh."""
        try:
            if self.cookie_path().exists():
                return Session.load().unb or ""
        except Exception:  # noqa: BLE001
            pass
        return ""

    def auth_status(self) -> dict[str, Any]:
        path = self.cookie_path()
        if not path.exists():
            return {
                "logged_in": False,
                "unb": "",
                "tracknick": "",
                "nick": "",
                "valid": False,
                "cookie_path": str(path),
                "error": f"cookie 文件不存在：{path}",
            }
        try:
            # Prefer local cookie parse first (no network) for basic identity
            session = Session.load()
            base = {
                "logged_in": True,
                "unb": session.unb,
                "tracknick": decode_nick(session.tracknick),
                "nick": "",
                "valid": False,
                "cookie_path": str(path),
            }
            try:
                # Network validation via official status command
                result = auth_status_mod.status()
                base.update(
                    {
                        "nick": decode_nick(result.get("nick", "")),
                        "valid": bool(result.get("valid")),
                        "error": result.get("error"),
                    }
                )
            except Exception as e:  # noqa: BLE001
                base["error"] = str(e)
                base["valid"] = False
            return base
        except AuthRequiredError as e:
            return {
                "logged_in": False,
                "unb": "",
                "tracknick": "",
                "nick": "",
                "valid": False,
                "cookie_path": str(path),
                "error": str(e),
            }
        except Exception as e:  # noqa: BLE001  (GoofishError, execjs errors, ...)
            from loguru import logger

            logger.error(f"auth_status failed: {type(e).__name__}: {str(e)[:300]}")
            return {
                "logged_in": False,
                "unb": "",
                "tracknick": "",
                "nick": "",
                "valid": False,
                "cookie_path": str(path),
                "error": str(e),
            }

    def login(
        self,
        *,
        cookie: Optional[str] = None,
        cookie_json: Optional[str] = None,
        file_path: Optional[str] = None,
        from_browser: bool = False,
        browser: str = "auto",
    ) -> dict[str, Any]:
        provided = sum(
            [
                cookie is not None,
                cookie_json is not None,
                file_path is not None,
                from_browser,
            ]
        )
        if provided != 1:
            raise GoofishError(
                "请只提供一种登录方式：cookie / cookie_json / file_path / from_browser"
            )

        if cookie is not None:
            return auth_login_mod.login(cookie, raw=True)
        if cookie_json is not None:
            # Write temp file then import via file path (reuses _parse_json)
            tmp = Path(tempfile.mkstemp(suffix=".json", prefix="xianyu-cookie-")[1])
            try:
                tmp.write_text(cookie_json, encoding="utf-8")
                return auth_login_mod.login(str(tmp))
            finally:
                tmp.unlink(missing_ok=True)
        if file_path is not None:
            return auth_login_mod.login(file_path)
        # from_browser
        return auth_login_mod.login(browser=browser)

    @staticmethod
    def _chrome_available() -> bool:
        """Best-effort check for system Google Chrome (channel=chrome)."""
        import platform
        import shutil

        system = platform.system()
        if system == "Darwin":
            return (Path("/Applications/Google Chrome.app").exists()
                    or shutil.which("google-chrome") is not None)
        if system == "Windows":
            roots = [
                Path(os.environ.get("PROGRAMFILES", r"C:\Program Files")),
                Path(os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)")),
                Path(os.environ.get("LOCALAPPDATA", "")),
            ]
            for root in roots:
                if not str(root):
                    continue
                candidate = root / "Google" / "Chrome" / "Application" / "chrome.exe"
                if candidate.exists():
                    return True
            return False
        return (
            shutil.which("google-chrome") is not None
            or shutil.which("google-chrome-stable") is not None
            or shutil.which("chrome") is not None
        )

    @staticmethod
    def _format_qr_error(exc: BaseException) -> str:
        """Map Playwright / Chrome / timeout failures to readable Chinese errors."""
        msg = str(exc) or type(exc).__name__
        low = msg.lower()
        name = type(exc).__name__
        if isinstance(exc, (ImportError, ModuleNotFoundError)) or (
            "playwright" in low
            and ("no module" in low or "cannot import" in low or "not found" in low)
        ):
            return (
                "扫码登录失败：未找到 Playwright。"
                "桌面版应已内置 Playwright；若仍报错请重装本应用，"
                "或改用「粘贴 Cookie / 上传 cookies.json / 从本机浏览器导入」。"
                f" 原始错误：{msg}"
            )
        chrome_missing = (
            "executable doesn't exist" in low
            or "chromium distribution 'chrome'" in low
            or (
                "chrome" in low
                and (
                    "not found" in low
                    or "doesn't exist" in low
                    or "no such file" in low
                    or "distribution" in low
                )
            )
        )
        if chrome_missing:
            return (
                "扫码登录失败：未找到本机 Google Chrome。"
                "请先安装 Google Chrome（https://www.google.com/chrome/），"
                "安装后重试扫码。原始错误：" + msg
            )
        if "timeout" in low or "超时" in msg or name in {"TimeoutError", "asyncio.TimeoutError"}:
            return (
                "扫码登录超时：未在限定时间内完成扫码确认。"
                "请用闲鱼 App 扫描 Chrome 窗口中的二维码并在手机上确认，然后重试。"
                f" 原始错误：{msg}"
            )
        return f"扫码登录失败：{msg}"

    def login_qr(self, timeout: Optional[int] = None, on_stage=None) -> dict[str, Any]:
        """Blocking QR login. Runs Playwright self-test first; real errors propagate."""
        from loguru import logger

        from goofish_cli.core.session import _records_to_flat, write_cookies_json

        from backend.app.services import playwright_check as pwc

        timeout = timeout or 180
        logger.info(f"[qr] login_qr start timeout={timeout}")
        if on_stage:
            on_stage("Playwright / Chrome 自检中")
        try:
            pwc.selftest()
        except Exception as e:  # noqa: BLE001
            logger.exception("[qr] Playwright 自检失败")
            raise GoofishError(f"扫码登录失败（Playwright 自检未通过）：{type(e).__name__}: {e}") from e
        try:
            records = pwc.login_qr_detailed(timeout, on_stage=on_stage)
        except Exception as e:  # noqa: BLE001
            logger.exception("[qr] 扫码流程失败")
            raise GoofishError(self._format_qr_error(e) + f" [{type(e).__name__}]") from e
        flat = _records_to_flat(records)
        if "unb" not in flat or "_m_h5_tk" not in flat:
            raise GoofishError(f"扫码后 Cookie 缺少 unb / _m_h5_tk，拿到的字段：{sorted(flat)}")
        target = DEFAULT_COOKIE_PATH
        write_cookies_json(target, records)
        logger.info(f"[qr] cookie written to {target} unb={flat.get('unb')}")
        return {
            "source": "qr",
            "path": str(target),
            "unb": flat.get("unb", ""),
            "tracknick": decode_nick(flat.get("tracknick", "")),
            "cookies_count": len(flat),
        }

    def reset_guard(self) -> dict[str, bool]:
        return auth_reset_mod.reset_guard()

    def list_items(self, limit: int = 50) -> dict[str, Any]:
        data = item_list_mod.list_items(limit=limit)
        for it in (data or {}).get("items", []) if isinstance(data, dict) else []:
            it["image_url"] = normalize_img_url(it.get("image_url", ""))
            it["on_sale"] = it.get("status") == "在售"
        return data

    def get_item(self, item_id: str) -> dict[str, Any]:
        return item_get_mod.get(item_id)

    def publish_item(
        self,
        *,
        title: str,
        desc: str,
        price: float,
        images: Optional[list[str]] = None,
        images_json: Optional[str] = None,
        original_price: Optional[float] = None,
        delivery: str = "无需邮寄",
        post_price: float = 0,
        can_self_pickup: bool = True,
    ) -> dict[str, Any]:
        kwargs: dict[str, Any] = {
            "title": title,
            "desc": desc,
            "price": price,
            "images": images or [],
            "delivery": delivery,
            "post_price": post_price,
            "can_self_pickup": can_self_pickup,
        }
        if images_json:
            kwargs["images_json"] = images_json
        if original_price is not None:
            kwargs["original_price"] = original_price
        return item_publish_mod.publish(**kwargs)

    def delete_item(self, item_id: str) -> dict[str, Any]:
        return item_delete_mod.delete(item_id)

    def upload_media(self, path: str) -> dict[str, Any]:
        return media_upload_mod.upload(path)

    def get_guard_status(self, account: str = "") -> dict[str, Any]:
        """Read circuit + limiter state from ~/.goofish-cli/ (no invented get_guard_status).

        goofish trips the circuit per account (write_operation uses account=unb),
        so without an account a tripped circuit is invisible. Default to the
        local cookie's unb (file read only, no network)."""
        if not account:
            account = self.local_unb()
        now = time.time()
        circuit_open = False
        remaining = 0
        try:
            guard_path = Path(
                os.environ.get("GOOFISH_GUARD_PATH", str(GUARD_STATE_PATH))
            ).expanduser()
            state = read_json(guard_path) if guard_path.exists() else {}
            until = float(state.get("until", 0) or 0)
            if account:
                accounts = state.get("accounts", {}) or {}
                until = max(until, float(accounts.get(_account_key(account), 0) or 0))
            if until and now < until:
                circuit_open = True
                remaining = max(1, int(until - now))
        except GoofishError:
            pass

        write_rpm = DEFAULT_WRITE_RPM
        media_rpm = DEFAULT_MEDIA_RPM
        try:
            write_rpm = max(1, int(os.environ.get("GOOFISH_WRITE_RPM", DEFAULT_WRITE_RPM)))
        except ValueError:
            pass
        try:
            media_rpm = max(
                1, int(os.environ.get("GOOFISH_MEDIA_WRITE_RPM", DEFAULT_MEDIA_RPM))
            )
        except ValueError:
            pass

        write_used = 0
        media_used = 0
        window = 60.0
        try:
            limiter_path = Path(
                os.environ.get("GOOFISH_LIMITER_PATH", str(LIMITER_STATE_PATH))
            ).expanduser()
            lim = read_json(limiter_path) if limiter_path.exists() else {}
            for bucket, used_out in (("item.write", "write"), ("media.write", "media")):
                keys = [bucket]
                if account:
                    keys.append(f"account/{_account_key(account)}/{bucket}")
                hits: list[float] = []
                for key in keys:
                    for t in lim.get(key, []) or []:
                        if isinstance(t, (int, float)) and not isinstance(t, bool) and math.isfinite(t):
                            if now - float(t) < window:
                                hits.append(float(t))
                if used_out == "write":
                    write_used = len(hits)
                else:
                    media_used = len(hits)
        except GoofishError:
            pass

        return {
            "circuit_open": circuit_open,
            "circuit_remaining_seconds": remaining,
            "write_rpm": write_rpm,
            "media_rpm": media_rpm,
            "write_used_in_window": write_used,
            "media_used_in_window": media_used,
            "write_remaining": max(0, write_rpm - write_used),
            "media_remaining": max(0, media_rpm - media_used),
            "account": account,
            "cookie_path": str(DEFAULT_COOKIE_PATH),
            "guard_path": str(
                Path(os.environ.get("GOOFISH_GUARD_PATH", str(GUARD_STATE_PATH))).expanduser()
            ),
            "limiter_path": str(
                Path(os.environ.get("GOOFISH_LIMITER_PATH", str(LIMITER_STATE_PATH))).expanduser()
            ),
        }


_service: Optional[XianyuService] = None


def get_service() -> XianyuService:
    global _service
    if _service is None:
        _service = XianyuService()
    return _service
