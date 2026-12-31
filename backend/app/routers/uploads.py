from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from pydantic import BaseModel
from sqlalchemy.orm import Session

from ..database import get_db
from ..services import audit, oss

router = APIRouter(prefix="/api/uploads", tags=["上传"])


class ImageUploadOut(BaseModel):
    url: str
    key: str
    name: str
    size: int


@router.post(
    "/image",
    response_model=ImageUploadOut,
    status_code=201,
    summary="上传图片到阿里云 OSS",
    description="上传单张图片（jpg / jpeg / png / gif / webp / bmp，最大 10MB）到阿里云 OSS，返回可直接存库的完整链接。",
)
async def upload_image(file: UploadFile = File(...), db: Session = Depends(get_db)):
    data = await file.read(oss.MAX_IMAGE_BYTES + 1)
    if len(data) > oss.MAX_IMAGE_BYTES:
        raise HTTPException(status_code=400, detail="图片超过 10MB 限制")
    try:
        url, key = oss.upload_image(data, file.filename, file.content_type)
    except oss.OSSError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    audit.record(
        db,
        action="上传图片",
        category="upload",
        detail=f"「{file.filename or '图片'}」→ {key}（{len(data)} 字节）",
    )
    return ImageUploadOut(url=url, key=key, name=file.filename or "", size=len(data))
