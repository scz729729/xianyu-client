from __future__ import annotations

import tempfile
from pathlib import Path

from fastapi import APIRouter, File, Query, Response, UploadFile

from backend.app.db import add_log, summarize_params
from backend.app.models.schemas import ApiResponse
from backend.app.services import get_service
from goofish_cli.core.errors import GoofishError

MAX_UPLOAD = 20 * 1024 * 1024

router = APIRouter(prefix="/api/media", tags=["media"])


@router.post("/upload")
async def upload(file: UploadFile = File(...)) -> ApiResponse:
    suffix = Path(file.filename or "image.jpg").suffix or ".jpg"
    tmp = Path(tempfile.mkstemp(suffix=suffix, prefix="xianyu-upload-")[1])
    params = {"filename": file.filename}
    try:
        content = await file.read(MAX_UPLOAD + 1)
        if len(content) > MAX_UPLOAD:
            raise GoofishError(f"图片过大（上限 {MAX_UPLOAD // 1024 // 1024}MB）")
        tmp.write_bytes(content)
        result = get_service().upload_media(str(tmp))
        add_log("media.upload", params_summary=summarize_params(params), success=True)
        return ApiResponse(ok=True, data=result)
    except Exception as e:
        add_log(
            "media.upload",
            params_summary=summarize_params(params),
            success=False,
            error=str(e),
        )
        raise
    finally:
        tmp.unlink(missing_ok=True)


_PROXY_HOSTS = ("alicdn.com", "goofish.com", "xianyu.com", "taobaocdn.com", "tbcdn.cn")
_PROXY_MAX = 10 * 1024 * 1024


@router.get("/proxy")
def proxy(url: str = Query(..., max_length=2048)):
    """Fetch an item image without Referer (fallback when direct <img> fails)."""
    import urllib.request
    from urllib.parse import urlparse

    from backend.app.services.xianyu_service import normalize_img_url

    url = normalize_img_url(url)
    u = urlparse(url)
    host = (u.hostname or "").lower()
    if u.scheme != "https" or not any(host == h or host.endswith("." + h) for h in _PROXY_HOSTS):
        return Response(status_code=400, content=b"host not allowed")
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:  # noqa: S310
            fh = (urlparse(r.geturl()).hostname or "").lower()
            if not any(fh == h or fh.endswith("." + h) for h in _PROXY_HOSTS):
                return Response(status_code=400, content=b"redirect host not allowed")
            ctype = r.headers.get("Content-Type", "")
            if not ctype.startswith("image/"):
                return Response(status_code=415, content=b"not an image")
            body = r.read(_PROXY_MAX + 1)
    except Exception as e:  # noqa: BLE001
        return Response(status_code=502, content=str(e)[:200].encode())
    if len(body) > _PROXY_MAX:
        return Response(status_code=413, content=b"too large")
    return Response(content=body, media_type=ctype, headers={"Cache-Control": "max-age=86400"})
