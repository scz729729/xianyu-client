"""Read-only IM features: chat list, history, and ONE in-process watcher.

Nothing here sends messages. The watcher is a thread with its own asyncio loop
(no subprocess / re-exec), bounded ring buffer + bounded SQLite persistence.
"""
from __future__ import annotations

import asyncio
import collections
import json
import threading
import time
from contextlib import suppress
from typing import Any, Optional

from loguru import logger

from goofish_cli.core.errors import AuthRequiredError, GoofishError

AUTH_ERROR = "未登录或登录已失效，请先到「登录」页扫码登录"
CHATS_MIN_INTERVAL = 5.0      # seconds; served from cache inside this window
HISTORY_MIN_INTERVAL = 1.5    # seconds between history WS connections
TOKEN_REFRESH_MIN = 300.0     # never force-refresh the IM token more often
RING_CAP = 500
MAX_BACKOFF = 60.0
MAX_AUTH_FAILURES = 3

_rate_lock = threading.Lock()
_last_call: dict[str, float] = {}
_chats_cache: dict[str, Any] = {}


def _https(url: Any) -> str:
    from backend.app.services.xianyu_service import normalize_img_url

    return normalize_img_url(url or "")


def _nick(v: Any) -> str:
    from backend.app.services.xianyu_service import decode_nick

    return decode_nick(v or "")


def require_session():
    """Load the saved cookie session WITHOUT goofish's browser auto-import fallback."""
    from goofish_cli.core.session import DEFAULT_COOKIE_PATH, Session

    if not DEFAULT_COOKIE_PATH.exists():
        raise AuthRequiredError(AUTH_ERROR)
    try:
        return Session.load(DEFAULT_COOKIE_PATH)
    except TypeError:
        return Session.load()
    except AuthRequiredError as e:
        raise AuthRequiredError(f"{AUTH_ERROR}（{e}）") from e


def check_guard() -> None:
    from backend.app.services import get_service

    g = get_service().get_guard_status()
    if g.get("circuit_open"):
        raise GoofishError(f"风控熔断中，剩余 {g.get('circuit_remaining_seconds')}s，请稍后再试")


def _throttle(key: str, interval: float) -> None:
    with _rate_lock:
        now = time.monotonic()
        wait = interval - (now - _last_call.get(key, 0.0))
        if wait > 0:
            from goofish_cli.core.errors import RateLimitedError

            err = RateLimitedError(f"请求太频繁，请 {max(1, round(wait))}s 后再试")
            err.retry_after = round(wait, 1)  # type: ignore[attr-defined]
            raise err
        _last_call[key] = now


# ---------------------------------------------------------------- chat list
def _find(obj: Any, keys: tuple[str, ...], depth: int = 0) -> Any:
    if depth > 4:
        return None
    if isinstance(obj, dict):
        for k in keys:
            v = obj.get(k)
            if v not in (None, "", 0):
                return v
        for v in obj.values():
            r = _find(v, keys, depth + 1)
            if r is not None:
                return r
    elif isinstance(obj, list):
        for v in obj[:10]:
            r = _find(v, keys, depth + 1)
            if r is not None:
                return r
    return None


def _install_session_enricher() -> None:
    """list_chats drops avatar/item info; wrap its parser to keep them."""
    import goofish_cli.commands.message.list_chats as lc

    if getattr(lc._parse_session, "_xianyu_wrapped", False):
        return
    orig = lc._parse_session

    def wrapped(item: dict[str, Any], myid: str = "") -> dict[str, Any]:
        row = orig(item, myid)
        sess = item.get("session") or {}
        peer = _peer_of(sess, myid)  # userInfo is sometimes ME
        info = sess.get("itemInfo") or {}
        row["avatar"] = peer.get("logo") or ""
        row["fish_nick"] = peer.get("fishNick") or ""
        row["item_id"] = row.get("item_id") or str(info.get("itemId") or (sess.get("attributeMap") or {}).get("itemId") or "")
        row["item_title"] = ""
        row["item_image"] = info.get("mainPic") or ""
        return row

    wrapped._xianyu_wrapped = True  # type: ignore[attr-defined]
    lc._parse_session = wrapped


