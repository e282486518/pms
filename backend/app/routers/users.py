"""管理员专属：成员管理（添加成员、编辑资料、设置管理员、重置密码、删除成员）。"""

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from .. import auth, models, schemas
from ..database import get_db
from ..services import accounts, serializers as ser
from ..services.ops import OpError

router = APIRouter(prefix="/api/users", tags=["成员管理（仅管理员）"], dependencies=[Depends(auth.require_admin)])


@router.get("", response_model=schemas.UserList, summary="成员列表（分页）", description="仅管理员可用。默认每页 20 个，可用 limit=20/50/100 与 offset 分页；包含内置 AI 成员。")
def list_users(
    q: str | None = Query(None, description="按姓名或手机号搜索"),
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
):
    stmt = select(models.User)
    count_stmt = select(func.count(models.User.id))
    if q and q.strip():
        kw = f"%{q.strip()}%"
        cond = or_(models.User.name.like(kw), models.User.phone.like(kw), models.User.role.like(kw))
        stmt = stmt.where(cond)
        count_stmt = count_stmt.where(cond)
    total = int(db.scalar(count_stmt) or 0)
    stmt = stmt.order_by(models.User.is_ai.asc(), models.User.id.asc()).limit(limit).offset(offset)
    users = list(db.scalars(stmt).all())
    return schemas.UserList(items=[ser.user_out(u) for u in users], total=total)


@router.post("", response_model=schemas.UserOut, status_code=201, summary="添加成员", description="仅管理员可用。不允许自助注册，新成员由管理员在此创建手机号与初始密码。")
def create_user(payload: schemas.UserCreate, _admin: models.User = Depends(auth.require_admin), db: Session = Depends(get_db)):
    user = accounts.create_user(
        db,
        name=payload.name,
        phone=payload.phone,
        password=payload.password,
        role=payload.role,
        color=payload.color,
        is_admin=payload.is_admin,
    )
    return ser.user_out(user)


@router.patch("/{user_id}", response_model=schemas.UserOut, summary="编辑成员", description="仅管理员可用。可修改姓名、手机号、职位、头像色、是否管理员，或重置密码（password 留空不修改）；内置 AI 成员不可编辑。")
def update_user(
    user_id: int,
    payload: schemas.UserUpdate,
    admin: models.User = Depends(auth.require_admin),
    db: Session = Depends(get_db),
):
    target = db.get(models.User, user_id)
    if target is None:
        raise OpError(f"成员 #{user_id} 不存在", 404)
    updated = accounts.update_user(db, target, payload.model_dump(exclude_unset=True), admin)
    return ser.user_out(updated)


@router.delete("/{user_id}", status_code=204, summary="删除成员", description="仅管理员可用。不能删除自己、内置 AI 成员或最后一位管理员；该成员负责的项目 / 任务等会保留并置为未分配。")
def delete_user(user_id: int, admin: models.User = Depends(auth.require_admin), db: Session = Depends(get_db)):
    target = db.get(models.User, user_id)
    if target is None:
        raise OpError(f"成员 #{user_id} 不存在", 404)
    accounts.delete_user(db, target, admin)
    return Response(status_code=204)
