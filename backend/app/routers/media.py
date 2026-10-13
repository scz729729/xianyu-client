from __future__ import annotations

import tempfile
from pathlib import Path

from fastapi import APIRouter, File, UploadFile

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