def _peer_of(sess: dict[str, Any], myid: str) -> dict[str, Any]:
    """session.sync puts ME in userInfo or ownerInfo (it varies per session).
    Pick the participant that is not me; system sessions only have userInfo."""
    user = sess.get("userInfo") or {}
    owner = sess.get("ownerInfo") or {}
    if sess.get("sessionType") == 1 and myid:
        others = [p for p in (user, owner) if p.get("userId") and str(p["userId"]) != str(myid)]
        if others:
            return others[0]
    return user


def _parse_sync_session(item: dict[str, Any], myid: str) -> dict[str, Any]:
    from goofish_cli.core.message_history import normalize_id, timestamp

    sess = item.get("session") or {}
    peer = _peer_of(sess, myid)
    info = sess.get("itemInfo") or {}
    attrs = sess.get("attributeMap") or {}
    summary = (item.get("message") or {}).get("summary") or {}
    return {
        "cid": normalize_id(sess.get("sessionId")),
        # nick is masked (a***b); fishNick is the real Xianyu display name
        "peer_nick": _nick(peer.get("fishNick") or peer.get("nick")),
        "peer_user_id": normalize_id(peer.get("userId")),
        "avatar": _https(peer.get("logo")),
        "item_id": str(info.get("itemId") or attrs.get("itemId") or ""),
        "item_title": "",  # not present in session.sync
        "item_image": _https(info.get("mainPic")),
        "last_msg": summary.get("summary") or "",
        "last_ts": timestamp(summary.get("ts")),
        "unread": summary.get("unread") or 0,
        "session_type": sess.get("sessionType", 0),
        "metadata_status": "http",
    }


def list_chats(limit: int = 50, deep: bool = False) -> dict[str, Any]:
    """Fast path (default): one mtop session.sync call (~1-2s).

    goofish's list_chats additionally opens an IM WebSocket and reads one page
    per session inside a fixed 30s budget; with ~20 personal chats it always
    hits that budget (request took 42s on a real account, tail sessions 'stale').
    Use deep=True only when sessions missing from the HTTP baseline matter.
    """
    session = require_session()
    now = time.monotonic()
    key = (limit, deep)
    cached = _chats_cache.get("v")
    if cached and now - _chats_cache.get("t", 0) < CHATS_MIN_INTERVAL and _chats_cache.get("key") == key:
        return {**cached, "cached": True}
    check_guard()
    _throttle("chats", CHATS_MIN_INTERVAL)
    if deep:
        result = _list_chats_deep(limit)
    else:
        from goofish_cli.core.mtop import call

        raw = call(session, api="mtop.taobao.idlemessage.pc.session.sync", data={"fetchNum": limit},
                   version="3.0", spm_cnt="a21ybx.im.0.0")
        data = raw.get("data") or {}
        chats = [_parse_sync_session(it, session.unb) for it in data.get("sessions") or []]
        chats = [c for c in chats if c["cid"]]
        chats.sort(key=lambda c: c["last_ts"] or 0, reverse=True)
        result = {"chats": chats[:limit], "has_more": bool(data.get("hasMore")), "total": len(chats),
                  "note": "仅 HTTP 会话列表（快速模式）"}
    _chats_cache.update(v=result, t=time.monotonic(), key=key)
    return result


def _list_chats_deep(limit: int) -> dict[str, Any]:
    import goofish_cli.commands.message.list_chats as lc

    _install_session_enricher()
    raw = lc.list_chats(fetch_num=limit, watch_secs=3.0, timeout=30.0)
    chats = []
    for r in raw.get("sessions") or []:
        chats.append({
            "cid": r.get("session_id", ""),
            "peer_nick": _nick(r.get("fish_nick") or r.get("peer_nick")),
            "peer_user_id": r.get("peer_user_id", ""),
            "avatar": _https(r.get("avatar")),
            "item_id": r.get("item_id", ""),
            "item_title": r.get("item_title", ""),
            "item_image": _https(r.get("item_image")),
            "last_msg": r.get("last_msg", ""),
            "last_ts": r.get("ts"),
            "unread": r.get("unread") or 0,
            "session_type": r.get("session_type", 0),
            "metadata_status": r.get("metadata_status"),
        })
    return {"chats": chats[:limit], "has_more": raw.get("has_more"), "total": len(chats),
            "note": raw.get("enumeration_note")}


