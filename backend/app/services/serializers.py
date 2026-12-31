from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import models, schemas
from ..constants import ENTITY_LABELS


def user_out(user: models.User | None) -> schemas.UserOut | None:
    if user is None:
        return None
    return schemas.UserOut.model_validate(user)


def project_brief(project: models.Project | None) -> schemas.ProjectBrief | None:
    if project is None:
        return None
    return schemas.ProjectBrief(id=project.id, name=project.name, key=project.key, color=project.color)


def requirement_brief(req: models.Requirement | None) -> schemas.RequirementBrief | None:
    if req is None:
        return None
    return schemas.RequirementBrief(id=req.id, title=req.title, status=req.status, priority=req.priority)


def entity_ref(entity) -> schemas.EntityRef | None:
    if entity is None:
        return None
    return schemas.EntityRef(id=entity.id, title=entity.title)


def comment_out(c: models.Comment) -> schemas.CommentOut:
    return schemas.CommentOut(
        id=c.id,
        entity_type=c.entity_type,
        entity_id=c.entity_id,
        content=c.content,
        user=user_out(c.user),
        created_at=c.created_at,
    )


def attachment_out(a: models.Attachment) -> schemas.AttachmentOut:
    return schemas.AttachmentOut(
        id=a.id,
        entity_type=a.entity_type,
        entity_id=a.entity_id,
        name=a.name,
        url=a.url,
        size=a.size,
        content_type=a.content_type,
        uploader=user_out(a.uploader),
        created_at=a.created_at,
    )


def notification_out(n: models.Notification) -> schemas.NotificationOut:
    return schemas.NotificationOut(
        id=n.id,
        type=n.type,
        title=n.title,
        content=n.content,
        link=n.link,
        entity_type=n.entity_type,
        entity_id=n.entity_id,
        is_read=n.is_read,
        actor=user_out(n.actor),
        created_at=n.created_at,
    )


def activity_out(a: models.Activity) -> schemas.ActivityOut:
    return schemas.ActivityOut(
        id=a.id,
        entity_type=a.entity_type,
        entity_id=a.entity_id,
        project_id=a.project_id,
        actor=user_out(a.actor),
        action=a.action,
        detail=a.detail,
        created_at=a.created_at,
    )


def project_out(project: models.Project, stats: schemas.ProjectStats | None = None) -> schemas.ProjectOut:
    """项目响应。`stats` 由 `ops.project_stats_map` 通过 SQL 聚合预先计算，避免加载全量子表。"""
    return schemas.ProjectOut(
        id=project.id,
        name=project.name,
        key=project.key,
        description=project.description,
        color=project.color,
        status=project.status,
        owner=user_out(project.owner),
        start_date=project.start_date,
        due_date=project.due_date,
        created_at=project.created_at,
        updated_at=project.updated_at,
        stats=stats or schemas.ProjectStats(),
    )


def task_card(t: models.Task) -> schemas.TaskCard:
    return schemas.TaskCard(
        id=t.id,
        project_id=t.project_id,
        requirement_id=t.requirement_id,
        title=t.title,
        status=t.status,
        priority=t.priority,
        assignee=user_out(t.assignee),
        due_date=t.due_date,
        estimate_hours=t.estimate_hours,
        consumed_hours=t.consumed_hours,
        tags=list(t.tags or []),
        updated_at=t.updated_at,
    )


def requirement_out(r: models.Requirement) -> schemas.RequirementOut:
    tasks = list(r.tasks)
    return schemas.RequirementOut(
        id=r.id,
        title=r.title,
        project_id=r.project_id,
        description=r.description,
        acceptance_criteria=r.acceptance_criteria,
        status=r.status,
        priority=r.priority,
        category=r.category,
        source=r.source,
        project=project_brief(r.project),
        assignee=user_out(r.assignee),
        creator=user_out(r.creator),
        task_total=len(tasks),
        task_done=sum(1 for t in tasks if t.status == "done"),
        created_at=r.created_at,
        updated_at=r.updated_at,
    )


