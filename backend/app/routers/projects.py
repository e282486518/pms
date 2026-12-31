from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.orm import Session

from .. import schemas
from ..database import get_db
from ..services import ops, serializers as ser
from .common import register_comment_routes

router = APIRouter(prefix="/api/projects", tags=["项目"])


def _project_out(db: Session, project) -> schemas.ProjectOut:
    stats = ops.project_stats_map(db, [project.id])
    return ser.project_out(project, stats.get(project.id))


@router.get("", response_model=schemas.ProjectList, summary="项目列表", description="返回项目及其进度统计（需求/任务/BUG 数量与完成率）；支持 limit / offset 分页，留空返回全部。")
def list_projects(
    status: str | None = Query(None, description="状态：planning / active / paused / done"),
    q: str | None = Query(None, description="按名称、标识、简介搜索"),
    limit: int | None = Query(None, ge=1, le=200, description="每页数量，留空返回全部"),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
):
    projects = ops.list_projects(db, status=status, q=q, limit=limit, offset=offset)
    total = ops.count_projects(db, status=status, q=q)
    stats = ops.project_stats_map(db, [p.id for p in projects])
    return schemas.ProjectList(items=[ser.project_out(p, stats.get(p.id)) for p in projects], total=total)


@router.post("", response_model=schemas.ProjectOut, status_code=201, summary="创建项目")
def create_project(payload: schemas.ProjectCreate, db: Session = Depends(get_db)):
    project = ops.create_project(db, payload.model_dump(), actor_id=ops.get_current_user(db).id)
    return _project_out(db, project)


@router.get(
    "/options",
    response_model=schemas.ProjectOptionList,
    summary="项目选项（轻量）",
    description="仅返回项目 ID、名称、标识、颜色与状态，不计算需求/任务/BUG 统计与工时；供需求、任务、BUG 页面筛选与表单选择使用。",
)
def list_project_options(db: Session = Depends(get_db)):
    items = ops.list_project_options(db)
    return schemas.ProjectOptionList(items=items, total=len(items))


@router.get("/{project_id}", response_model=schemas.ProjectOut, summary="项目详情")
def get_project(project_id: int, db: Session = Depends(get_db)):
    return _project_out(db, ops.get_project(db, project_id))


@router.patch("/{project_id}", response_model=schemas.ProjectOut, summary="更新项目")
def update_project(project_id: int, payload: schemas.ProjectUpdate, db: Session = Depends(get_db)):
    project = ops.update_project(db, project_id, payload.model_dump(exclude_unset=True), actor_id=ops.get_current_user(db).id)
    return _project_out(db, project)


@router.delete("/{project_id}", status_code=204, summary="删除项目", description="级联删除项目下的需求、任务、BUG 及其评论与动态。")
def delete_project(project_id: int, db: Session = Depends(get_db)):
    ops.delete_project(db, project_id, actor_id=ops.get_current_user(db).id)
    return Response(status_code=204)


@router.get("/{project_id}/activities", response_model=list[schemas.ActivityOut], summary="项目动态", description="返回该项目下最近的需求、任务与 BUG 协作动态。")
def project_activities(project_id: int, limit: int = 30, db: Session = Depends(get_db)):
    return [ser.activity_out(a) for a in ops.get_project_activities(db, project_id, limit=limit)]


register_comment_routes(
    router,
    entity_type="project",
    id_param="project_id",
    label="项目",
    loader=ops.get_project,
)