# ---------------------------------------------------------------- history
def _classify(payload: Any, fallback: str = "") -> dict[str, Any]:
    """Map a decoded message payload to text/image/card/system.

    Seen on a real account: 1 text, 2 image(pics[].url), 6 textCard, 14 tip(tip.tip),
    17 transfer, 25/26 dxCard(item.main.exContent.title), 30 locationCard,
    32 dynamicOperation(changeContent = another payload). `fallback` is the
    server-side summary (content.custom.summary / extension.reminderContent).
    """
    out: dict[str, Any] = {"type": "system", "text": "", "images": []}
    if not isinstance(payload, dict):
        out["text"] = str(payload or fallback or "")
        return out
    ct = payload.get("contentType")
    text = payload.get("text")
    if ct == 32 and isinstance((payload.get("dynamicOperation") or {}).get("changeContent"), dict):
        return _classify(payload["dynamicOperation"]["changeContent"], fallback)
    if ct == 1 or (isinstance(text, dict) and text.get("text")):
        out.update(type="text", text=(text or {}).get("text", "") if isinstance(text, dict) else str(text))
    elif ct == 2 or payload.get("image"):
        pics = ((payload.get("image") or {}).get("pics")) or []
        out.update(type="image", text="[图片]", images=[_https(p.get("url")) for p in pics if isinstance(p, dict) and p.get("url")])
    elif ct == 14 or isinstance(payload.get("tip"), dict):
        out.update(type="system", text=str((payload.get("tip") or {}).get("tip") or fallback or "[提示]"))
    elif ct in (6, 7, 25, 26) or payload.get("textCard") or payload.get("dxCard") or payload.get("itemCard") or payload.get("card"):
        ex = ((((payload.get("dxCard") or {}).get("item") or {}).get("main") or {}).get("exContent") or {})
        title = ex.get("title") or (payload.get("textCard") or {}).get("title") or _find(payload, ("title", "mainTitle", "content"))
        out.update(type="card", text=str(title or fallback or "[卡片]"))
    else:
        out.update(type="system", text=str(_find(payload, ("summary", "content", "title", "reminderContent")) or fallback or "[系统消息]"))
    return out


def history(cid: str, limit: int = 30, before: Optional[str] = None) -> dict[str, Any]:
    session = require_session()
    check_guard()
    _throttle("history", HISTORY_MIN_INTERVAL)
    from goofish_cli.core.message_history import history_connection, normalize_id, parse_message, read_page

    cid = normalize_id(cid)
    if not cid or "@" in cid or len(cid) > 64:
        raise GoofishError("会话 ID 无效")
    limit = max(1, min(int(limit), 100))
    cursor: Any = int(before) if before and str(before).isdigit() else 9007199254740991

    async def _run() -> dict[str, Any]:
        async with asyncio.timeout(30), history_connection(session) as ws:
            return await read_page(ws, cid, cursor, limit)

    try:
        body = asyncio.run(_run())
    except TimeoutError as e:
        raise GoofishError("读取聊天记录超时") from e
    except (GoofishError, AuthRequiredError):
        raise
    except Exception as e:  # noqa: BLE001  websockets / OSError
        raise GoofishError(f"IM 连接失败：{type(e).__name__}") from e
    myid = session.unb
    msgs = []
    for m in body.get("userMessageModels") or []:
        try:
            p = parse_message(m, cid)
        except GoofishError:
            continue
        raw_msg = m.get("message") or {}
        fallback = (((raw_msg.get("content") or {}).get("custom") or {}).get("summary")
                    or (raw_msg.get("extension") or {}).get("reminderContent") or "")
        c = _classify(p.get("message"), str(fallback))
        msgs.append({
            "message_id": p.get("message_id"),
            "sender": "me" if p.get("send_user_id") == myid else "peer",
            "sender_id": p.get("send_user_id"),
            "sender_name": _nick(p.get("send_user_name")),
            "time": p.get("created_at"),
            **c,
        })
    msgs.sort(key=lambda x: x.get("time") or 0)
    has_more = body.get("hasMore") in (1, "1", True)
    return {"cid": cid, "messages": msgs, "has_more": has_more,
            "next_before": str(body.get("nextCursor")) if has_more and body.get("nextCursor") is not None else None}


