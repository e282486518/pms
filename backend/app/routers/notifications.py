"""站内通知（当前登录成员）：列表、未读数量、标记已读 / 全部已读。"""

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from .. import schemas
from ..database import get_db
from ..services import notifications as notif_service
from ..services import ops, serializers as ser

router = APIRouter(prefix="/api/notifications", tags=["通知"])


@router.get("", response_model=schemas.NotificationList, summary="我的通知列表（站内）", description="返回当前登录成员的通知（评论 @ 提及、负责人评论提醒），按时间倒序，同时返回未读数量；支持 unread_only 与 limit。")
def list_notifications(
    unread_only: bool = Query(False, description="仅返回未读通知"),
    limit: int = Query(30, ge=1, le=100),
    db: Session = Depends(get_db),
):
    me = ops.get_current_user(db)
    items, total = notif_service.list_for_user(db, me.id, unread_only=unread_only, limit=limit)
    unread = notif_service.unread_count(db, me.id)
    return schemas.NotificationList(items=[ser.notification_out(n) for n in items], total=total, unread=unread)


@router.get("/unread-count", response_model=schemas.UnreadCountOut, summary="未读通知数量")
def get_unread_count(db: Session = Depends(get_db)):
    me = ops.get_current_user(db)
    return schemas.UnreadCountOut(count=notif_service.unread_count(db, me.id))


@router.post("/read-all", response_model=schemas.MarkAllReadOut, summary="全部标记已读")
def mark_all_read(db: Session = Depends(get_db)):
    me = ops.get_current_user(db)
    return schemas.MarkAllReadOut(updated=notif_service.mark_all_read(db, me.id))


@router.post("/{notification_id}/read", response_model=schemas.NotificationOut, summary="标记通知已读")
def mark_read(notification_id: int, db: Session = Depends(get_db)):
    me = ops.get_current_user(db)
    notification = notif_service.mark_read(db, me.id, notification_id)
    if notification is None:
        raise HTTPException(status_code=404, detail="通知不存在")
    return ser.notification_out(notification)
