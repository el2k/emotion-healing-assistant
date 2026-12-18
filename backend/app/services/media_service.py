"""聊天和社区共用的媒体上传校验与写盘流程。"""
import logging
import uuid
from pathlib import Path

from fastapi import HTTPException, UploadFile

from ..config import settings

logger = logging.getLogger(__name__)

_IMAGE_HEADERS = {
    ".png": (b"\x89PNG\r\n\x1a\n",),
    ".jpg": (b"\xff\xd8\xff",),
    ".jpeg": (b"\xff\xd8\xff",),
    ".gif": (b"GIF87a", b"GIF89a"),
    ".webp": (b"RIFF",),
}
_VIDEO_EXTENSIONS = {".mp4", ".webm", ".mov"}


def save_upload(file: UploadFile, *, allow_video: bool = False) -> dict:
    extension = Path(file.filename or "").suffix.lower()
    if extension in _IMAGE_HEADERS:
        media_type, limit_mb = "image", 8
    elif allow_video and extension in _VIDEO_EXTENSIONS:
        media_type, limit_mb = "video", 50
    else:
        formats = "png/jpg/jpeg/webp/gif 图片"
        if allow_video:
            formats += "或 mp4/webm/mov 视频"
        raise HTTPException(400, f"仅支持 {formats}")

    name = f"{uuid.uuid4().hex}{extension}"
    target = Path(settings.UPLOAD_DIR) / name
    total = 0
    created = False
    saved = False
    try:
        with target.open("xb") as output:
            created = True
            while chunk := file.file.read(512 * 1024):
                if total == 0 and media_type == "image":
                    if (not chunk.startswith(_IMAGE_HEADERS[extension]) or
                            (extension == ".webp" and chunk[8:12] != b"WEBP")):
                        raise HTTPException(400, "文件内容不是有效的图片")
                total += len(chunk)
                if total > limit_mb * 1024 * 1024:
                    raise HTTPException(400, f"文件不能超过 {limit_mb}MB")
                output.write(chunk)
        if not total:
            raise HTTPException(400, "文件为空")
        saved = True
    except OSError as exc:
        logger.exception("媒体上传写盘失败")
        raise HTTPException(500, "上传失败，请重试") from exc
    finally:
        if created and not saved:
            target.unlink(missing_ok=True)
    return {"url": f"/uploads/{name}", "type": media_type}
