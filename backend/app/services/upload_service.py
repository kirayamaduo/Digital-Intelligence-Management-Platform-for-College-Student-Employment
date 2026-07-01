"""图片上传通用工具：头像 / 聊天图片。

统一校验类型与大小，落盘到 backend/app/static/{avatars,chat_uploads}/，
返回可通过 /api/static/... 公网访问的相对 URL（nginx 只代理 /api/ 前缀，
因此静态目录也挂在该前缀下，避免额外的 nginx 配置）。
"""
import hashlib
import os
import uuid
from datetime import datetime, timezone

from fastapi import UploadFile
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

ALLOWED_IMAGE_TYPES = {
    "image/png": ".png",
    "image/jpeg": ".jpg",
    "image/jpg": ".jpg",
    "image/gif": ".gif",
    "image/webp": ".webp",
}

MAX_IMAGE_SIZE = 8 * 1024 * 1024  # 8MB
MAX_FILE_SIZE = 20 * 1024 * 1024  # 20MB

# 允许的文件后缀（白名单，避免可执行/脚本类文件）
ALLOWED_FILE_EXTS = {
    ".pdf", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx",
    ".txt", ".md", ".csv", ".json", ".rtf",
    ".zip", ".rar", ".7z", ".tar", ".gz",
    ".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".svg",
    ".mp3", ".wav", ".mp4", ".mov", ".webm",
}
BLOCKED_FILE_EXTS = {
    ".exe", ".bat", ".cmd", ".sh", ".com", ".msi", ".scr",
    ".js", ".jar", ".app", ".apk", ".dll", ".ps1", ".vbs",
}

_STATIC_ROOT = os.path.join(os.path.dirname(os.path.dirname(__file__)), "static")


class UploadError(ValueError):
    pass


def _ext_for(file: UploadFile) -> str:
    ct = (file.content_type or "").lower()
    if ct in ALLOWED_IMAGE_TYPES:
        return ALLOWED_IMAGE_TYPES[ct]
    # 兜底：按文件名后缀判断（部分浏览器/客户端可能不带正确 content-type）
    name = (file.filename or "").lower()
    for ext in (".png", ".jpg", ".jpeg", ".gif", ".webp"):
        if name.endswith(ext):
            return ".jpg" if ext == ".jpeg" else ext
    raise UploadError("仅支持 PNG / JPG / GIF / WEBP 格式图片")


async def save_image(file: UploadFile, subdir: str, prefix: str = "") -> str:
    """保存图片到 static/{subdir}/，返回形如 /api/static/{subdir}/xxx.ext 的 URL。"""
    raw = await file.read()
    if not raw:
        raise UploadError("文件为空")
    if len(raw) > MAX_IMAGE_SIZE:
        raise UploadError("图片过大（上限 8MB）")

    ext = _ext_for(file)
    filename = f"{prefix}{uuid.uuid4().hex}{ext}"
    target_dir = os.path.join(_STATIC_ROOT, subdir)
    os.makedirs(target_dir, exist_ok=True)
    target_path = os.path.join(target_dir, filename)
    with open(target_path, "wb") as f:
        f.write(raw)
    return f"/api/static/{subdir}/{filename}"


def _file_ext(filename: str) -> str:
    name = (filename or "").lower()
    _, ext = os.path.splitext(name)
    return ext


async def save_upload_dedup(
    db: AsyncSession,
    file: UploadFile,
    *,
    subdir: str = "chat_files",
    uploader_id: int | None = None,
) -> dict:
    """按内容 sha256 去重保存任意文件，并登记到 uploaded_files 表。

    同一份内容只在磁盘保留一份；重复上传只累加 ref_count。
    返回 {url, name, size, content_type, category, dedup}。
    """
    from ..models.models import UploadedFile

    raw = await file.read()
    if not raw:
        raise UploadError("文件为空")
    if len(raw) > MAX_FILE_SIZE:
        raise UploadError(f"文件过大（上限 {MAX_FILE_SIZE // (1024 * 1024)}MB）")

    ext = _file_ext(file.filename)
    if ext in BLOCKED_FILE_EXTS:
        raise UploadError("出于安全考虑，不支持该类型文件")
    if ext and ext not in ALLOWED_FILE_EXTS:
        raise UploadError(f"不支持的文件类型：{ext}")

    sha = hashlib.sha256(raw).hexdigest()
    category = "image" if ext in {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".svg"} else "file"
    original_name = (file.filename or f"file{ext}")[:255]

    existing = (await db.execute(
        select(UploadedFile).where(UploadedFile.sha256 == sha)
    )).scalar_one_or_none()

    if existing:
        # 命中去重：不再落盘，只累加引用计数
        existing.ref_count = (existing.ref_count or 1) + 1
        existing.last_used_at = datetime.now(timezone.utc)
        await db.commit()
        return {
            "url": existing.url, "name": original_name, "size": existing.size,
            "content_type": existing.content_type, "category": existing.category, "dedup": True,
        }

    filename = f"{sha}{ext}"
    target_dir = os.path.join(_STATIC_ROOT, subdir)
    os.makedirs(target_dir, exist_ok=True)
    target_path = os.path.join(target_dir, filename)
    if not os.path.isfile(target_path):
        with open(target_path, "wb") as f:
            f.write(raw)

    url = f"/api/static/{subdir}/{filename}"
    row = UploadedFile(
        sha256=sha, url=url, original_name=original_name,
        content_type=(file.content_type or "")[:120], size=len(raw),
        category=category, ref_count=1, uploader_id=uploader_id,
    )
    db.add(row)
    await db.commit()
    return {
        "url": url, "name": original_name, "size": len(raw),
        "content_type": file.content_type or "", "category": category, "dedup": False,
    }


def delete_local_upload(url: str) -> None:
    """按 URL 尝试删除旧上传文件（仅限我们自己的 /api/static/{avatars,chat_uploads}/ 目录，忽略失败）。"""
    if not url or not url.startswith("/api/static/"):
        return
    rel = url[len("/api/static/"):]
    if not (rel.startswith("avatars/") or rel.startswith("chat_uploads/") or rel.startswith("chat_files/")):
        return
    path = os.path.normpath(os.path.join(_STATIC_ROOT, rel))
    if not path.startswith(os.path.normpath(_STATIC_ROOT) + os.sep):
        return
    try:
        if os.path.isfile(path):
            os.remove(path)
    except OSError:
        pass
