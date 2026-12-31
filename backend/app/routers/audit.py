"""管理员专属：操作日志（审计）。仅管理员可查询。"""

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from .. import auth, schemas
from ..database import get_db
from ..services import audit, serializers as ser

router = APIRouter(prefix="/api/audit-logs", tags=["操作日志（仅管理员）"], dependencies=[Depends(auth.require_admin)])


@router.get(
    "",
    response_model=schemas.AuditLogList,
    summary="操作日志列表（仅管理员）",
    description="仅管理员可用。按时间倒序返回登录、业务操作、管理员操作与兜底请求的审计日志；支持关键词搜索与分类筛选，分页 limit 默认 20、最大 100。",
)
def list_audit_logs(
    q: str | None = Query(None, description="按操作人、动作、详情或请求路径搜索"),
    category: str | None = Query(None, description="分类：auth / user / project / requirement / task / bug / comment / ai / token / upload / agent / other"),
    user_id: int | None = Query(None, description="操作人 ID"),
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
):
    items, total = audit.list_logs(db, q=q, category=category, user_id=user_id, limit=limit, offset=offset)
    return schemas.AuditLogList(items=[ser.audit_log_out(entry) for entry in items], total=total)
