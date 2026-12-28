from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from .. import schemas
from ..database import get_db
from ..services import ops, serializers as ser

router = APIRouter(prefix="/api", tags=["站点"])


@router.get("/health", summary="健康检查")
def health():
    return {"ok": True}


@router.get("/meta", response_model=schemas.MetaOut, summary="站点元数据", description="返回当前用户、全部成员、枚举取值与中文标签，供前端与 AI 动态适配。")
def meta(db: Session = Depends(get_db)):
    return ops.get_meta(db)


@router.get("/users", response_model=list[schemas.UserOut], summary="成员列表", description="返回所有成员（含 AI 助手），用于负责人选择与姓名到 ID 的解析。")
def users(db: Session = Depends(get_db)):
    return [ser.user_out(u) for u in ops.list_users(db)]


@router.get("/dashboard", response_model=schemas.DashboardOut, summary="个人看板聚合数据", description="一次返回当前用户的统计、任务、相关 BUG、最近动态、项目进展与规则化今日简报。")
def dashboard(db: Session = Depends(get_db)):
    return ops.get_dashboard(db)


@router.get("/search", response_model=schemas.SearchOut, summary="全局搜索", description="在项目、需求、任务、BUG 的标题与描述中搜索。")
def search(q: str = Query("", description="关键词"), db: Session = Depends(get_db)):
    return schemas.SearchOut(query=q, items=ops.search_all(db, q))
