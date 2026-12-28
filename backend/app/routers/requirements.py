from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.orm import Session

from .. import schemas
from ..database import get_db
from ..services import ops, serializers as ser

router = APIRouter(prefix="/api/requirements", tags=["需求"])


@router.get("", response_model=schemas.RequirementList, summary="需求列表", description="按项目、状态、优先级、类型、负责人与关键词筛选需求，返回关联任务的完成进度。")
def list_requirements(
    project_id: int | None = Query(None, description="所属项目 ID"),
    status: str | None = Query(None, description="draft / clarifying / confirmed / in_progress / done / closed"),
    priority: str | None = Query(None),
    category: str | None = Query(None, description="feature / improvement / research / other"),
    assignee: str | None = Query(None, description="负责人：ID、姓名、me 或 ai"),
    assignee_id: int | None = Query(None),
    q: str | None = Query(None),
    limit: int | None = Query(None, ge=1, le=200),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
):
    resolved_assignee = assignee_id
    if resolved_assignee is None and assignee:
        user = ops.resolve_user(db, assignee)
        resolved_assignee = user.id if user else None
    items, total = ops.list_requirements(
        db,
        project_id=project_id,
        status=status,
        priority=priority,
        category=category,
        assignee_id=resolved_assignee,
        q=q,
        limit=limit,
        offset=offset,
    )
    return schemas.RequirementList(items=[ser.requirement_out(r) for r in items], total=total)


@router.post("", response_model=schemas.RequirementDetail, status_code=201, summary="创建需求")
def create_requirement(payload: schemas.RequirementCreate, db: Session = Depends(get_db)):
    data = payload.model_dump()
    data["creator_id"] = data.get("creator_id") or ops.get_current_user(db).id
    req = ops.create_requirement(db, data, actor_id=ops.get_current_user(db).id)
    return ser.requirement_detail(db, req)


@router.get("/{requirement_id}", response_model=schemas.RequirementDetail, summary="需求详情", description="包含需求全文、验收标准、关联任务与评论。")
def get_requirement(requirement_id: int, db: Session = Depends(get_db)):
    return ser.requirement_detail(db, ops.get_requirement(db, requirement_id))


@router.patch("/{requirement_id}", response_model=schemas.RequirementDetail, summary="更新需求")
def update_requirement(requirement_id: int, payload: schemas.RequirementUpdate, db: Session = Depends(get_db)):
    req = ops.update_requirement(db, requirement_id, payload.model_dump(exclude_unset=True), actor_id=ops.get_current_user(db).id)
    return ser.requirement_detail(db, req)


@router.delete("/{requirement_id}", status_code=204, summary="删除需求", description="关联任务与 BUG 会保留并解除关联。")
def delete_requirement(requirement_id: int, db: Session = Depends(get_db)):
    ops.delete_requirement(db, requirement_id, actor_id=ops.get_current_user(db).id)
    return Response(status_code=204)


@router.get("/{requirement_id}/comments", response_model=list[schemas.CommentOut], summary="需求评论列表")
def list_requirement_comments(requirement_id: int, db: Session = Depends(get_db)):
    ops.get_requirement(db, requirement_id)
    return [ser.comment_out(c) for c in ops.get_comments(db, "requirement", requirement_id)]


@router.post("/{requirement_id}/comments", response_model=schemas.CommentOut, status_code=201, summary="发表需求评论")
def add_requirement_comment(requirement_id: int, payload: schemas.CommentCreate, db: Session = Depends(get_db)):
    ops.get_requirement(db, requirement_id)
    user_id = payload.user_id or ops.get_current_user(db).id
    return ser.comment_out(ops.add_comment(db, "requirement", requirement_id, payload.content, user_id=user_id))
