from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.orm import Session

from .. import schemas
from ..database import get_db
from ..services import ops, serializers as ser

router = APIRouter(prefix="/api/tasks", tags=["任务"])


@router.get("", response_model=schemas.TaskList, summary="任务列表", description="按项目、需求、状态、优先级、负责人、截止时间与关键词筛选任务，返回需求背景与完成标准。")
def list_tasks(
    project_id: int | None = Query(None),
    requirement_id: int | None = Query(None),
    status: str | None = Query(None, description="todo / doing / done / cancelled；active 表示未取消（todo+doing+done），用于看板分页"),
    priority: str | None = Query(None),
    assignee: str | None = Query(None, description="负责人：ID、姓名、me 或 ai"),
    assignee_id: int | None = Query(None),
    q: str | None = Query(None),
    due: str | None = Query(None, description="截止时间过滤：today / overdue / week"),
    order_by: str = Query("updated", description="排序：updated（最近更新）或 due（截止日期）"),
    limit: int | None = Query(None, ge=1, le=200),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
):
    resolved_assignee = assignee_id
    if resolved_assignee is None and assignee:
        user = ops.resolve_user(db, assignee)
        resolved_assignee = user.id if user else None
    items, total = ops.list_tasks(
        db,
        project_id=project_id,
        requirement_id=requirement_id,
        status=status,
        priority=priority,
        assignee_id=resolved_assignee,
        q=q,
        due=due,
        limit=limit,
        offset=offset,
        order_by=order_by,
    )
    return schemas.TaskList(items=[ser.task_out(t) for t in items], total=total)


@router.post("", response_model=schemas.TaskDetail, status_code=201, summary="创建任务")
def create_task(payload: schemas.TaskCreate, db: Session = Depends(get_db)):
    data = payload.model_dump()
    data["creator_id"] = data.get("creator_id") or ops.get_current_user(db).id
    task = ops.create_task(db, data, actor_id=ops.get_current_user(db).id)
    return ser.task_detail(db, task)


@router.get("/{task_id}", response_model=schemas.TaskDetail, summary="任务详情", description="包含任务描述、完成标准、完成说明、关联需求与评论。")
def get_task(task_id: int, db: Session = Depends(get_db)):
    return ser.task_detail(db, ops.get_task(db, task_id))


@router.patch("/{task_id}", response_model=schemas.TaskDetail, summary="更新任务", description="可更新状态、负责人、工时、截止日期、完成说明等任意字段；状态改为 done 时自动记录完成时间。")
def update_task(task_id: int, payload: schemas.TaskUpdate, db: Session = Depends(get_db)):
    task = ops.update_task(db, task_id, payload.model_dump(exclude_unset=True), actor_id=ops.get_current_user(db).id)
    return ser.task_detail(db, task)


@router.delete("/{task_id}", status_code=204, summary="删除任务")
def delete_task(task_id: int, db: Session = Depends(get_db)):
    ops.delete_task(db, task_id, actor_id=ops.get_current_user(db).id)
    return Response(status_code=204)


@router.get("/{task_id}/comments", response_model=list[schemas.CommentOut], summary="任务评论列表")
def list_task_comments(task_id: int, db: Session = Depends(get_db)):
    ops.get_task(db, task_id)
    return [ser.comment_out(c) for c in ops.get_comments(db, "task", task_id)]


@router.post("/{task_id}/comments", response_model=schemas.CommentOut, status_code=201, summary="发表任务评论")
def add_task_comment(task_id: int, payload: schemas.CommentCreate, db: Session = Depends(get_db)):
    ops.get_task(db, task_id)
    user_id = payload.user_id or ops.get_current_user(db).id
    return ser.comment_out(ops.add_comment(db, "task", task_id, payload.content, user_id=user_id))