# ---------------------------------------------------------------- watcher
class Watcher:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._thread: Optional[threading.Thread] = None
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._task: Optional[asyncio.Task] = None
        self._ring: collections.deque = collections.deque(maxlen=RING_CAP)
        self._seq = 0
        self.state = "stopped"  # stopped|connecting|connected|backoff|error
        self.error: Optional[str] = None
        self.connected_since: Optional[float] = None
        self.last_event_at: Optional[float] = None
        self.reconnects = 0
        self._last_token_refresh = 0.0

    # -- public
    def status(self) -> dict[str, Any]:
        return {"state": self.state, "running": self.running, "error": self.error, "seq": self._seq,
                "connected_since": self.connected_since, "last_event_at": self.last_event_at,
                "reconnects": self.reconnects, "buffer": len(self._ring)}

    @property
    def running(self) -> bool:
        return bool(self._thread and self._thread.is_alive())

    def start(self) -> dict[str, Any]:
        with self._lock:
            if self.running:
                return self.status()
            session = require_session()  # clean auth error before spawning anything
            check_guard()
            self.error = None
            self.reconnects = 0
            self.state = "connecting"
            self._thread = threading.Thread(target=self._thread_main, args=(session,), name="im-watcher", daemon=True)
            self._thread.start()
            return self.status()

    def stop(self, timeout: float = 5.0) -> dict[str, Any]:
        with self._lock:
            t, loop, task = self._thread, self._loop, self._task
            if loop and task and not loop.is_closed():
                with suppress(RuntimeError):
                    loop.call_soon_threadsafe(task.cancel)
            if t:
                t.join(timeout)
            if not self.running:
                self.state = "stopped" if self.state != "error" else "error"
                self._thread = None
            return self.status()

    def events(self, after: int = 0, limit: int = 200) -> dict[str, Any]:
        items = [e for e in list(self._ring) if e["seq"] > after][: max(1, min(limit, RING_CAP))]
        return {"events": items, "seq": self._seq, "status": self.status()}

    # -- internals
    def _push(self, ev: dict[str, Any]) -> None:
        self._seq += 1
        ev = {**ev, "seq": self._seq, "received_at": time.time()}
        self._ring.append(ev)
        self.last_event_at = ev["received_at"]
        if ev.get("event") == "message":
            try:
                from backend.app.db import save_message

                save_message(ev)
            except Exception:  # noqa: BLE001
                logger.exception("[im] persist failed")

    def _thread_main(self, session) -> None:
        loop = asyncio.new_event_loop()
        self._loop = loop
        try:
            self._task = loop.create_task(self._run(session))
            loop.run_until_complete(self._task)
        except asyncio.CancelledError:
            pass
        except Exception as e:  # noqa: BLE001
            logger.exception("[im] watcher crashed")
            self.state, self.error = "error", f"监听异常退出：{e}"
        finally:
            with suppress(Exception):
                loop.run_until_complete(loop.shutdown_asyncgens())
            loop.close()
            self._loop = None
            self._task = None
            self.connected_since = None
            if self.state != "error":
                self.state = "stopped"
            logger.info(f"[im] watcher stopped state={self.state}")

    async def _handle(self, msg: dict[str, Any]) -> None:
        from goofish_cli.core.ws import extract_incoming_text, extract_meta_event, extract_push_messages

        if msg.get("lwp") == "/s/para":
            return
        for decoded in extract_push_messages(msg):
            meta = extract_meta_event(decoded)
            if meta is not None:
                if meta.get("event") == "new_msg":
                    self._push({"event": "new_msg", "cid": meta.get("cid"), "msg_id": meta.get("msg_id")})
                continue
            item = extract_incoming_text(decoded)
            if item and (item.get("send_message") or item.get("content_type") == 1):
                self._push({"event": "message", "cid": item.get("cid"), "send_user_id": item.get("send_user_id"),
                            "send_user_name": _nick(item.get("send_user_name")), "text": item.get("send_message"),
                            "content_type": item.get("content_type"),
                            "is_me": str(item.get("send_user_id")) == str(session_unb(self))})

    async def _one(self, session) -> None:
        from goofish_cli.core.token import get_access_token
        from goofish_cli.core.ws import build_ack, connect, heartbeat_loop, register, wait_ready

        loop = asyncio.get_running_loop()
        token = await loop.run_in_executor(None, get_access_token, session)
        async with connect(session) as ws:
            mids = await register(ws, session, token)
            hb = asyncio.create_task(heartbeat_loop(ws))
            try:
                if not await wait_ready(ws, mids=mids, timeout=20):
                    raise GoofishError("IM 连接未就绪")
                self.state, self.connected_since, self.error = "connected", time.time(), None
                self._auth_failures = 0
                logger.info("[im] watcher connected")
                async for raw in ws:
                    try:
                        msg = json.loads(raw)
                    except (TypeError, ValueError):
                        continue
                    with suppress(Exception):
                        await ws.send(json.dumps(build_ack(msg)))
                    try:
                        await self._handle(msg)
                    except Exception:  # noqa: BLE001
                        logger.exception("[im] handler error")
            finally:
                hb.cancel()
                with suppress(asyncio.CancelledError, Exception):
                    await hb

    @staticmethod
    def _is_auth(e: BaseException) -> bool:
        if isinstance(e, AuthRequiredError):
            return True
        s = f"{type(e).__name__} {e}"
        return any(k in s for k in ("注册失败", "SESSION_EXPIRED", "TOKEN_EMPTY", "FAIL_SYS_SESSION", "401", "403", "accessToken"))

    async def _run(self, session) -> None:
        self._session_unb = session.unb
        self._auth_failures = 0
        backoff = 2.0
        while True:
            try:
                self.state = "connecting"
                await self._one(session)
                backoff = 2.0  # server closed a healthy connection
                wait = 3.0
            except asyncio.CancelledError:
                raise
            except Exception as e:  # noqa: BLE001
                wait = backoff
                backoff = min(backoff * 2, MAX_BACKOFF)
                if self._is_auth(e):
                    self._auth_failures += 1
                    logger.warning(f"[im] auth failure {self._auth_failures}/{MAX_AUTH_FAILURES}: {e}")
                    if self._auth_failures >= MAX_AUTH_FAILURES:
                        self.state, self.error = "error", f"{AUTH_ERROR}（连续 {MAX_AUTH_FAILURES} 次鉴权失败，已停止监听）"
                        return
                    if time.monotonic() - self._last_token_refresh > TOKEN_REFRESH_MIN:
                        self._last_token_refresh = time.monotonic()
                        from goofish_cli.core.token import TOKEN_CACHE

                        with suppress(OSError):
                            TOKEN_CACHE.unlink()  # next attempt fetches a fresh token (rate-limited)
                else:
                    logger.warning(f"[im] connection error: {type(e).__name__}: {e}")
                self.error = f"连接中断：{type(e).__name__}: {str(e)[:200]}"
            self.connected_since = None
            self.reconnects += 1
            self.state = "backoff"
            logger.info(f"[im] reconnect in {wait:.0f}s")
            await asyncio.sleep(wait)


def session_unb(w: "Watcher") -> str:
    return getattr(w, "_session_unb", "")


WATCHER = Watcher()
