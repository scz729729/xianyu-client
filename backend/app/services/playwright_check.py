"""Playwright / Chrome diagnostics + QR login with real error propagation."""
from __future__ import annotations

import asyncio
import os
import platform
import shutil
import stat
import sys
import time
from pathlib import Path
from typing import Any, Callable, Optional

from loguru import logger


def chrome_path() -> Optional[str]:
    system = platform.system()
    cands: list[Path] = []
    if system == "Darwin":
        cands = [
            Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"),
            Path.home() / "Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
        ]
    elif system == "Windows":
        for env in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA"):
            v = os.environ.get(env)
            if v:
                cands.append(Path(v) / "Google" / "Chrome" / "Application" / "chrome.exe")
    for c in cands:
        if c.exists():
            return str(c)
    for name in ("google-chrome", "google-chrome-stable", "chrome"):
        p = shutil.which(name)
        if p:
            return p
    return None


def _driver_dir() -> Path:
    import playwright

    return Path(playwright.__file__).resolve().parent / "driver"


def ensure_driver_executable() -> None:
    """PyInstaller datas may drop the exec bit on driver/node: restore it."""
    if os.name == "nt":
        return
    try:
        d = _driver_dir()
        node = d / "node"
        if node.exists():
            mode = node.stat().st_mode
            if not mode & stat.S_IXUSR:
                node.chmod(mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
                logger.warning(f"[pw] restored exec bit on {node}")
    except Exception:  # noqa: BLE001
        logger.exception("[pw] ensure_driver_executable failed")


def driver_info() -> dict[str, Any]:
    d = _driver_dir()
    node = d / ("node.exe" if os.name == "nt" else "node")
    cli = d / "package" / "cli.js"
    return {
        "driver_dir": str(d),
        "driver_dir_exists": d.is_dir(),
        "node": str(node),
        "node_exists": node.exists(),
        "node_executable": node.exists() and os.access(node, os.X_OK),
        "cli_js_exists": cli.exists(),
    }


_selftest_ok: dict[str, Any] | None = None


def selftest() -> dict[str, Any]:
    """Launch system Chrome via Playwright, open about:blank, close. Raises on failure.

    Cached after the first success so each QR attempt launches Chrome only once.
    """
    global _selftest_ok
    if _selftest_ok is not None:
        return _selftest_ok
    ensure_driver_executable()
    info = driver_info()
    logger.info(f"[pw-selftest] driver: {info}")
    if not info["driver_dir_exists"] or not info["node_exists"]:
        raise RuntimeError(f"Playwright driver 缺失（安装包未包含 playwright/driver）：{info}")
    if not info["node_executable"]:
        raise RuntimeError(f"Playwright driver node 无执行权限：{info['node']}")
    cp = chrome_path()
    logger.info(f"[pw-selftest] chrome: {cp}")
    if not cp:
        raise RuntimeError("未找到本机 Google Chrome，请先安装 https://www.google.com/chrome/")

    async def _run() -> None:
        from playwright.async_api import async_playwright

        logger.info("[pw-selftest] starting playwright driver")
        async with async_playwright() as pw:
            logger.info("[pw-selftest] driver started; launching chrome (channel=chrome, headless)")
            browser = await pw.chromium.launch(channel="chrome", headless=True, timeout=30000)
            try:
                logger.info(f"[pw-selftest] chrome launched version={browser.version}")
                page = await browser.new_page()
                await page.goto("about:blank")
                logger.info("[pw-selftest] about:blank ok")
            finally:
                await browser.close()
                logger.info("[pw-selftest] chrome closed")

    asyncio.run(asyncio.wait_for(_run(), timeout=60))
    _selftest_ok = {"driver": info, "chrome": cp}
    return _selftest_ok


def login_qr_detailed(timeout: int, on_stage: Callable[[str], None] | None = None) -> list[dict[str, Any]]:
    """Re-implementation of goofish_cli.core.qr_login flow that does NOT swallow errors."""
    from goofish_cli.core import qr_login as q

    def stage(s: str) -> None:
        logger.info(f"[qr] {s}")
        if on_stage:
            on_stage(s)

    async def _run() -> list[dict[str, Any]]:
        from goofish_cli.core.browser import goofish_page

        stage("启动 Chrome 窗口")
        async with goofish_page(cookies={}) as page:
            stage(f"打开登录页 {q.HOME_URL}")
            await page.goto(q.HOME_URL, wait_until="domcontentloaded")
            await page.wait_for_timeout(1500)
            stage("等待 passport iframe")
            frame = await q._find_passport_frame(page)
            if not frame:
                urls = [f.url for f in page.frames]
                raise RuntimeError(f"未找到 passport 登录 iframe（页面结构可能变了），frames={urls}")
            await frame.wait_for_selector(".qrcode-login", timeout=20000)
            stage("二维码已显示，请在弹出的 Chrome 窗口用闲鱼 App 扫码")
            deadline = time.monotonic() + timeout
            while time.monotonic() < deadline:
                cookies = await page.context.cookies()
                if q._has_all_login_cookies(cookies):
                    stage("扫码成功，已获取 Cookie")
                    return [
                        {"name": c["name"], "value": c["value"], "domain": c.get("domain", ""), "path": c.get("path", "/")}
                        for c in cookies if c.get("name") and c.get("value")
                    ]
                if page.is_closed():
                    raise RuntimeError("Chrome 窗口已被关闭")
                await asyncio.sleep(1.0)
            raise TimeoutError(f"{timeout}s 内未完成扫码确认")

    # Hard cap: page setup (~60s) + scan window. Cancelling unwinds goofish_page,
    # whose finally closes Chrome and removes the temp profile.
    return asyncio.run(asyncio.wait_for(_run(), timeout=timeout + 60))
