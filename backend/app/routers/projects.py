from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.orm import Session

from .. import schemas
from ..database import get_db
from ..services import ops, serializers as ser

router = APIRouter(prefix="/api/projects", tags=["项目"])


@router.get("", response_model=schemas.ProjectList, summary="项目列表", description="返回项目及其进度统计（需求/任务/BUG 数量与完成率）。")
def list_projects(
    status: str | None = Query(None, description="状态：planning / active / paused / done"),
    q: str | None = Query(None, description="按名称、标识、简介搜索"),
    db: Session = Depends(get_db),
):
    projects = ops.list_projects(db, status=status, q=q)
    return schemas.ProjectList(items=[ser.project_out(p) for p in projects], total=len(projects))


@router.post("", response_model=schemas.ProjectOut, status_code=201, summary="创建项目")
def create_project(payload: schemas.ProjectCreate, db: Session = Depends(get_db)):
    project = ops.create_project(db, payload.model_dump(), actor_id=ops.get_current_user(db).id)
    return ser.project_out(project)


@router.get("/{project_id}", response_model=schemas.ProjectOut, summary="项目详情")
def get_project(project_id: int, db: Session = Depends(get_db)):
    return ser.project_out(ops.get_project(db, project_id))


@router.patch("/{project_id}", response_model=schemas.ProjectOut, summary="更新项目")
def update_project(project_id: int, payload: schemas.ProjectUpdate, db: Session = Depends(get_db)):
    project = ops.update_project(db, project_id, payload.model_dump(exclude_unset=True), actor_id=ops.get_current_user(db).id)
    return ser.project_out(project)


@router.delete("/{project_id}", status_code=204, summary="删除项目", description="级联删除项目下的需求、任务、BUG 及其评论与动态。")
def delete_project(project_id: int, db: Session = Depends(get_db)):
    ops.delete_project(db, project_id, actor_id=ops.get_current_user(db).id)
    return Response(status_code=204)


@router.get("/{project_id}/activities", response_model=list[schemas.ActivityOut], summary="项目动态", description="返回该项目下最近的需求、任务与 BUG 协作动态。")
def project_activities(project_id: int, limit: int = 30, db: Session = Depends(get_db)):
    return [ser.activity_out(a) for a in ops.get_project_activities(db, project_id, limit=limit)]


@router.get("/{project_id}/comments", response_model=list[schemas.CommentOut], summary="项目评论列表")
def list_project_comments(project_id: int, db: Session = Depends(get_db)):
    ops.get_project(db, project_id)
    return [ser.comment_out(c) for c in ops.get_comments(db, "project", project_id)]


@router.post("/{project_id}/comments", response_model=schemas.CommentOut, status_code=201, summary="发表项目评论")
def add_project_comment(project_id: int, payload: schemas.CommentCreate, db: Session = Depends(get_db)):
    ops.get_project(db, project_id)
    user_id = payload.user_id or ops.get_current_user(db).id
    return ser.comment_out(ops.add_comment(db, "project", project_id, payload.content, user_id=user_id))
