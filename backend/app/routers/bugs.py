from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.orm import Session

from .. import schemas
from ..database import get_db
from ..services import ops, serializers as ser

router = APIRouter(prefix="/api/bugs", tags=["BUG"])


@router.get("", response_model=schemas.BugList, summary="BUG 列表", description="按项目、状态、严重程度、优先级、负责人与关键词筛选 BUG。")
def list_bugs(
    project_id: int | None = Query(None),
    status: str | None = Query(None, description="open / confirmed / resolved / closed"),
    severity: str | None = Query(None, description="blocker / critical / major / minor"),
    priority: str | None = Query(None),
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
    items, total = ops.list_bugs(
        db,
        project_id=project_id,
        status=status,
        severity=severity,
        priority=priority,
        assignee_id=resolved_assignee,
        q=q,
        limit=limit,
        offset=offset,
    )
    return schemas.BugList(items=[ser.bug_out(b) for b in items], total=total)


@router.post("", response_model=schemas.BugDetail, status_code=201, summary="提交 BUG")
def create_bug(payload: schemas.BugCreate, db: Session = Depends(get_db)):
    data = payload.model_dump()
    data["reporter_id"] = data.get("reporter_id") or ops.get_current_user(db).id
    bug = ops.create_bug(db, data, actor_id=ops.get_current_user(db).id)
    return ser.bug_detail(db, bug)


@router.get("/{bug_id}", response_model=schemas.BugDetail, summary="BUG 详情", description="包含复现步骤、环境、解决方案、关联需求/任务与评论。")
def get_bug(bug_id: int, db: Session = Depends(get_db)):
    return ser.bug_detail(db, ops.get_bug(db, bug_id))


@router.patch("/{bug_id}", response_model=schemas.BugDetail, summary="更新 BUG")
def update_bug(bug_id: int, payload: schemas.BugUpdate, db: Session = Depends(get_db)):
    bug = ops.update_bug(db, bug_id, payload.model_dump(exclude_unset=True), actor_id=ops.get_current_user(db).id)
    return ser.bug_detail(db, bug)


@router.delete("/{bug_id}", status_code=204, summary="删除 BUG")
def delete_bug(bug_id: int, db: Session = Depends(get_db)):
    ops.delete_bug(db, bug_id, actor_id=ops.get_current_user(db).id)
    return Response(status_code=204)


@router.get("/{bug_id}/comments", response_model=list[schemas.CommentOut], summary="BUG 评论列表")
def list_bug_comments(bug_id: int, db: Session = Depends(get_db)):
    ops.get_bug(db, bug_id)
    return [ser.comment_out(c) for c in ops.get_comments(db, "bug", bug_id)]


@router.post("/{bug_id}/comments", response_model=schemas.CommentOut, status_code=201, summary="发表 BUG 评论")
def add_bug_comment(bug_id: int, payload: schemas.CommentCreate, db: Session = Depends(get_db)):
    ops.get_bug(db, bug_id)
    user_id = payload.user_id or ops.get_current_user(db).id
    return ser.comment_out(ops.add_comment(db, "bug", bug_id, payload.content, user_id=user_id))
