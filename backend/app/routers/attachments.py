"""附件：上传到阿里云 OSS、列表、下载（后端代理并强制以附件形式下载）与删除。"""

from __future__ import annotations

import re
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Response, UploadFile
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from .. import schemas
from ..database import get_db
from ..services import ops, oss, serializers as ser

router = APIRouter(prefix="/api/attachments", tags=["附件"])


def _content_disposition(filename: str) -> str:
    cleaned = re.sub(r'[\r\n"\\]', "_", filename or "attachment").strip() or "attachment"
    ascii_name = cleaned.encode("ascii", "ignore").decode("ascii").strip() or "attachment"
    return f"attachment; filename=\"{ascii_name}\"; filename*=UTF-8''{quote(cleaned, safe='')}"


@router.post(
    "",
    response_model=schemas.AttachmentOut,
    status_code=201,
    summary="上传附件",
    description="上传附件到阿里云 OSS 并关联到项目 / 需求 / 任务 / BUG（单文件最大 50MB）。支持 pdf / office / 常见压缩包 / 文本 / 图片 / 音视频等。",
)
async def upload_attachment(
    entity_type: str = Form(..., description="project / requirement / task / bug"),
    entity_id: int = Form(..., description="关联实体 ID"),
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
):
    ops.ensure_attachment_entity(db, entity_type, entity_id)
    data = await file.read(oss.MAX_ATTACHMENT_BYTES + 1)
    if len(data) > oss.MAX_ATTACHMENT_BYTES:
        raise HTTPException(status_code=400, detail="附件超过 50MB 限制")
    filename = (file.filename or "附件").strip() or "附件"
    try:
        url, key = oss.upload_attachment(data, filename, file.content_type)
    except oss.OSSError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    content_type = (file.content_type or "").strip() or oss.guess_content_type(filename)
    attachment = ops.create_attachment(
        db,
        entity_type=entity_type,
        entity_id=entity_id,
        name=filename,
        url=url,
        object_key=key,
        size=len(data),
        content_type=content_type,
    )
    return ser.attachment_out(attachment)


@router.get("", response_model=schemas.AttachmentList, summary="附件列表")
def list_attachments(
    entity_type: str = Query(..., description="project / requirement / task / bug"),
    entity_id: int = Query(...),
    db: Session = Depends(get_db),
):
    items = ops.list_attachments(db, entity_type, entity_id)
    return schemas.AttachmentList(items=[ser.attachment_out(a) for a in items], total=len(items))


@router.get(
    "/{attachment_id}/download",
    summary="下载附件",
    description="由服务端代理从 OSS 拉取并以附件形式（Content-Disposition: attachment）返回，保留原始文件名。",
)
def download_attachment(attachment_id: int, db: Session = Depends(get_db)):
    attachment = ops.get_attachment(db, attachment_id)
    headers = {
        "Content-Disposition": _content_disposition(attachment.name),
        "Content-Length": str(max(0, attachment.size)),
        "X-Content-Type-Options": "nosniff",
        "Cache-Control": "private, no-store",
    }
    return StreamingResponse(
        oss.iter_download(attachment.url),
        media_type=attachment.content_type or "application/octet-stream",
        headers=headers,
    )


@router.delete("/{attachment_id}", status_code=204, summary="删除附件")
def delete_attachment(attachment_id: int, db: Session = Depends(get_db)):
    object_key = ops.delete_attachment(db, attachment_id)
    if object_key:
        oss.delete_object_best_effort(object_key)
    return Response(status_code=204)
