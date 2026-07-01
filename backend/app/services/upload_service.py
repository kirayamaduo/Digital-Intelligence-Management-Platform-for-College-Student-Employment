"""图片上传通用工具：头像 / 聊天图片。

统一校验类型与大小，落盘到 backend/app/static/{avatars,chat_uploads}/，
返回可通过 /api/static/... 公网访问的相对 URL（nginx 只代理 /api/ 前缀，
因此静态目录也挂在该前缀下，避免额外的 nginx 配置）。
"""
import os
import uuid

from fastapi import UploadFile

ALLOWED_IMAGE_TYPES = {
    "image/png": ".png",
    "image/jpeg": ".jpg",
    "image/jpg": ".jpg",
    "image/gif": ".gif",
    "image/webp": ".webp",
}

MAX_IMAGE_SIZE = 8 * 1024 * 1024  # 8MB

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


def delete_local_upload(url: str) -> None:
    """按 URL 尝试删除旧上传文件（仅限我们自己的 /api/static/{avatars,chat_uploads}/ 目录，忽略失败）。"""
    if not url or not url.startswith("/api/static/"):
        return
    rel = url[len("/api/static/"):]
    if not (rel.startswith("avatars/") or rel.startswith("chat_uploads/")):
        return
    path = os.path.normpath(os.path.join(_STATIC_ROOT, rel))
    if not path.startswith(os.path.normpath(_STATIC_ROOT) + os.sep):
        return
    try:
        if os.path.isfile(path):
            os.remove(path)
    except OSError:
        pass
