"""阿里云 OSS 上传服务：按 PutObject 签名直传，返回可访问的完整链接。"""

from __future__ import annotations

import base64
import hashlib
import hmac
import logging
import mimetypes
import uuid
from collections.abc import Iterator
from datetime import datetime, timezone
from email.utils import formatdate
from pathlib import Path
from urllib.parse import quote

import httpx

from ..config import settings

logger = logging.getLogger("pms.oss")

IMAGE_CONTENT_TYPES = {
    "image/jpeg": "jpg",
    "image/png": "png",
    "image/gif": "gif",
    "image/webp": "webp",
    "image/bmp": "bmp",
}
IMAGE_EXTENSIONS = {
    ".jpg": "jpg",
    ".jpeg": "jpg",
    ".png": "png",
    ".gif": "gif",
    ".webp": "webp",
    ".bmp": "bmp",
}
EXT_CONTENT_TYPES = {ext: ct for ct, ext in IMAGE_CONTENT_TYPES.items()}
MAX_IMAGE_BYTES = 10 * 1024 * 1024

# 附件允许的扩展名（白名单）；下载时统一强制 Content-Disposition: attachment
ATTACHMENT_EXTENSIONS = {
    ".pdf",
    ".doc",
    ".docx",
    ".xls",
    ".xlsx",
    ".ppt",
    ".pptx",
    ".txt",
    ".md",
    ".csv",
    ".json",
    ".zip",
    ".rar",
    ".7z",
    ".gz",
    ".tar",
    ".png",
    ".jpg",
    ".jpeg",
    ".gif",
    ".webp",
    ".bmp",
    ".mp4",
    ".mov",
    ".mp3",
    ".wav",
}
MAX_ATTACHMENT_BYTES = 50 * 1024 * 1024


class OSSError(Exception):
    def __init__(self, message: str, status_code: int = 502):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def _endpoint_host() -> str:
    endpoint = (settings.oss_endpoint or "").strip()
    if endpoint.startswith(("http://", "https://")):
        endpoint = endpoint.split("://", 1)[1]
    return endpoint.rstrip("/")


def _bucket_url() -> str:
    bucket = settings.oss_bucket.strip()
    host = _endpoint_host()
    if not bucket or not host:
        raise OSSError("尚未配置阿里云 OSS：请设置 OSS_ACCESS_KEY_ID、OSS_ACCESS_KEY_SECRET、OSS_BUCKET 与 OSS_ENDPOINT", 503)
    if host.startswith(f"{bucket}."):
        return f"https://{host}"
    return f"https://{bucket}.{host}"


def is_configured() -> bool:
    return bool(
        settings.oss_access_key_id.strip()
        and settings.oss_access_key_secret.strip()
        and settings.oss_bucket.strip()
        and settings.oss_endpoint.strip()
    )


def resolve_image_type(filename: str | None, content_type: str | None) -> str | None:
    """返回图片扩展名（jpg/png/...），非法类型返回 None。"""
    ct = (content_type or "").split(";", 1)[0].strip().lower()
    if ct in IMAGE_CONTENT_TYPES:
        return IMAGE_CONTENT_TYPES[ct]
    # 仅允许缺失类型或通用二进制类型时回退到扩展名判断，避免 svg 等非白名单类型绕过
    if ct and ct != "application/octet-stream":
        return None
    name = (filename or "").lower()
    for ext, normalized in IMAGE_EXTENSIONS.items():
        if name.endswith(ext):
            return normalized
    return None


def _sign_request(method: str, object_key: str, content_type: str, content_md5: str, date: str) -> str:
    resource = f"/{settings.oss_bucket.strip()}/{object_key}"
    string_to_sign = f"{method}\n{content_md5}\n{content_type}\n{date}\n{resource}"
    digest = hmac.new(
        settings.oss_access_key_secret.strip().encode("utf-8"),
        string_to_sign.encode("utf-8"),
        hashlib.sha1,
    ).digest()
    signature = base64.b64encode(digest).decode("ascii")
    return f"OSS {settings.oss_access_key_id.strip()}:{signature}"


def _sign(object_key: str, content_type: str, content_md5: str, date: str) -> str:
    return _sign_request("PUT", object_key, content_type, content_md5, date)


