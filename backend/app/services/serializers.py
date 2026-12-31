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


def project_stats(project: models.Project) -> schemas.ProjectStats:
    reqs = list(project.requirements)
    tasks = list(project.tasks)
    bugs = list(project.bugs)

    req_done = sum(1 for r in reqs if r.status in ("done", "closed"))
    active_tasks = [t for t in tasks if t.status != "cancelled"]
    tasks_done = sum(1 for t in active_tasks if t.status == "done")
    tasks_todo = sum(1 for t in active_tasks if t.status == "todo")
    tasks_doing = sum(1 for t in active_tasks if t.status == "doing")
    progress = round(tasks_done / len(active_tasks) * 100) if active_tasks else 0

    task_status_counts: dict[str, int] = {}
    for t in tasks:
        task_status_counts[t.status] = task_status_counts.get(t.status, 0) + 1
    requirement_status_counts: dict[str, int] = {}
    for r in reqs:
        requirement_status_counts[r.status] = requirement_status_counts.get(r.status, 0) + 1

    return schemas.ProjectStats(
        requirements_total=len(reqs),
        requirements_open=len(reqs) - req_done,
        requirements_done=req_done,
        tasks_total=len(active_tasks),
        tasks_todo=tasks_todo,
        tasks_doing=tasks_doing,
        tasks_done=tasks_done,
        bugs_total=len(bugs),
        bugs_open=sum(1 for b in bugs if b.status in ("open", "confirmed")),
        progress=progress,
        done_hours=round(sum(t.consumed_hours for t in tasks), 1),
        estimate_hours=round(sum(t.estimate_hours for t in active_tasks), 1),
        task_status_counts=task_status_counts,
        requirement_status_counts=requirement_status_counts,
    )


def project_out(project: models.Project) -> schemas.ProjectOut:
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
        stats=project_stats(project),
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
