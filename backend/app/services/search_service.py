"""Read-only item search via goofish-cli's browser search (no re-exec, in-thread)."""
from __future__ import annotations

import asyncio
import os
import re
import time
from typing import Any, Callable, Optional

from loguru import logger

MAX_PAGES = 3
MAX_LIMIT = 120
HARD_TIMEOUT = 150  # seconds for the whole browser run

ERROR_TEXT = {
    "authentication_required": "登录已失效或需要登录，请到「登录」页重新扫码",
    "blocked": "触发闲鱼风控/验证码，请稍后再试（建议间隔几分钟）",
    "search_response_timeout": "搜索接口响应超时，请稍后重试",
    "search_response_rejected": "闲鱼拒绝了本次搜索请求",
    "schema_changed": "搜索页结构变化，无法解析结果",
    "browser_error": "浏览器操作失败",
    "page_stale": "翻页未刷新，已返回已获取的结果",
    "timeout": f"搜索超时（>{HARD_TIMEOUT}s），已关闭浏览器",
}

_IMG_KEYS = ("picUrl", "mainPicUrl", "pic", "imageUrl", "coverUrl")
_TIME_KEYS = ("publishTime", "gmtCreate", "itemPublishTime", "createTime")


def _find_keys(obj: Any, keys: tuple[str, ...], depth: int = 0) -> Optional[Any]:
    if depth > 5:
        return None
    if isinstance(obj, dict):
        for k in keys:
            v = obj.get(k)
            if v not in (None, "", 0):
                return v
        for v in obj.values():
            r = _find_keys(v, keys, depth + 1)
            if r is not None:
                return r
    elif isinstance(obj, list):
        for v in obj[:20]:
            r = _find_keys(v, keys, depth + 1)
            if r is not None:
                return r
    return None


def _install_enricher() -> None:
    """normalize_search drops image/publish time; wrap it to keep them."""
    import goofish_cli.commands.search.search as sm

    if getattr(sm.normalize_search, "_xianyu_wrapped", False):
        return
    orig = sm.normalize_search

    def wrapped(raw: dict[str, Any]) -> dict[str, Any]:
        out = orig(raw)
        extra: dict[str, dict[str, Any]] = {}
        for row in ((raw.get("data") or {}).get("resultList") or []):
            main = ((row.get("data") or {}).get("item") or {}).get("main") or {}
            ex = main.get("exContent") or {}
            iid = str(ex.get("itemId") or "")
            if iid:
                extra[iid] = {"image_url": _find_keys(ex, _IMG_KEYS) or "",
                              "publish_time": _find_keys(main, _TIME_KEYS)}
        for lst in (out.get("items") or [], out.get("recommendations") or []):
            for it in lst:
                it.update(extra.get(str(it.get("item_id")), {}))
        return out

    wrapped._xianyu_wrapped = True  # type: ignore[attr-defined]
    sm.normalize_search = wrapped


def _price_num(p: Any) -> Optional[float]:
    m = re.search(r"\d+(?:\.\d+)?", str(p or ""))
    return float(m.group()) if m else None


def _fmt_time(v: Any) -> Optional[str]:
    if v is None:
        return None
    try:
        n = float(v)
        if n > 1e12:
            n /= 1000
        return time.strftime("%Y-%m-%d %H:%M", time.localtime(n))
    except (TypeError, ValueError):
        return str(v)


def normalize_items(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    from backend.app.services.xianyu_service import decode_nick, normalize_img_url

    out = []
    for it in items:
        iid = str(it.get("item_id") or "")
        if not iid:
            continue
        out.append({
            "item_id": iid,
            "title": it.get("title") or "",
            "price": it.get("price") or "",
            "price_value": _price_num(it.get("price")),
            "original_price": it.get("original_price"),
            "image_url": normalize_img_url(it.get("image_url") or ""),
            "seller_nick": decode_nick(it.get("seller_nick") or ""),
            "location": it.get("location") or it.get("seller_text") or "",
            "condition": it.get("condition"),
            "badge": it.get("badge"),
            "publish_time": _fmt_time(it.get("publish_time")),
            "url": f"https://www.goofish.com/item?id={iid}",
        })
    return out


def apply_filters(items: list[dict[str, Any]], *, price_min=None, price_max=None,
                  exclude: Optional[list[str]] = None, sort: str = "default") -> list[dict[str, Any]]:
    ex = [w.strip().lower() for w in (exclude or []) if w and w.strip()]
    res = []
    for it in items:
        pv = it.get("price_value")
        if price_min is not None and (pv is None or pv < price_min):
            continue
        if price_max is not None and (pv is None or pv > price_max):
            continue
        if ex and any(w in (it.get("title") or "").lower() for w in ex):
            continue
        res.append(it)
    if sort in ("price_asc", "price_desc"):
        sign = 1 if sort == "price_asc" else -1
        res.sort(key=lambda i: (i["price_value"] is None, sign * (i["price_value"] or 0)))
    return res


def run_search(keyword: str, pages: int, headless: bool,
               on_stage: Callable[[str], None] | None = None) -> dict[str, Any]:
    """Blocking. Caller must hold BROWSER_LOCK."""
    from goofish_cli.core.errors import PartialResultError

    import goofish_cli.commands.search.search as sm

    _install_enricher()
    pages = max(1, min(int(pages), MAX_PAGES))
    if on_stage:
        on_stage("启动 Chrome 搜索")
    prev = os.environ.get("GOOFISH_HEADLESS")
    os.environ["GOOFISH_HEADLESS"] = "1" if headless else "0"
    partial_error = None
    try:
        # goofish_page's finally closes Chrome + removes the temp profile on cancel too
        raw = asyncio.run(asyncio.wait_for(sm._run(keyword, MAX_LIMIT, pages), timeout=HARD_TIMEOUT))
    except asyncio.TimeoutError as e:
        raise RuntimeError(ERROR_TEXT["timeout"]) from e
    except PartialResultError as e:
        raw = e.data if isinstance(getattr(e, "data", None), dict) else {"items": []}
        err = getattr(e, "error", None) or {}
        et = err.get("error_type", "") if isinstance(err, dict) else ""
        partial_error = ERROR_TEXT.get(et, f"搜索未完成：{et or e}")
        if not raw.get("items"):
            raise RuntimeError(partial_error) from e
    finally:
        if prev is None:
            os.environ.pop("GOOFISH_HEADLESS", None)
        else:
            os.environ["GOOFISH_HEADLESS"] = prev
    logger.info(f"[search] '{keyword}' got {len(raw.get('items') or [])} items pages={raw.get('pages_fetched')}")
    return {"raw": raw, "partial_error": partial_error}