def requirement_detail(db: Session, r: models.Requirement) -> schemas.RequirementDetail:
    comments = db.scalars(
        select(models.Comment)
        .where(models.Comment.entity_type == "requirement", models.Comment.entity_id == r.id)
        .order_by(models.Comment.id.asc())
    ).all()
    base = requirement_out(r)
    return schemas.RequirementDetail(
        **base.model_dump(),
        tasks=[task_card(t) for t in sorted(r.tasks, key=lambda x: x.id)],
        comments=[comment_out(c) for c in comments],
    )


def task_out(t: models.Task) -> schemas.TaskOut:
    return schemas.TaskOut(
        id=t.id,
        title=t.title,
        project_id=t.project_id,
        requirement_id=t.requirement_id,
        description=t.description,
        acceptance_criteria=t.acceptance_criteria,
        status=t.status,
        priority=t.priority,
        assignee=user_out(t.assignee),
        creator=user_out(t.creator),
        project=project_brief(t.project),
        requirement=entity_ref(t.requirement),
        estimate_hours=t.estimate_hours,
        consumed_hours=t.consumed_hours,
        start_date=t.start_date,
        due_date=t.due_date,
        tags=list(t.tags or []),
        completion_note=t.completion_note,
        created_at=t.created_at,
        updated_at=t.updated_at,
        completed_at=t.completed_at,
    )


def task_detail(db: Session, t: models.Task) -> schemas.TaskDetail:
    comments = db.scalars(
        select(models.Comment)
        .where(models.Comment.entity_type == "task", models.Comment.entity_id == t.id)
        .order_by(models.Comment.id.asc())
    ).all()
    return schemas.TaskDetail(**task_out(t).model_dump(), comments=[comment_out(c) for c in comments])


def bug_out(b: models.Bug) -> schemas.BugOut:
    return schemas.BugOut(
        id=b.id,
        title=b.title,
        project_id=b.project_id,
        requirement_id=b.requirement_id,
        task_id=b.task_id,
        description=b.description,
        steps=b.steps,
        environment=b.environment,
        severity=b.severity,
        priority=b.priority,
        status=b.status,
        reporter=user_out(b.reporter),
        assignee=user_out(b.assignee),
        project=project_brief(b.project),
        requirement=entity_ref(b.requirement),
        resolution=b.resolution,
        created_at=b.created_at,
        updated_at=b.updated_at,
        resolved_at=b.resolved_at,
    )


def bug_detail(db: Session, b: models.Bug) -> schemas.BugDetail:
    comments = db.scalars(
        select(models.Comment)
        .where(models.Comment.entity_type == "bug", models.Comment.entity_id == b.id)
        .order_by(models.Comment.id.asc())
    ).all()
    return schemas.BugDetail(**bug_out(b).model_dump(), comments=[comment_out(c) for c in comments])


def entity_title(db: Session, entity_type: str, entity_id: int) -> str:
    model_map = {
        "project": models.Project,
        "requirement": models.Requirement,
        "task": models.Task,
        "bug": models.Bug,
    }
    model = model_map.get(entity_type)
    if model is None:
        return ""
    obj = db.get(model, entity_id)
    return obj.title if hasattr(obj, "title") else (obj.name if obj else "")


def entity_label(entity_type: str) -> str:
    return ENTITY_LABELS.get(entity_type, entity_type)


def audit_log_out(entry: models.AuditLog) -> schemas.AuditLogOut:
    return schemas.AuditLogOut(
        id=entry.id,
        created_at=entry.created_at,
        user_id=entry.user_id,
        user_name=entry.user_name,
        category=entry.category,
        action=entry.action,
        detail=entry.detail,
        entity_type=entry.entity_type,
        entity_id=entry.entity_id,
        method=entry.method,
        path=entry.path,
        status_code=entry.status_code,
        ip=entry.ip,
        request_id=entry.request_id,
    )