def upload_image(data: bytes, filename: str | None, content_type: str | None) -> tuple[str, str]:
    """上传图片到 OSS，返回 (完整访问链接, object key)。"""
    if not is_configured():
        raise OSSError("尚未配置阿里云 OSS，请在 backend/.env 中设置 OSS_ACCESS_KEY_ID、OSS_ACCESS_KEY_SECRET、OSS_BUCKET、OSS_ENDPOINT", 503)
    ext = resolve_image_type(filename, content_type)
    if ext is None:
        raise OSSError("仅支持 jpg / jpeg / png / gif / webp / bmp 图片", 400)
    if not data:
        raise OSSError("图片内容为空", 400)
    if len(data) > MAX_IMAGE_BYTES:
        raise OSSError("图片超过 10MB 限制", 400)

    prefix = (settings.oss_upload_prefix or "pms/images").strip("/")
    day = datetime.now(timezone.utc).strftime("%Y%m%d")
    object_key = f"{prefix}/{day}/{uuid.uuid4().hex}.{ext}"
    mime = (content_type or "").split(";", 1)[0].strip().lower()
    if mime not in IMAGE_CONTENT_TYPES:
        mime = EXT_CONTENT_TYPES[ext]
    content_md5 = base64.b64encode(hashlib.md5(data).digest()).decode("ascii")
    date = formatdate(usegmt=True)

    url = f"{_bucket_url()}/{quote(object_key)}"
    headers = {
        "Date": date,
        "Content-Type": mime,
        "Content-MD5": content_md5,
        "Authorization": _sign(object_key, mime, content_md5, date),
    }
    try:
        resp = httpx.put(url, content=data, headers=headers, timeout=30.0)
    except httpx.HTTPError as exc:
        raise OSSError(f"连接阿里云 OSS 失败：{exc}", 502) from exc
    if resp.status_code >= 400:
        raise OSSError(f"阿里云 OSS 上传失败（{resp.status_code}）：{resp.text[:200]}", 502)

    public_base = (settings.oss_public_base_url or "").strip().rstrip("/")
    public_url = f"{public_base or _bucket_url()}/{quote(object_key)}"
    return public_url, object_key


def resolve_attachment_ext(filename: str | None) -> str | None:
    """返回附件扩展名（不含点，如 pdf / docx）；不在白名单或过长返回 None。"""
    ext = Path((filename or "").strip()).suffix.lower()
    if ext in ATTACHMENT_EXTENSIONS:
        return ext.lstrip(".")
    return None


def guess_content_type(filename: str) -> str:
    mime, _ = mimetypes.guess_type(filename or "")
    return mime or "application/octet-stream"


def upload_attachment(data: bytes, filename: str | None, content_type: str | None) -> tuple[str, str]:
    """上传附件到 OSS，返回 (完整访问链接, object key)。

    OSS 侧统一以 application/octet-stream 存储，避免文件被浏览器内联渲染；
    下载由后端代理并强制 Content-Disposition: attachment。
    """
    if not is_configured():
        raise OSSError("尚未配置阿里云 OSS，请在 backend/.env 中设置 OSS_ACCESS_KEY_ID、OSS_ACCESS_KEY_SECRET、OSS_BUCKET、OSS_ENDPOINT", 503)
    ext = resolve_attachment_ext(filename)
    if ext is None:
        allowed = " / ".join(sorted(e.lstrip(".") for e in ATTACHMENT_EXTENSIONS))
        raise OSSError(f"不支持的附件类型，仅支持：{allowed}", 400)
    if not data:
        raise OSSError("附件内容为空", 400)
    if len(data) > MAX_ATTACHMENT_BYTES:
        raise OSSError("附件超过 50MB 限制", 400)

    prefix = (settings.oss_attachment_prefix or "pms/attachments").strip("/")
    day = datetime.now(timezone.utc).strftime("%Y%m%d")
    object_key = f"{prefix}/{day}/{uuid.uuid4().hex}.{ext}"
    mime = "application/octet-stream"
    content_md5 = base64.b64encode(hashlib.md5(data).digest()).decode("ascii")
    date = formatdate(usegmt=True)

    url = f"{_bucket_url()}/{quote(object_key)}"
    headers = {
        "Date": date,
        "Content-Type": mime,
        "Content-MD5": content_md5,
        "Authorization": _sign(object_key, mime, content_md5, date),
    }
    try:
        resp = httpx.put(url, content=data, headers=headers, timeout=60.0)
    except httpx.HTTPError as exc:
        raise OSSError(f"连接阿里云 OSS 失败：{exc}", 502) from exc
    if resp.status_code >= 400:
        raise OSSError(f"阿里云 OSS 上传失败（{resp.status_code}）：{resp.text[:200]}", 502)

    public_base = (settings.oss_public_base_url or "").strip().rstrip("/")
    public_url = f"{public_base or _bucket_url()}/{quote(object_key)}"
    return public_url, object_key


def iter_download(url: str, chunk_size: int = 65536) -> Iterator[bytes]:
    """从 OSS 读取附件并分块返回；供下载接口以流式响应转发。"""
    try:
        with httpx.stream("GET", url, timeout=60.0, follow_redirects=True) as resp:
            if resp.status_code >= 400:
                raise OSSError(f"附件读取失败（{resp.status_code}）", 502)
            for chunk in resp.iter_bytes(chunk_size=chunk_size):
                if chunk:
                    yield chunk
    except httpx.HTTPError as exc:
        raise OSSError(f"连接阿里云 OSS 失败：{exc}", 502) from exc


def delete_object_best_effort(object_key: str) -> None:
    """删除 OSS 对象（尽力而为，失败不影响本地删除）。"""
    if not object_key or not is_configured():
        return
    try:
        key = object_key.lstrip("/")
        date = formatdate(usegmt=True)
        url = f"{_bucket_url()}/{quote(key)}"
        headers = {"Date": date, "Authorization": _sign_request("DELETE", key, "", "", date)}
        resp = httpx.delete(url, headers=headers, timeout=15.0)
        if resp.status_code >= 400 and resp.status_code != 404:
            logger.warning("删除 OSS 对象失败 key=%s status=%s body=%s", key, resp.status_code, resp.text[:120])
    except Exception:
        logger.exception("删除 OSS 对象异常 key=%s", object_key)
