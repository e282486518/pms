"""核心业务操作：所有写入都经过这里，保证 UI、REST API、AI 工具与外部 Agent 行为一致。"""

from __future__ import annotations

import re
import secrets
from collections.abc import Iterable
from datetime import timedelta
from hashlib import sha256
from typing import Any

from sqlalchemy import case, func, or_, select
from sqlalchemy.orm import Session, joinedload, selectinload

from .. import models, schemas
from ..auth import current_user_id_var
from ..config import settings
from ..constants import (
    AUDIT_CATEGORIES,
    BUG_SEVERITIES,
    BUG_STATUSES,
    ENTITY_LABELS,
    LABELS,
    PRIORITIES,
    PROJECT_COLORS,
    PROJECT_STATUSES,
    REASONING_EFFORTS,
    REQUIREMENT_CATEGORIES,
    REQUIREMENT_STATUSES,
    TASK_STATUSES,
)
from ..utils import local_today, utcnow
from . import audit, notifications
from . import serializers as ser
from .tx import commit as _commit


class OpError(Exception):
    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


# 项目只加载负责人；需求 / 任务 / BUG 的统计走 project_stats_map 的 SQL 聚合
PROJECT_LOADS = (joinedload(models.Project.owner),)
REQUIREMENT_LOADS = (
    joinedload(models.Requirement.project),
    joinedload(models.Requirement.assignee),
    joinedload(models.Requirement.creator),
    selectinload(models.Requirement.tasks),
)
TASK_LOADS = (
    joinedload(models.Task.project),
    joinedload(models.Task.requirement),
    joinedload(models.Task.assignee),
    joinedload(models.Task.creator),
)
BUG_LOADS = (
    joinedload(models.Bug.project),
    joinedload(models.Bug.requirement),
    joinedload(models.Bug.reporter),
    joinedload(models.Bug.assignee),
)


# ---------------------------------------------------------------------------
# 用户与基础
# ---------------------------------------------------------------------------


def get_current_user(db: Session) -> models.User:
    """优先返回当前请求上下文的登录成员；系统内部调用（如脚本）回退到首位管理员。"""
    uid = current_user_id_var.get()
    if uid is not None:
        user = db.get(models.User, uid)
        if user is not None and not user.is_ai:
            return user
    admin = db.scalar(
        select(models.User).where(models.User.is_admin.is_(True), models.User.is_ai.is_(False)).order_by(models.User.id)
    )
    if admin is not None:
        return admin
    user = db.scalar(select(models.User).where(models.User.is_ai.is_(False)).order_by(models.User.id))
    if user is None:
        user = db.scalar(select(models.User).order_by(models.User.id))
    if user is None:
        raise OpError("尚未初始化成员数据", 500)
    return user


def get_ai_user(db: Session) -> models.User:
    user = db.scalar(select(models.User).where(models.User.is_ai.is_(True)).order_by(models.User.id))
    if user is None:
        user = get_current_user(db)
    return user


def list_users(db: Session) -> list[models.User]:
    return list(db.scalars(select(models.User).order_by(models.User.id)).all())


def resolve_user(db: Session, value: Any, default: models.User | None = None) -> models.User | None:
    """把 ID、姓名、'我'、'AI' 等解析成用户。value 为 None/空 时返回 default。"""
    if value is None or (isinstance(value, str) and not value.strip()):
        return default
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        user = db.get(models.User, int(value))
        if user is None:
            raise OpError(f"成员 #{value} 不存在")
        return user
    text = str(value).strip()
    if text.isdigit():
        user = db.get(models.User, int(text))
        if user is not None:
            return user
    lowered = text.lower()
    if lowered in {"我", "自己", "me", "current", "当前用户"}:
        return get_current_user(db)
    if lowered in {"ai", "ai助手", "ai 助手", "助手", "机器人", "assistant"}:
        return get_ai_user(db)
    users = list_users(db)
    for u in users:
        if u.name.lower() == lowered or (u.phone and u.phone == text):
            return u
    for u in users:
        if not u.is_ai and (lowered in u.name.lower() or u.name.lower() in lowered) and len(lowered) >= 1:
            return u
    raise OpError(f"找不到成员「{text}」，可用成员：{'、'.join(u.name for u in users)}")


def log_activity(
    db: Session,
    *,
    entity_type: str,
    entity_id: int,
    project_id: int | None,
    actor_id: int | None,
    action: str,
    detail: str = "",
) -> models.Activity:
    activity = models.Activity(
        entity_type=entity_type,
        entity_id=entity_id,
        project_id=project_id,
        actor_id=actor_id,
        action=action,
        detail=detail[:300],
        created_at=utcnow(),
    )
    db.add(activity)
    # 所有业务操作（UI / REST / AI 工具 / 外部 Agent）同时写入管理员审计日志，
    # commit=False：由调用方随业务写入一起提交，保证事务一致。
    if action.startswith("评论"):
        category = "comment"
    elif "附件" in action:
        category = "attachment"
    else:
        category = entity_type
    if category not in AUDIT_CATEGORIES:
        category = "other"
    audit.record(
        db,
        action=action,
        category=category,
        detail=detail,
        entity_type=entity_type,
        entity_id=entity_id,
        user_id=actor_id,
        commit=False,
    )
    return activity


def _get_or_404(db: Session, model, obj_id: int, label: str):
    obj = db.get(model, obj_id)
    if obj is None:
        raise OpError(f"{label} #{obj_id} 不存在", 404)
    return obj


def _check_choice(value: str, allowed: list[str], field_label: str) -> None:
    if value not in allowed:
        raise OpError(f"{field_label} 取值无效：{value}（可选：{'、'.join(allowed)}）")


# ---------------------------------------------------------------------------
# 项目
# ---------------------------------------------------------------------------


def _unique_project_key(db: Session, name: str, exclude_id: int | None = None) -> str:
    ascii_part = re.sub(r"[^A-Z0-9]", "", name.upper())
    if len(ascii_part) >= 2:
        base = ascii_part[:4]
    elif ascii_part:
        base = ascii_part + "P"
    else:
        next_id = (db.scalar(select(func.max(models.Project.id))) or 0) + 1
        base = f"P{next_id:02d}"
    key = base
    suffix = 1
    while True:
        stmt = select(models.Project).where(models.Project.key == key)
        if exclude_id is not None:
            stmt = stmt.where(models.Project.id != exclude_id)
        if db.scalar(stmt) is None:
            return key[:12]
        suffix += 1
        key = f"{base[:8]}{suffix}"


def _normalize_project_key(key: str) -> str:
    cleaned = re.sub(r"[^A-Z0-9]", "", key.upper())
    if len(cleaned) < 2 or len(cleaned) > 8:
        raise OpError("项目标识需为 2-8 位大写字母或数字")
    return cleaned


def _project_conditions(status: str | None = None, q: str | None = None) -> list[Any]:
    conditions: list[Any] = []
    if status:
        _check_choice(status, PROJECT_STATUSES, "项目状态")
        conditions.append(models.Project.status == status)
    if q and q.strip():
        kw = f"%{q.strip()}%"
        conditions.append(or_(models.Project.name.like(kw), models.Project.key.like(kw), models.Project.description.like(kw)))
    return conditions


def list_projects(
    db: Session,
    status: str | None = None,
    q: str | None = None,
    limit: int | None = None,
    offset: int = 0,
) -> list[models.Project]:
    stmt = select(models.Project).options(*PROJECT_LOADS)
    for cond in _project_conditions(status, q):
        stmt = stmt.where(cond)
    stmt = stmt.order_by(models.Project.updated_at.desc())
    if limit:
        stmt = stmt.limit(min(limit, 200)).offset(max(0, offset))
    return list(db.scalars(stmt).unique().all())


def count_projects(db: Session, status: str | None = None, q: str | None = None) -> int:
    stmt = select(func.count(models.Project.id))
    for cond in _project_conditions(status, q):
        stmt = stmt.where(cond)
    return int(db.scalar(stmt) or 0)


def list_project_options(db: Session) -> list[schemas.ProjectOption]:
    """项目下拉选项：仅取 ID / 名称 / 标识 / 颜色 / 状态，不做进度与工时统计。"""
    rows = db.execute(
        select(
            models.Project.id,
            models.Project.name,
            models.Project.key,
            models.Project.color,
            models.Project.status,
        ).order_by(models.Project.updated_at.desc())
    ).all()
    return [
        schemas.ProjectOption(id=row.id, name=row.name, key=row.key, color=row.color, status=row.status)
        for row in rows
    ]


def project_stats_map(db: Session, project_ids: Iterable[int]) -> dict[int, schemas.ProjectStats]:
    """按项目 ID 批量聚合需求 / 任务 / BUG 统计（SQL GROUP BY），不加载子表实体。"""
    ids = [int(pid) for pid in dict.fromkeys(project_ids) if pid is not None]
    if not ids:
        return {}
    result: dict[int, schemas.ProjectStats] = {pid: schemas.ProjectStats() for pid in ids}

    req_rows = db.execute(
        select(models.Requirement.project_id, models.Requirement.status, func.count(models.Requirement.id))
        .where(models.Requirement.project_id.in_(ids))
        .group_by(models.Requirement.project_id, models.Requirement.status)
    ).all()
    for pid, status_value, count in req_rows:
        stats = result[pid]
        count = int(count or 0)
        stats.requirements_total += count
        stats.requirement_status_counts[status_value] = stats.requirement_status_counts.get(status_value, 0) + count

    task_rows = db.execute(
        select(
            models.Task.project_id,
            models.Task.status,
            func.count(models.Task.id),
            func.coalesce(func.sum(models.Task.consumed_hours), 0.0),
            func.coalesce(func.sum(models.Task.estimate_hours), 0.0),
        )
        .where(models.Task.project_id.in_(ids))
        .group_by(models.Task.project_id, models.Task.status)
    ).all()
    done_hours: dict[int, float] = {}
    estimate_hours: dict[int, float] = {}
    for pid, status_value, count, consumed, estimate in task_rows:
        stats = result[pid]
        count = int(count or 0)
        stats.task_status_counts[status_value] = stats.task_status_counts.get(status_value, 0) + count
        done_hours[pid] = done_hours.get(pid, 0.0) + float(consumed or 0.0)
        if status_value != "cancelled":
            stats.tasks_total += count
            estimate_hours[pid] = estimate_hours.get(pid, 0.0) + float(estimate or 0.0)
            if status_value == "todo":
                stats.tasks_todo += count
            elif status_value == "doing":
                stats.tasks_doing += count
            elif status_value == "done":
                stats.tasks_done += count

    bug_rows = db.execute(
        select(models.Bug.project_id, models.Bug.status, func.count(models.Bug.id))
        .where(models.Bug.project_id.in_(ids))
        .group_by(models.Bug.project_id, models.Bug.status)
    ).all()
    for pid, status_value, count in bug_rows:
        stats = result[pid]
        count = int(count or 0)
        stats.bugs_total += count
        if status_value in ("open", "confirmed"):
            stats.bugs_open += count

    for pid, stats in result.items():
        stats.requirements_done = stats.requirement_status_counts.get("done", 0) + stats.requirement_status_counts.get("closed", 0)
        stats.requirements_open = stats.requirements_total - stats.requirements_done
        stats.done_hours = round(done_hours.get(pid, 0.0), 1)
        stats.estimate_hours = round(estimate_hours.get(pid, 0.0), 1)
        stats.progress = round(stats.tasks_done / stats.tasks_total * 100) if stats.tasks_total else 0
    return result


def get_project(db: Session, project_id: int) -> models.Project:
    stmt = select(models.Project).options(*PROJECT_LOADS).where(models.Project.id == project_id)
    project = db.scalars(stmt).unique().first()
    if project is None:
        raise OpError(f"项目 #{project_id} 不存在", 404)
    return project


def get_project_activities(db: Session, project_id: int, limit: int = 30) -> list[models.Activity]:
    get_project(db, project_id)
    stmt = (
        select(models.Activity)
        .options(joinedload(models.Activity.actor))
        .where(models.Activity.project_id == project_id, models.Activity.entity_id > 0)
        .order_by(models.Activity.created_at.desc(), models.Activity.id.desc())
        .limit(min(limit, 100))
    )
    return list(db.scalars(stmt).all())


def create_project(db: Session, data: dict[str, Any], actor_id: int | None = None) -> models.Project:
    name = (data.get("name") or "").strip()
    if not name:
        raise OpError("项目名称不能为空")
    _check_choice(data.get("status", "planning"), PROJECT_STATUSES, "项目状态")
    actor = db.get(models.User, actor_id) if actor_id else get_current_user(db)
    owner = resolve_user(db, data.get("owner_id"), default=actor)
    key = _normalize_project_key(data["key"]) if data.get("key") else _unique_project_key(db, name)
    if db.scalar(select(models.Project).where(models.Project.key == key)) is not None:
        raise OpError(f"项目标识 {key} 已被使用")
    color = data.get("color") or PROJECT_COLORS[0]
    project = models.Project(
        name=name,
        key=key,
        description=data.get("description") or "",
        color=color,
        status=data.get("status") or "planning",
        owner_id=owner.id if owner else None,
        start_date=data.get("start_date"),
        due_date=data.get("due_date"),
    )
    db.add(project)
    db.flush()
    log_activity(
        db,
        entity_type="project",
        entity_id=project.id,
        project_id=project.id,
        actor_id=actor.id if actor else None,
        action="创建了项目",
        detail=f"「{project.name}」",
    )
    _commit(db)
    return get_project(db, project.id)


def update_project(db: Session, project_id: int, data: dict[str, Any], actor_id: int | None = None) -> models.Project:
    project = _get_or_404(db, models.Project, project_id, "项目")
    actor = db.get(models.User, actor_id) if actor_id else get_current_user(db)
    changes: list[str] = []
    if "name" in data and data["name"] is not None:
        name = data["name"].strip()
        if not name:
            raise OpError("项目名称不能为空")
        if name != project.name:
            project.name = name
            changes.append("名称")
    if "key" in data and data["key"] is not None:
        key = _normalize_project_key(data["key"])
        if key != project.key:
            dup = db.scalar(select(models.Project).where(models.Project.key == key, models.Project.id != project_id))
            if dup is not None:
                raise OpError(f"项目标识 {key} 已被使用")
            project.key = key
            changes.append("标识")
    if "description" in data and data["description"] is not None:
        project.description = data["description"]
        changes.append("简介")
    if "color" in data and data["color"]:
        project.color = data["color"]
        changes.append("颜色")
    if "status" in data and data["status"] is not None:
        _check_choice(data["status"], PROJECT_STATUSES, "项目状态")
        if data["status"] != project.status:
            changes.append(f"状态：{LABELS['project_status'].get(project.status, project.status)} → {LABELS['project_status'].get(data['status'], data['status'])}")
            project.status = data["status"]
    if "owner_id" in data:
        owner = resolve_user(db, data["owner_id"])
        project.owner_id = owner.id if owner else None
        changes.append("负责人")
    if "start_date" in data:
        project.start_date = data["start_date"]
        changes.append("开始日期")
    if "due_date" in data:
        project.due_date = data["due_date"]
        changes.append("截止日期")
    project.updated_at = utcnow()
    if changes:
        log_activity(
            db,
            entity_type="project",
            entity_id=project.id,
            project_id=project.id,
            actor_id=actor.id if actor else None,
            action="更新了项目",
            detail=f"「{project.name}」· {'、'.join(changes)}",
        )
    _commit(db)
    return get_project(db, project.id)


def _entity_ids_for_project(db: Session, project_id: int) -> tuple[list[int], list[int], list[int]]:
    req_ids = list(db.scalars(select(models.Requirement.id).where(models.Requirement.project_id == project_id)))
    task_ids = list(db.scalars(select(models.Task.id).where(models.Task.project_id == project_id)))
    bug_ids = list(db.scalars(select(models.Bug.id).where(models.Bug.project_id == project_id)))
    return req_ids, task_ids, bug_ids


def delete_project(db: Session, project_id: int, actor_id: int | None = None) -> None:
    project = _get_or_404(db, models.Project, project_id, "项目")
    req_ids, task_ids, bug_ids = _entity_ids_for_project(db, project_id)
    actor = db.get(models.User, actor_id) if actor_id else get_current_user(db)
    # 解除任务/缺陷对需求的引用，再级联删除项目下的实体
    for model, ids in ((models.Task, task_ids), (models.Bug, bug_ids)):
        if ids:
            for obj in db.scalars(select(model).where(model.id.in_(ids))).all():
                if model is models.Task and obj.requirement_id is not None:
                    obj.requirement_id = None
                if model is models.Bug:
                    if obj.requirement_id is not None:
                        obj.requirement_id = None
                    if obj.task_id is not None:
                        obj.task_id = None
    for etype, ids in (("requirement", req_ids), ("task", task_ids), ("bug", bug_ids), ("project", [project_id])):
        if ids:
            for c in db.scalars(select(models.Comment).where(models.Comment.entity_type == etype, models.Comment.entity_id.in_(ids))).all():
                db.delete(c)
            for a in db.scalars(select(models.Activity).where(models.Activity.entity_type == etype, models.Activity.entity_id.in_(ids))).all():
                db.delete(a)
            for att in db.scalars(select(models.Attachment).where(models.Attachment.entity_type == etype, models.Attachment.entity_id.in_(ids))).all():
                db.delete(att)
    if actor:
        log_activity(
            db,
            entity_type="project",
            entity_id=0,
            project_id=None,
            actor_id=actor.id,
            action="删除了项目",
            detail=f"「{project.name}」",
        )
    db.flush()
    db.delete(project)
    _commit(db)


# ---------------------------------------------------------------------------
# 需求
# ---------------------------------------------------------------------------


def _ensure_project(db: Session, project_id: int) -> models.Project:
    project = db.get(models.Project, project_id)
    if project is None:
        raise OpError(f"项目 #{project_id} 不存在，请先调用 list_projects 获取有效项目 ID")
    return project


def list_requirements(
    db: Session,
    *,
    project_id: int | None = None,
    status: str | None = None,
    priority: str | None = None,
    category: str | None = None,
    assignee_id: int | None = None,
    q: str | None = None,
    limit: int | None = None,
    offset: int = 0,
) -> tuple[list[models.Requirement], int]:
    stmt = select(models.Requirement).options(*REQUIREMENT_LOADS)
    count_stmt = select(func.count(models.Requirement.id))
    conditions = []
    if project_id:
        conditions.append(models.Requirement.project_id == project_id)
    if status:
        _check_choice(status, REQUIREMENT_STATUSES, "需求状态")
        conditions.append(models.Requirement.status == status)
    if priority:
        _check_choice(priority, PRIORITIES, "优先级")
        conditions.append(models.Requirement.priority == priority)
    if category:
        _check_choice(category, REQUIREMENT_CATEGORIES, "需求类型")
        conditions.append(models.Requirement.category == category)
    if assignee_id:
        conditions.append(models.Requirement.assignee_id == assignee_id)
    if q and q.strip():
        kw = f"%{q.strip()}%"
        conditions.append(or_(models.Requirement.title.like(kw), models.Requirement.description.like(kw)))
    for cond in conditions:
        stmt = stmt.where(cond)
        count_stmt = count_stmt.where(cond)
    stmt = stmt.order_by(models.Requirement.updated_at.desc(), models.Requirement.id.desc())
    if limit:
        stmt = stmt.limit(min(limit, 200)).offset(offset)
    items = list(db.scalars(stmt).unique().all())
    total = db.scalar(count_stmt) or 0
    return items, total


def get_requirement(db: Session, requirement_id: int) -> models.Requirement:
    stmt = select(models.Requirement).options(*REQUIREMENT_LOADS).where(models.Requirement.id == requirement_id)
    req = db.scalars(stmt).unique().first()
    if req is None:
        raise OpError(f"需求 #{requirement_id} 不存在", 404)
    return req


def create_requirement(db: Session, data: dict[str, Any], actor_id: int | None = None) -> models.Requirement:
    title = (data.get("title") or "").strip()
    if not title:
        raise OpError("需求标题不能为空")
    project_id = data.get("project_id")
    if not project_id:
        raise OpError("需求必须归属一个项目，请提供 project_id")
    _ensure_project(db, int(project_id))
    for field, allowed, label in (
        ("status", REQUIREMENT_STATUSES, "需求状态"),
        ("priority", PRIORITIES, "优先级"),
        ("category", REQUIREMENT_CATEGORIES, "需求类型"),
    ):
        _check_choice(data.get(field) or {"status": "draft", "priority": "medium", "category": "feature"}[field], allowed, label)
    actor = db.get(models.User, actor_id) if actor_id else get_current_user(db)
    assignee = resolve_user(db, data.get("assignee_id"))
    req = models.Requirement(
        project_id=int(project_id),
        title=title,
        description=data.get("description") or "",
        acceptance_criteria=data.get("acceptance_criteria") or "",
        status=data.get("status") or "draft",
        priority=data.get("priority") or "medium",
        category=data.get("category") or "feature",
        source=data.get("source") or "",
        creator_id=actor.id if actor else None,
        assignee_id=assignee.id if assignee else None,
    )
    db.add(req)
    db.flush()
    log_activity(
        db,
        entity_type="requirement",
        entity_id=req.id,
        project_id=req.project_id,
        actor_id=actor.id if actor else None,
        action="创建了需求",
        detail=f"「{req.title}」",
    )
    _commit(db)
    return get_requirement(db, req.id)


_REQUIREMENT_FIELD_LABELS = {
    "title": "标题",
    "project_id": "项目",
    "description": "描述",
    "acceptance_criteria": "验收标准",
    "priority": "优先级",
    "category": "类型",
    "status": "状态",
    "source": "来源",
    "assignee_id": "负责人",
}


def update_requirement(
    db: Session, requirement_id: int, data: dict[str, Any], actor_id: int | None = None, action: str = "更新了需求"
) -> models.Requirement:
    req = get_requirement(db, requirement_id)
    actor = db.get(models.User, actor_id) if actor_id else get_current_user(db)
    changes: list[str] = []
    if "title" in data and data["title"] is not None:
        title = data["title"].strip()
        if not title:
            raise OpError("需求标题不能为空")
        if title != req.title:
            req.title = title
            changes.append("标题")
    if "project_id" in data and data["project_id"] is not None:
        if data["project_id"] != req.project_id:
            _ensure_project(db, int(data["project_id"]))
            for task in list(req.tasks):
                task.project_id = int(data["project_id"])
            for bug in db.scalars(select(models.Bug).where(models.Bug.requirement_id == req.id)).all():
                bug.project_id = int(data["project_id"])
            req.project_id = int(data["project_id"])
            changes.append("所属项目")
    if "description" in data and data["description"] is not None:
        req.description = data["description"]
        changes.append("描述")
    if "acceptance_criteria" in data and data["acceptance_criteria"] is not None:
        req.acceptance_criteria = data["acceptance_criteria"]
        changes.append("验收标准")
    if "priority" in data and data["priority"] is not None:
        _check_choice(data["priority"], PRIORITIES, "优先级")
        if data["priority"] != req.priority:
            changes.append(f"优先级：{LABELS['priority'][req.priority]} → {LABELS['priority'][data['priority']]}")
            req.priority = data["priority"]
    if "category" in data and data["category"] is not None:
        _check_choice(data["category"], REQUIREMENT_CATEGORIES, "需求类型")
        if data["category"] != req.category:
            req.category = data["category"]
            changes.append("类型")
    if "status" in data and data["status"] is not None:
        _check_choice(data["status"], REQUIREMENT_STATUSES, "需求状态")
        if data["status"] != req.status:
            changes.append(f"状态：{LABELS['requirement_status'][req.status]} → {LABELS['requirement_status'][data['status']]}")
            req.status = data["status"]
    if "source" in data and data["source"] is not None:
        req.source = data["source"]
        changes.append("来源")
    if "assignee_id" in data:
        assignee = resolve_user(db, data["assignee_id"])
        new_id = assignee.id if assignee else None
        if new_id != req.assignee_id:
            req.assignee_id = new_id
            changes.append(f"负责人：{assignee.name if assignee else '未分配'}")
    req.updated_at = utcnow()
    if changes:
        log_activity(
            db,
            entity_type="requirement",
            entity_id=req.id,
            project_id=req.project_id,
            actor_id=actor.id if actor else None,
            action=action,
            detail=f"「{req.title}」· {'、'.join(changes)}",
        )
    _commit(db)
    return get_requirement(db, req.id)


def delete_requirement(db: Session, requirement_id: int, actor_id: int | None = None) -> None:
    req = get_requirement(db, requirement_id)
    actor = db.get(models.User, actor_id) if actor_id else get_current_user(db)
    for task in list(req.tasks):
        task.requirement_id = None
    for bug in db.scalars(select(models.Bug).where(models.Bug.requirement_id == req.id)).all():
        bug.requirement_id = None
    db.flush()
    for c in db.scalars(select(models.Comment).where(models.Comment.entity_type == "requirement", models.Comment.entity_id == req.id)).all():
        db.delete(c)
    for a in db.scalars(select(models.Activity).where(models.Activity.entity_type == "requirement", models.Activity.entity_id == req.id)).all():
        db.delete(a)
    for att in db.scalars(select(models.Attachment).where(models.Attachment.entity_type == "requirement", models.Attachment.entity_id == req.id)).all():
        db.delete(att)
    if actor:
        log_activity(
            db,
            entity_type="requirement",
            entity_id=0,
            project_id=req.project_id,
            actor_id=actor.id,
            action="删除了需求",
            detail=f"「{req.title}」",
        )
    db.delete(req)
    _commit(db)


# ---------------------------------------------------------------------------
# 任务
# ---------------------------------------------------------------------------


def _task_query_options():
    return TASK_LOADS


def list_tasks(
    db: Session,
    *,
    project_id: int | None = None,
    requirement_id: int | None = None,
    status: str | None = None,
    priority: str | None = None,
    assignee_id: int | None = None,
    q: str | None = None,
    due: str | None = None,
    limit: int | None = None,
    offset: int = 0,
    order_by: str = "updated",
) -> tuple[list[models.Task], int]:
    stmt = select(models.Task).options(*TASK_LOADS)
    count_stmt = select(func.count(models.Task.id))
    conditions = []
    if project_id:
        conditions.append(models.Task.project_id == project_id)
    if requirement_id:
        conditions.append(models.Task.requirement_id == requirement_id)
    if status:
        if status == "active":
            # 看板视图：todo / doing / done，不含已取消
            conditions.append(models.Task.status != "cancelled")
        else:
            _check_choice(status, TASK_STATUSES, "任务状态")
            conditions.append(models.Task.status == status)
    if priority:
        _check_choice(priority, PRIORITIES, "优先级")
        conditions.append(models.Task.priority == priority)
    if assignee_id:
        conditions.append(models.Task.assignee_id == assignee_id)
    if q and q.strip():
        kw = f"%{q.strip()}%"
        conditions.append(or_(models.Task.title.like(kw), models.Task.description.like(kw), models.Task.acceptance_criteria.like(kw)))
    today = local_today()
    if due == "today":
        conditions.append(models.Task.due_date == today)
    elif due == "overdue":
        conditions.append(models.Task.due_date < today)
        conditions.append(models.Task.status.notin_(["done", "cancelled"]))
    elif due == "week":
        conditions.append(models.Task.due_date >= today)
        conditions.append(models.Task.due_date <= today + timedelta(days=7))
    for cond in conditions:
        stmt = stmt.where(cond)
        count_stmt = count_stmt.where(cond)
    if order_by == "due":
        stmt = stmt.order_by(models.Task.due_date.is_(None), models.Task.due_date.asc(), models.Task.id.desc())
    else:
        stmt = stmt.order_by(models.Task.updated_at.desc(), models.Task.id.desc())
    if limit:
        stmt = stmt.limit(min(limit, 200)).offset(offset)
    items = list(db.scalars(stmt).unique().all())
    total = db.scalar(count_stmt) or 0
    return items, total


def get_task(db: Session, task_id: int) -> models.Task:
    stmt = select(models.Task).options(*TASK_LOADS).where(models.Task.id == task_id)
    task = db.scalars(stmt).unique().first()
    if task is None:
        raise OpError(f"任务 #{task_id} 不存在", 404)
    return task


def _validate_task_links(
    db: Session, project_id: int, requirement_id: int | None
) -> None:
    _ensure_project(db, project_id)
    if requirement_id is not None:
        req = db.get(models.Requirement, requirement_id)
        if req is None:
            raise OpError(f"需求 #{requirement_id} 不存在")
        if req.project_id != project_id:
            raise OpError(f"需求 #{requirement_id} 不属于项目 #{project_id}，请先确认归属")


def _normalize_tags(tags: Any) -> list[str]:
    if not tags:
        return []
    if isinstance(tags, str):
        tags = [t.strip() for t in re.split(r"[,，、]", tags)]
    result: list[str] = []
    for tag in tags:
        text = str(tag).strip().lstrip("#")
        if text and text not in result:
            result.append(text[:24])
    return result[:10]


def create_task(db: Session, data: dict[str, Any], actor_id: int | None = None) -> models.Task:
    title = (data.get("title") or "").strip()
    if not title:
        raise OpError("任务标题不能为空")
    project_id = data.get("project_id")
    if not project_id:
        raise OpError("任务必须归属一个项目，请提供 project_id")
    project_id = int(project_id)
    requirement_id = data.get("requirement_id")
    _validate_task_links(db, project_id, requirement_id)
    status = data.get("status") or "todo"
    priority = data.get("priority") or "medium"
    _check_choice(status, TASK_STATUSES, "任务状态")
    _check_choice(priority, PRIORITIES, "优先级")
    actor = db.get(models.User, actor_id) if actor_id else get_current_user(db)
    assignee = resolve_user(db, data.get("assignee_id"))
    now = utcnow()
    task = models.Task(
        project_id=project_id,
        requirement_id=requirement_id,
        title=title,
        description=data.get("description") or "",
        acceptance_criteria=data.get("acceptance_criteria") or "",
        status=status,
        priority=priority,
        assignee_id=assignee.id if assignee else None,
        creator_id=actor.id if actor else None,
        estimate_hours=float(data.get("estimate_hours") or 0),
        consumed_hours=float(data.get("consumed_hours") or 0),
        start_date=data.get("start_date"),
        due_date=data.get("due_date"),
        tags=_normalize_tags(data.get("tags")),
        completion_note=data.get("completion_note") or "",
        completed_at=now if status == "done" else None,
        created_at=now,
        updated_at=now,
    )
    db.add(task)
    db.flush()
    log_activity(
        db,
        entity_type="task",
        entity_id=task.id,
        project_id=task.project_id,
        actor_id=actor.id if actor else None,
        action="创建了任务",
        detail=f"「{task.title}」" + (f" · 指派给 {assignee.name}" if assignee else ""),
    )
    _commit(db)
    return get_task(db, task.id)


_TASK_FIELD_LABELS = {
    "title": "标题",
    "description": "描述",
    "acceptance_criteria": "完成标准",
    "priority": "优先级",
    "assignee_id": "负责人",
    "estimate_hours": "预估工时",
    "consumed_hours": "已耗工时",
    "due_date": "截止日期",
    "start_date": "开始日期",
    "tags": "标签",
    "requirement_id": "关联需求",
}


def update_task(
    db: Session,
    task_id: int,
    data: dict[str, Any],
    actor_id: int | None = None,
    action: str | None = None,
    activity_detail: str | None = None,
    silent_comment: bool = False,
) -> models.Task:
    task = get_task(db, task_id)
    actor = db.get(models.User, actor_id) if actor_id else get_current_user(db)
    old_status = task.status
    changes: list[str] = []

    new_project_id = task.project_id
    project_changed = False
    if "project_id" in data and data["project_id"] is not None and int(data["project_id"]) != task.project_id:
        new_project_id = int(data["project_id"])
        _ensure_project(db, new_project_id)
        project_changed = True

    new_requirement_id = task.requirement_id
    requirement_explicit = "requirement_id" in data
    if requirement_explicit:
        new_requirement_id = data["requirement_id"]
        if new_requirement_id is not None:
            req = db.get(models.Requirement, int(new_requirement_id))
            if req is None:
                raise OpError(f"需求 #{new_requirement_id} 不存在")
            if req.project_id != new_project_id:
                raise OpError(f"需求 #{new_requirement_id} 不属于项目 #{new_project_id}")
    elif project_changed and task.requirement_id is not None:
        # 移动项目时，原需求不再匹配则自动解除关联
        req = db.get(models.Requirement, task.requirement_id)
        if req is None or req.project_id != new_project_id:
            new_requirement_id = None
            changes.append("解除关联需求")

    if project_changed:
        task.project_id = new_project_id
        changes.append("所属项目")
    if new_requirement_id != task.requirement_id:
        task.requirement_id = new_requirement_id
        if not (project_changed and requirement_explicit is False):
            changes.append("关联需求" if new_requirement_id else "解除关联需求")

    if "title" in data and data["title"] is not None:
        title = data["title"].strip()
        if not title:
            raise OpError("任务标题不能为空")
        if title != task.title:
            task.title = title
            changes.append("标题")
    if "description" in data and data["description"] is not None:
        task.description = data["description"]
        changes.append("描述")
    if "acceptance_criteria" in data and data["acceptance_criteria"] is not None:
        task.acceptance_criteria = data["acceptance_criteria"]
        changes.append("完成标准")
    if "priority" in data and data["priority"] is not None:
        _check_choice(data["priority"], PRIORITIES, "优先级")
        if data["priority"] != task.priority:
            changes.append(f"优先级：{LABELS['priority'][task.priority]} → {LABELS['priority'][data['priority']]}")
            task.priority = data["priority"]
    if "assignee_id" in data:
        assignee = resolve_user(db, data["assignee_id"])
        new_assignee_id = assignee.id if assignee else None
        if new_assignee_id != task.assignee_id:
            task.assignee_id = new_assignee_id
            changes.append(f"负责人：{assignee.name if assignee else '未分配'}")
    for field in ("estimate_hours", "consumed_hours"):
        if field in data and data[field] is not None:
            value = round(float(data[field]), 2)
            if value != getattr(task, field):
                setattr(task, field, value)
                changes.append(_TASK_FIELD_LABELS[field])
    for field in ("start_date", "due_date"):
        if field in data:
            if data[field] != getattr(task, field):
                setattr(task, field, data[field])
                changes.append(_TASK_FIELD_LABELS[field])
    if "tags" in data and data["tags"] is not None:
        tags = _normalize_tags(data["tags"])
        if tags != list(task.tags or []):
            task.tags = tags
            changes.append("标签")
    if "completion_note" in data and data["completion_note"] is not None:
        if data["completion_note"] != task.completion_note:
            task.completion_note = data["completion_note"]
            changes.append("完成说明")
    if "status" in data and data["status"] is not None:
        new_status = data["status"]
        _check_choice(new_status, TASK_STATUSES, "任务状态")
        if new_status != old_status:
            changes.append(f"状态：{LABELS['task_status'][old_status]} → {LABELS['task_status'][new_status]}")
            task.status = new_status
            if new_status == "done":
                task.completed_at = utcnow()
            else:
                task.completed_at = None

    task.updated_at = utcnow()
    if changes:
        if action is None:
            if task.status == "done" and old_status != "done":
                action = "完成了任务"
            else:
                action = "更新了任务"
        if activity_detail is None:
            activity_detail = f"「{task.title}」· {'、'.join(changes)}"
        log_activity(
            db,
            entity_type="task",
            entity_id=task.id,
            project_id=task.project_id,
            actor_id=actor.id if actor else None,
            action=action,
            detail=activity_detail,
        )
    _commit(db)
    return get_task(db, task.id)


def complete_task(
    db: Session,
    task_id: int,
    *,
    summary: str,
    consumed_hours: float | None = None,
    status: str = "done",
    actor_id: int | None = None,
    claim_if_unassigned_to_ai: bool = True,
) -> models.Task:
    """完成任务（AI 工具与外部 Agent 共用）：写入完成说明、工时、评论与动态。"""
    task = get_task(db, task_id)
    actor = db.get(models.User, actor_id) if actor_id else get_current_user(db)
    ai_user = get_ai_user(db) if actor is None or not actor.is_ai else actor
    update_data: dict[str, Any] = {"status": status, "completion_note": summary}
    if consumed_hours is not None:
        update_data["consumed_hours"] = consumed_hours
    elif status == "done" and task.estimate_hours and task.consumed_hours == 0:
        update_data["consumed_hours"] = task.estimate_hours
    if claim_if_unassigned_to_ai and task.assignee_id is None and ai_user is not None:
        update_data["assignee_id"] = ai_user.id
    if status == "done":
        detail = f"「{task.title}」"
        if update_data.get("consumed_hours"):
            detail += f" · 记录 {update_data['consumed_hours']}h"
        task = update_task(
            db,
            task_id,
            update_data,
            actor_id=ai_user.id if ai_user else None,
            action="完成了任务",
            activity_detail=detail,
        )
    else:
        label = "任务执行受阻" if status == "doing" else "退回任务"
        task = update_task(
            db,
            task_id,
            update_data,
            actor_id=ai_user.id if ai_user else None,
            action=f"更新了任务（{label}）",
            activity_detail=f"「{task.title}」· {summary[:120]}",
        )
    comment = models.Comment(
        entity_type="task",
        entity_id=task.id,
        user_id=ai_user.id if ai_user else (actor.id if actor else None),
        content=("完成说明：" if status == "done" else "执行说明：") + summary,
        created_at=utcnow(),
    )
    db.add(comment)
    _commit(db)
    return get_task(db, task.id)


def claim_task(db: Session, task_id: int, actor_id: int | None = None, assignee_id: int | None = None) -> models.Task:
    task = get_task(db, task_id)
    actor = db.get(models.User, actor_id) if actor_id else (db.get(models.User, assignee_id) if assignee_id else get_current_user(db))
    target = db.get(models.User, assignee_id) if assignee_id else actor
    if target is None:
        target = actor
    data: dict[str, Any] = {"status": "doing"}
    if target is not None and task.assignee_id != target.id:
        data["assignee_id"] = target.id
    detail = f"「{task.title}」" + (f" · 由 {target.name} 认领" if target else "")
    updated = update_task(db, task_id, data, actor_id=target.id if target else actor_id, action="认领了任务", activity_detail=detail)
    return updated


def delete_task(db: Session, task_id: int, actor_id: int | None = None) -> None:
    task = get_task(db, task_id)
    actor = db.get(models.User, actor_id) if actor_id else get_current_user(db)
    for bug in db.scalars(select(models.Bug).where(models.Bug.task_id == task.id)).all():
        bug.task_id = None
    db.flush()
    for c in db.scalars(select(models.Comment).where(models.Comment.entity_type == "task", models.Comment.entity_id == task.id)).all():
        db.delete(c)
    for a in db.scalars(select(models.Activity).where(models.Activity.entity_type == "task", models.Activity.entity_id == task.id)).all():
        db.delete(a)
    for att in db.scalars(select(models.Attachment).where(models.Attachment.entity_type == "task", models.Attachment.entity_id == task.id)).all():
        db.delete(att)
    if actor:
        log_activity(
            db,
            entity_type="task",
            entity_id=0,
            project_id=task.project_id,
            actor_id=actor.id,
            action="删除了任务",
            detail=f"「{task.title}」",
        )
    db.delete(task)
    _commit(db)


# ---------------------------------------------------------------------------
# BUG
# ---------------------------------------------------------------------------


def _bug_conditions(
    *,
    project_id: int | None = None,
    status: str | None = None,
    severity: str | None = None,
    priority: str | None = None,
    assignee_id: int | None = None,
    q: str | None = None,
) -> list[Any]:
    conditions: list[Any] = []
    if project_id:
        conditions.append(models.Bug.project_id == project_id)
    if status:
        _check_choice(status, BUG_STATUSES, "BUG 状态")
        conditions.append(models.Bug.status == status)
    if severity:
        _check_choice(severity, BUG_SEVERITIES, "严重程度")
        conditions.append(models.Bug.severity == severity)
    if priority:
        _check_choice(priority, PRIORITIES, "优先级")
        conditions.append(models.Bug.priority == priority)
    if assignee_id:
        conditions.append(models.Bug.assignee_id == assignee_id)
    if q and q.strip():
        kw = f"%{q.strip()}%"
        conditions.append(or_(models.Bug.title.like(kw), models.Bug.description.like(kw), models.Bug.steps.like(kw)))
    return conditions


def list_bugs(
    db: Session,
    *,
    project_id: int | None = None,
    status: str | None = None,
    severity: str | None = None,
    priority: str | None = None,
    assignee_id: int | None = None,
    q: str | None = None,
    limit: int | None = None,
    offset: int = 0,
) -> tuple[list[models.Bug], int]:
    stmt = select(models.Bug).options(*BUG_LOADS)
    count_stmt = select(func.count(models.Bug.id))
    conditions = _bug_conditions(
        project_id=project_id,
        status=status,
        severity=severity,
        priority=priority,
        assignee_id=assignee_id,
        q=q,
    )
    for cond in conditions:
        stmt = stmt.where(cond)
        count_stmt = count_stmt.where(cond)
    stmt = stmt.order_by(models.Bug.updated_at.desc(), models.Bug.id.desc())
    if limit:
        stmt = stmt.limit(min(limit, 200)).offset(offset)
    items = list(db.scalars(stmt).unique().all())
    total = db.scalar(count_stmt) or 0
    return items, total


def bug_stats(
    db: Session,
    *,
    project_id: int | None = None,
    status: str | None = None,
    severity: str | None = None,
    priority: str | None = None,
    assignee_id: int | None = None,
    q: str | None = None,
) -> schemas.BugStats:
    """按当前筛选条件聚合 BUG 统计（与分页无关，供列表页顶部指标卡使用）。"""
    conditions = _bug_conditions(
        project_id=project_id,
        status=status,
        severity=severity,
        priority=priority,
        assignee_id=assignee_id,
        q=q,
    )
    stmt = (
        select(models.Bug.status, models.Bug.severity, func.count(models.Bug.id))
        .where(*conditions)
        .group_by(models.Bug.status, models.Bug.severity)
    )
    stats = schemas.BugStats()
    for status_value, severity_value, count in db.execute(stmt).all():
        count = int(count or 0)
        stats.total += count
        if status_value in ("open", "confirmed"):
            stats.open += count
            if severity_value in ("blocker", "critical"):
                stats.critical += count
        elif status_value == "resolved":
            stats.resolved += count
        elif status_value == "closed":
            stats.closed += count
    return stats


def get_bug(db: Session, bug_id: int) -> models.Bug:
    stmt = select(models.Bug).options(*BUG_LOADS).where(models.Bug.id == bug_id)
    bug = db.scalars(stmt).unique().first()
    if bug is None:
        raise OpError(f"BUG #{bug_id} 不存在", 404)
    return bug


def _validate_bug_links(db: Session, project_id: int, requirement_id: int | None, task_id: int | None) -> None:
    _ensure_project(db, project_id)
    if requirement_id is not None:
        req = db.get(models.Requirement, int(requirement_id))
        if req is None:
            raise OpError(f"需求 #{requirement_id} 不存在")
        if req.project_id != project_id:
            raise OpError(f"需求 #{requirement_id} 不属于项目 #{project_id}")
    if task_id is not None:
        task = db.get(models.Task, int(task_id))
        if task is None:
            raise OpError(f"任务 #{task_id} 不存在")
        if task.project_id != project_id:
            raise OpError(f"任务 #{task_id} 不属于项目 #{project_id}")


def create_bug(db: Session, data: dict[str, Any], actor_id: int | None = None) -> models.Bug:
    title = (data.get("title") or "").strip()
    if not title:
        raise OpError("BUG 标题不能为空")
    project_id = data.get("project_id")
    if not project_id:
        raise OpError("BUG 必须归属一个项目，请提供 project_id")
    project_id = int(project_id)
    requirement_id = data.get("requirement_id")
    task_id = data.get("task_id")
    _validate_bug_links(db, project_id, requirement_id, task_id)
    status = data.get("status") or "open"
    severity = data.get("severity") or "major"
    priority = data.get("priority") or "medium"
    _check_choice(status, BUG_STATUSES, "BUG 状态")
    _check_choice(severity, BUG_SEVERITIES, "严重程度")
    _check_choice(priority, PRIORITIES, "优先级")
    actor = db.get(models.User, actor_id) if actor_id else get_current_user(db)
    assignee = resolve_user(db, data.get("assignee_id"))
    reporter = resolve_user(db, data.get("reporter_id"), default=actor)
    now = utcnow()
    bug = models.Bug(
        project_id=project_id,
        requirement_id=requirement_id,
        task_id=task_id,
        title=title,
        description=data.get("description") or "",
        steps=data.get("steps") or "",
        environment=data.get("environment") or "",
        severity=severity,
        priority=priority,
        status=status,
        reporter_id=reporter.id if reporter else None,
        assignee_id=assignee.id if assignee else None,
        resolution=data.get("resolution") or "",
        resolved_at=now if status in ("resolved", "closed") else None,
        created_at=now,
        updated_at=now,
    )
    db.add(bug)
    db.flush()
    log_activity(
        db,
        entity_type="bug",
        entity_id=bug.id,
        project_id=bug.project_id,
        actor_id=actor.id if actor else None,
        action="提交了 BUG",
        detail=f"「{bug.title}」· 严重程度：{LABELS['bug_severity'][severity]}"
        + (f" · 指派给 {assignee.name}" if assignee else ""),
    )
    _commit(db)
    return get_bug(db, bug.id)


def update_bug(db: Session, bug_id: int, data: dict[str, Any], actor_id: int | None = None) -> models.Bug:
    bug = get_bug(db, bug_id)
    actor = db.get(models.User, actor_id) if actor_id else get_current_user(db)
    old_status = bug.status
    changes: list[str] = []

    new_project_id = bug.project_id
    project_changed = False
    if "project_id" in data and data["project_id"] is not None and int(data["project_id"]) != bug.project_id:
        new_project_id = int(data["project_id"])
        _ensure_project(db, new_project_id)
        project_changed = True
    new_req_id = bug.requirement_id
    new_task_id = bug.task_id
    if "requirement_id" in data:
        new_req_id = data["requirement_id"]
    elif project_changed:
        new_req_id = None
    if "task_id" in data:
        new_task_id = data["task_id"]
    elif project_changed:
        new_task_id = None
    _validate_bug_links(db, new_project_id, new_req_id, new_task_id)
    if project_changed:
        bug.project_id = new_project_id
        changes.append("所属项目")
    if new_req_id != bug.requirement_id:
        bug.requirement_id = new_req_id
        changes.append("关联需求" if new_req_id else "解除关联需求")
    if new_task_id != bug.task_id:
        bug.task_id = new_task_id
        changes.append("关联任务" if new_task_id else "解除关联任务")

    if "title" in data and data["title"] is not None:
        title = data["title"].strip()
        if not title:
            raise OpError("BUG 标题不能为空")
        if title != bug.title:
            bug.title = title
            changes.append("标题")
    if "description" in data and data["description"] is not None:
        bug.description = data["description"]
        changes.append("描述")
    if "steps" in data and data["steps"] is not None:
        bug.steps = data["steps"]
        changes.append("复现步骤")
    if "environment" in data and data["environment"] is not None:
        bug.environment = data["environment"]
        changes.append("环境")
    if "severity" in data and data["severity"] is not None:
        _check_choice(data["severity"], BUG_SEVERITIES, "严重程度")
        if data["severity"] != bug.severity:
            changes.append(f"严重程度：{LABELS['bug_severity'][bug.severity]} → {LABELS['bug_severity'][data['severity']]}")
            bug.severity = data["severity"]
    if "priority" in data and data["priority"] is not None:
        _check_choice(data["priority"], PRIORITIES, "优先级")
        if data["priority"] != bug.priority:
            changes.append(f"优先级：{LABELS['priority'][bug.priority]} → {LABELS['priority'][data['priority']]}")
            bug.priority = data["priority"]
    if "status" in data and data["status"] is not None:
        _check_choice(data["status"], BUG_STATUSES, "BUG 状态")
        if data["status"] != bug.status:
            changes.append(f"状态：{LABELS['bug_status'][bug.status]} → {LABELS['bug_status'][data['status']]}")
            bug.status = data["status"]
            if data["status"] in ("resolved", "closed"):
                if bug.resolved_at is None:
                    bug.resolved_at = utcnow()
            else:
                bug.resolved_at = None
    if "assignee_id" in data:
        assignee = resolve_user(db, data["assignee_id"])
        new_assignee_id = assignee.id if assignee else None
        if new_assignee_id != bug.assignee_id:
            bug.assignee_id = new_assignee_id
            changes.append(f"负责人：{assignee.name if assignee else '未分配'}")
    if "reporter_id" in data and data["reporter_id"] is not None:
        reporter = resolve_user(db, data["reporter_id"])
        if reporter and reporter.id != bug.reporter_id:
            bug.reporter_id = reporter.id
            changes.append("提交人")
    if "resolution" in data and data["resolution"] is not None:
        if data["resolution"] != bug.resolution:
            bug.resolution = data["resolution"]
            changes.append("解决方案")

    bug.updated_at = utcnow()
    if changes:
        action = "更新了 BUG"
        if old_status not in ("resolved", "closed") and bug.status in ("resolved", "closed"):
            action = "解决了 BUG" if bug.status == "resolved" else "关闭了 BUG"
        elif old_status == "resolved" and bug.status == "closed":
            action = "关闭了 BUG"
        log_activity(
            db,
            entity_type="bug",
            entity_id=bug.id,
            project_id=bug.project_id,
            actor_id=actor.id if actor else None,
            action=action,
            detail=f"「{bug.title}」· {'、'.join(changes)}",
        )
    _commit(db)
    return get_bug(db, bug.id)


def delete_bug(db: Session, bug_id: int, actor_id: int | None = None) -> None:
    bug = get_bug(db, bug_id)
    actor = db.get(models.User, actor_id) if actor_id else get_current_user(db)
    for c in db.scalars(select(models.Comment).where(models.Comment.entity_type == "bug", models.Comment.entity_id == bug.id)).all():
        db.delete(c)
    for a in db.scalars(select(models.Activity).where(models.Activity.entity_type == "bug", models.Activity.entity_id == bug.id)).all():
        db.delete(a)
    for att in db.scalars(select(models.Attachment).where(models.Attachment.entity_type == "bug", models.Attachment.entity_id == bug.id)).all():
        db.delete(att)
    if actor:
        log_activity(
            db,
            entity_type="bug",
            entity_id=0,
            project_id=bug.project_id,
            actor_id=actor.id,
            action="删除了 BUG",
            detail=f"「{bug.title}」",
        )
    db.delete(bug)
    _commit(db)


# ---------------------------------------------------------------------------
# 评论与动态
# ---------------------------------------------------------------------------


def add_comment(
    db: Session, entity_type: str, entity_id: int, content: str, user_id: int | None = None
) -> models.Comment:
    if entity_type not in ENTITY_LABELS:
        raise OpError(f"不支持的实体类型：{entity_type}")
    text = (content or "").strip()
    if not text:
        raise OpError("评论内容不能为空")
    model_map = {
        "project": models.Project,
        "requirement": models.Requirement,
        "task": models.Task,
        "bug": models.Bug,
    }
    entity = db.get(model_map[entity_type], entity_id)
    if entity is None:
        raise OpError(f"{ENTITY_LABELS[entity_type]} #{entity_id} 不存在", 404)
    user = db.get(models.User, user_id) if user_id else get_current_user(db)
    comment = models.Comment(
        entity_type=entity_type,
        entity_id=entity_id,
        user_id=user.id if user else None,
        content=text,
        created_at=utcnow(),
    )
    db.add(comment)
    db.flush()
    project_id = entity.id if entity_type == "project" else getattr(entity, "project_id", None)
    entity_label = f" {ENTITY_LABELS[entity_type]}" if entity_type == "bug" else ENTITY_LABELS[entity_type]
    log_activity(
        db,
        entity_type=entity_type,
        entity_id=entity_id,
        project_id=project_id,
        actor_id=user.id if user else None,
        action=f"评论了{entity_label}",
        detail=(getattr(entity, "title", None) or getattr(entity, "name", ""))[:60] + "：" + text[:120].replace("\n", " "),
    )
    notifications.notify_comment(
        db,
        entity_type=entity_type,
        entity_id=entity_id,
        entity=entity,
        commenter=user,
        content=text,
    )
    _commit(db)
    comment = db.scalars(select(models.Comment).options(joinedload(models.Comment.user)).where(models.Comment.id == comment.id)).first()
    return comment


def get_comments(db: Session, entity_type: str, entity_id: int) -> list[models.Comment]:
    return list(
        db.scalars(
            select(models.Comment)
            .options(joinedload(models.Comment.user))
            .where(models.Comment.entity_type == entity_type, models.Comment.entity_id == entity_id)
            .order_by(models.Comment.id.asc())
        ).all()
    )


# ---------------------------------------------------------------------------
# 附件
# ---------------------------------------------------------------------------

_ATTACHMENT_MODELS = {
    "project": models.Project,
    "requirement": models.Requirement,
    "task": models.Task,
    "bug": models.Bug,
}


def ensure_attachment_entity(db: Session, entity_type: str, entity_id: int):
    """校验附件关联的实体存在并返回实体对象。"""
    if entity_type not in ENTITY_LABELS or entity_type not in _ATTACHMENT_MODELS:
        raise OpError(f"不支持的实体类型：{entity_type}")
    entity = db.get(_ATTACHMENT_MODELS[entity_type], entity_id)
    if entity is None:
        raise OpError(f"{ENTITY_LABELS[entity_type]} #{entity_id} 不存在", 404)
    return entity


def _attachment_project_id(entity_type: str, entity) -> int | None:
    if entity_type == "project":
        return entity.id
    return getattr(entity, "project_id", None)


def _attachment_entity_title(entity) -> str:
    return (getattr(entity, "title", None) or getattr(entity, "name", "") or "")[:60]


def list_attachments(db: Session, entity_type: str, entity_id: int) -> list[models.Attachment]:
    ensure_attachment_entity(db, entity_type, entity_id)
    return list(
        db.scalars(
            select(models.Attachment)
            .options(joinedload(models.Attachment.uploader))
            .where(models.Attachment.entity_type == entity_type, models.Attachment.entity_id == entity_id)
            .order_by(models.Attachment.id.asc())
        ).unique().all()
    )


def get_attachment(db: Session, attachment_id: int) -> models.Attachment:
    attachment = db.scalars(
        select(models.Attachment)
        .options(joinedload(models.Attachment.uploader))
        .where(models.Attachment.id == attachment_id)
    ).first()
    if attachment is None:
        raise OpError(f"附件 #{attachment_id} 不存在", 404)
    return attachment


def create_attachment(
    db: Session,
    *,
    entity_type: str,
    entity_id: int,
    name: str,
    url: str,
    object_key: str,
    size: int,
    content_type: str,
    user_id: int | None = None,
) -> models.Attachment:
    entity = ensure_attachment_entity(db, entity_type, entity_id)
    user = db.get(models.User, user_id) if user_id else get_current_user(db)
    attachment = models.Attachment(
        entity_type=entity_type,
        entity_id=entity_id,
        name=(name or "附件")[:255],
        url=url[:500],
        object_key=(object_key or "")[:300],
        size=max(0, int(size or 0)),
        content_type=(content_type or "application/octet-stream")[:120],
        uploader_id=user.id if user else None,
        created_at=utcnow(),
    )
    db.add(attachment)
    db.flush()
    log_activity(
        db,
        entity_type=entity_type,
        entity_id=entity_id,
        project_id=_attachment_project_id(entity_type, entity),
        actor_id=user.id if user else None,
        action="上传了附件",
        detail=f"「{_attachment_entity_title(entity)}」· 「{attachment.name}」",
    )
    _commit(db)
    return get_attachment(db, attachment.id)


def delete_attachment(db: Session, attachment_id: int) -> str:
    """删除附件记录并写入动态 / 审计日志；返回 OSS object key 供调用方清理对象。"""
    attachment = get_attachment(db, attachment_id)
    actor = get_current_user(db)
    entity_type, entity_id = attachment.entity_type, attachment.entity_id
    entity = db.get(_ATTACHMENT_MODELS.get(entity_type), entity_id) if entity_type in _ATTACHMENT_MODELS else None
    name = attachment.name
    object_key = attachment.object_key or ""
    title = _attachment_entity_title(entity) if entity is not None else f"#{entity_id}"
    db.delete(attachment)
    log_activity(
        db,
        entity_type=entity_type if entity_type in _ATTACHMENT_MODELS else "project",
        entity_id=entity_id if entity_type in _ATTACHMENT_MODELS else 0,
        project_id=_attachment_project_id(entity_type, entity) if entity is not None else None,
        actor_id=actor.id if actor else None,
        action="删除了附件",
        detail=f"「{title}」· 「{name}」",
    )
    _commit(db)
    return object_key


# ---------------------------------------------------------------------------
# 看板、搜索、元数据
# ---------------------------------------------------------------------------


def get_dashboard(db: Session) -> schemas.DashboardOut:
    """个人看板：统计与列表全部在数据库侧筛选 / 排序 / 截断，避免加载全量任务与需求。"""
    me = get_current_user(db)
    today = local_today()
    now = utcnow()
    week_ago = now - timedelta(days=7)
    priority_rank = case(
        (models.Task.priority == "urgent", 0),
        (models.Task.priority == "high", 1),
        (models.Task.priority == "medium", 2),
        (models.Task.priority == "low", 3),
        else_=9,
    )
    my_task_conditions = (models.Task.assignee_id == me.id,)
    open_statuses = ["todo", "doing"]

    status_counts = {
        status_value: int(count or 0)
        for status_value, count in db.execute(
            select(models.Task.status, func.count(models.Task.id))
            .where(*my_task_conditions)
            .group_by(models.Task.status)
        ).all()
    }
    my_todo = status_counts.get("todo", 0)
    my_doing = status_counts.get("doing", 0)
    my_done = status_counts.get("done", 0)

    def _column(status_value: str, limit: int, order_by: tuple[Any, ...]) -> list[models.Task]:
        stmt = (
            select(models.Task)
            .options(*TASK_LOADS)
            .where(*my_task_conditions, models.Task.status == status_value)
            .order_by(*order_by)
            .limit(limit)
        )
        return list(db.scalars(stmt).unique().all())

    todo = _column(
        "todo",
        8,
        (priority_rank, models.Task.due_date.is_(None), models.Task.due_date.asc(), models.Task.id.desc()),
    )
    doing = _column(
        "doing",
        8,
        (priority_rank, models.Task.due_date.is_(None), models.Task.due_date.asc(), models.Task.id.desc()),
    )
    done = _column("done", 6, (models.Task.completed_at.is_(None), models.Task.completed_at.desc(), models.Task.id.desc()))

    overdue_stmt = (
        *my_task_conditions,
        models.Task.status.in_(open_statuses),
        models.Task.due_date.is_not(None),
        models.Task.due_date < today,
    )
    due_today_stmt = (*my_task_conditions, models.Task.status.in_(open_statuses), models.Task.due_date == today)
    overdue_count = int(db.scalar(select(func.count(models.Task.id)).where(*overdue_stmt)) or 0)
    due_today_count = int(db.scalar(select(func.count(models.Task.id)).where(*due_today_stmt)) or 0)
    my_done_week = int(
        db.scalar(
            select(func.count(models.Task.id)).where(
                *my_task_conditions,
                models.Task.status == "done",
                models.Task.completed_at.is_not(None),
                models.Task.completed_at >= week_ago,
            )
        )
        or 0
    )
    overdue_tasks = list(
        db.scalars(
            select(models.Task)
            .where(*overdue_stmt)
            .order_by(models.Task.due_date.asc(), models.Task.id.desc())
            .limit(2)
        ).all()
    )
    due_today_tasks = list(
        db.scalars(
            select(models.Task)
            .where(*due_today_stmt)
            .order_by(priority_rank, models.Task.id.desc())
            .limit(2)
        ).all()
    )

    # 我的 BUG：我负责或我提交且未关闭的；列表取前 6 条，统计使用真实总数
    bug_conditions = (
        or_(models.Bug.assignee_id == me.id, models.Bug.reporter_id == me.id),
        models.Bug.status.in_(["open", "confirmed"]),
    )
    my_bugs = list(
        db.scalars(
            select(models.Bug)
            .options(*BUG_LOADS)
            .where(*bug_conditions)
            .order_by(models.Bug.updated_at.desc())
            .limit(6)
        ).unique().all()
    )
    open_bugs = int(db.scalar(select(func.count(models.Bug.id)).where(*bug_conditions)) or 0)

    my_requirements = int(
        db.scalar(
            select(func.count(models.Requirement.id)).where(
                models.Requirement.assignee_id == me.id,
                models.Requirement.status.notin_(["done", "closed"]),
            )
        )
        or 0
    )

    active_projects = int(db.scalar(select(func.count(models.Project.id)).where(models.Project.status == "active")) or 0)
    projects_for_dash = list(
        db.scalars(
            select(models.Project)
            .options(*PROJECT_LOADS)
            .order_by(case((models.Project.status == "active", 0), else_=1), models.Project.id)
            .limit(4)
        ).all()
    )
    projects_stats = project_stats_map(db, [p.id for p in projects_for_dash])

    activities = list(
        db.scalars(
            select(models.Activity)
            .options(joinedload(models.Activity.actor))
            .where(models.Activity.entity_id > 0)
            .order_by(models.Activity.created_at.desc(), models.Activity.id.desc())
            .limit(14)
        ).all()
    )

    stats = {
        "my_todo": my_todo,
        "my_doing": my_doing,
        "my_done_week": my_done_week,
        "due_today": due_today_count,
        "overdue": overdue_count,
        "open_bugs": open_bugs,
        "my_requirements": my_requirements,
        "active_projects": active_projects,
    }

    # 规则化每日简报（离线可用；LLM 模式下 AI 可进一步解读）
    points: list[str] = []
    if overdue_count:
        names = "、".join(f"「{t.title}」" for t in overdue_tasks[:2])
        points.append(f"有 {overdue_count} 个任务已逾期：{names}{' 等' if overdue_count > 2 else ''}，建议今天优先处理。")
    if due_today_count:
        names = "、".join(f"「{t.title}」" for t in due_today_tasks[:2])
        points.append(f"今天有 {due_today_count} 个任务到期：{names}。")
    if my_doing:
        points.append(f"你正在推进 {my_doing} 个任务，本周已累计完成 {my_done_week} 个。")
    if open_bugs:
        crit = [b for b in my_bugs if b.severity in ("blocker", "critical")]
        extra = f"，其中 {len(crit)} 个为严重/致命级别" if crit else ""
        points.append(f"与你相关的未关闭 BUG 有 {open_bugs} 个{extra}。")
    if due_today_count == 0 and overdue_count == 0 and my_todo:
        points.append(f"今天没有到期任务，可以从待处理清单中挑选 {min(2, my_todo)} 项推进。")
    if not points:
        points.append("当前没有紧急事项，可以整理需求池或规划下一阶段目标。")
    suggestion = "先清掉逾期事项，再把「进行中」控制在 3 项以内。" if overdue_count else "保持节奏，优先推进进行中的任务。"
    if my_doing > 3:
        suggestion = "进行中的任务偏多，建议先收口再开启新任务。"

    briefing = schemas.Briefing(
        title="今日工作简报",
        points=points[:3],
        suggestion=suggestion,
        prompts=["帮我安排今天的工作", "读取分配给 AI 助手的任务并自动完成", "帮我澄清一个新需求"],
    )

    return schemas.DashboardOut(
        user=ser.user_out(me),
        date=today,
        stats=stats,
        tasks=schemas.MyTasks(
            todo=[ser.task_out(t) for t in todo],
            doing=[ser.task_out(t) for t in doing],
            done=[ser.task_out(t) for t in done],
            counts={"todo": my_todo, "doing": my_doing, "done": my_done},
        ),
        bugs=[ser.bug_out(b) for b in my_bugs],
        activities=[ser.activity_out(a) for a in activities],
        projects=[ser.project_out(p, projects_stats.get(p.id)) for p in projects_for_dash],
        briefing=briefing,
    )


def search_all(db: Session, query: str, limit: int = 6) -> list[schemas.SearchEntity]:
    q = (query or "").strip()
    if not q:
        return []
    kw = f"%{q}%"
    results: list[schemas.SearchEntity] = []
    for p in db.scalars(
        select(models.Project).where(or_(models.Project.name.like(kw), models.Project.key.like(kw))).limit(limit)
    ).all():
        results.append(schemas.SearchEntity(type="project", id=p.id, title=p.name, subtitle=p.key, status=p.status, url=f"/projects/{p.id}"))
    for r in db.scalars(
        select(models.Requirement).options(joinedload(models.Requirement.project)).where(or_(models.Requirement.title.like(kw), models.Requirement.description.like(kw))).limit(limit)
    ).all():
        results.append(
            schemas.SearchEntity(
                type="requirement",
                id=r.id,
                title=r.title,
                subtitle=(r.project.name if r.project else ""),
                status=r.status,
                url=f"/requirements?open={r.id}",
            )
        )
    for t in db.scalars(
        select(models.Task).options(joinedload(models.Task.project)).where(or_(models.Task.title.like(kw), models.Task.description.like(kw))).limit(limit)
    ).all():
        results.append(
            schemas.SearchEntity(
                type="task",
                id=t.id,
                title=t.title,
                subtitle=(t.project.name if t.project else ""),
                status=t.status,
                url=f"/tasks?open={t.id}",
            )
        )
    for b in db.scalars(
        select(models.Bug).options(joinedload(models.Bug.project)).where(or_(models.Bug.title.like(kw), models.Bug.description.like(kw))).limit(limit)
    ).all():
        results.append(
            schemas.SearchEntity(
                type="bug",
                id=b.id,
                title=b.title,
                subtitle=(b.project.name if b.project else ""),
                status=b.status,
                url=f"/bugs?open={b.id}",
            )
        )
    return results


def get_meta(db: Session) -> schemas.MetaOut:
    return schemas.MetaOut(
        app_name=settings.app_name,
        current_user=ser.user_out(get_current_user(db)),
        users=[ser.user_out(u) for u in list_users(db)],
        labels=LABELS,
        entity_labels=ENTITY_LABELS,
        enums={
            "priority": PRIORITIES,
            "requirement_status": REQUIREMENT_STATUSES,
            "requirement_category": REQUIREMENT_CATEGORIES,
            "task_status": TASK_STATUSES,
            "bug_status": BUG_STATUSES,
            "bug_severity": BUG_SEVERITIES,
            "project_status": PROJECT_STATUSES,
        },
        colors=PROJECT_COLORS,
        audit_categories=AUDIT_CATEGORIES,
    )


# ---------------------------------------------------------------------------
# AI 设置与 API 令牌
# ---------------------------------------------------------------------------


def get_ai_setting_row(db: Session) -> models.AISetting:
    row = db.get(models.AISetting, 1)
    if row is None:
        row = models.AISetting(
            id=1,
            base_url=settings.llm_base_url,
            model=settings.llm_model,
            reasoning_effort=settings.llm_reasoning_effort,
            api_key="",
        )
        db.add(row)
        _commit(db)
        db.refresh(row)
    return row


def effective_ai_config(db: Session) -> dict[str, Any]:
    row = get_ai_setting_row(db)
    if row.api_key.strip():
        key, source = row.api_key.strip(), "settings"
    elif settings.llm_api_key.strip():
        key, source = settings.llm_api_key.strip(), "env"
    else:
        key, source = "", "none"
    base_url = (row.base_url or settings.llm_base_url).strip()
    model = (row.model or settings.llm_model).strip()
    effort = (row.reasoning_effort or settings.llm_reasoning_effort or "").strip().lower()
    if effort not in REASONING_EFFORTS:
        effort = ""
    return {"base_url": base_url, "model": model, "reasoning_effort": effort, "api_key": key, "key_source": source}


def mask_key(key: str) -> str:
    if not key:
        return ""
    if len(key) <= 8:
        return "•" * len(key)
    return f"{key[:3]}{'•' * 8}{key[-4:]}"


def provider_label(base_url: str) -> str:
    lowered = (base_url or "").lower()
    if "deepseek" in lowered:
        return "DeepSeek"
    if "openai.com" in lowered:
        return "OpenAI"
    if "dashscope" in lowered or "aliyuncs" in lowered:
        return "通义千问"
    if "moonshot" in lowered:
        return "Kimi"
    if "localhost" in lowered or "127.0.0.1" in lowered:
        return "本地模型"
    return "OpenAI 兼容服务"


def ai_settings_out(db: Session) -> schemas.AISettingsOut:
    cfg = effective_ai_config(db)
    return schemas.AISettingsOut(
        base_url=cfg["base_url"],
        model=cfg["model"],
        reasoning_effort=cfg["reasoning_effort"],
        api_key_masked=mask_key(cfg["api_key"]),
        has_api_key=bool(cfg["api_key"]),
        key_source=cfg["key_source"],
        mode="llm" if cfg["api_key"] else "local",
        provider_label=provider_label(cfg["base_url"]),
    )


def ai_status_out(db: Session) -> schemas.AIStatusOut:
    cfg = effective_ai_config(db)
    return schemas.AIStatusOut(
        mode="llm" if cfg["api_key"] else "local",
        model=cfg["model"],
        provider=provider_label(cfg["base_url"]),
        label=f"{cfg['model']} · {provider_label(cfg['base_url'])}" if cfg["api_key"] else "本地模式 · 无需 API Key",
    )


def update_ai_settings(db: Session, data: dict[str, Any]) -> schemas.AISettingsOut:
    row = get_ai_setting_row(db)
    changes: list[str] = []
    if data.get("base_url"):
        base_url = data["base_url"].strip().rstrip("/")
        if not base_url.startswith(("http://", "https://")):
            raise OpError("Base URL 需以 http:// 或 https:// 开头")
        row.base_url = base_url
        changes.append(f"Base URL={base_url}")
    if data.get("model"):
        row.model = data["model"].strip()
        changes.append(f"模型={row.model}")
    if "reasoning_effort" in data:
        effort = (data.get("reasoning_effort") or "").strip().lower()
        if effort not in REASONING_EFFORTS:
            raise OpError("思考强度取值无效，可选：默认、none、low、medium、high、max")
        row.reasoning_effort = effort
        changes.append(f"思考强度={effort or '默认'}")
    if data.get("clear_api_key"):
        row.api_key = ""
        changes.append("清除 API Key")
    elif data.get("api_key"):
        row.api_key = data["api_key"].strip()
        changes.append("更新 API Key")
    row.updated_at = utcnow()
    audit.record(
        db,
        action="保存模型设置",
        category="ai",
        detail=" · ".join(changes) or "无变更",
        commit=False,
    )
    _commit(db)
    return ai_settings_out(db)


def _token_hash(token: str) -> str:
    return sha256(token.encode("utf-8")).hexdigest()


def token_out(t: models.APIToken) -> schemas.TokenOut:
    return schemas.TokenOut(
        id=t.id,
        name=t.name,
        prefix=t.prefix,
        created_at=t.created_at,
        last_used_at=t.last_used_at,
        revoked=t.revoked_at is not None,
    )


def list_tokens(db: Session) -> list[models.APIToken]:
    return list(db.scalars(select(models.APIToken).order_by(models.APIToken.id.desc())).all())


def create_token(db: Session, name: str, created_by_id: int | None = None) -> tuple[models.APIToken, str]:
    raw = "qzp_" + secrets.token_urlsafe(32)
    token = models.APIToken(
        created_by_id=created_by_id,
        name=name.strip() or "未命名令牌",
        prefix=raw[:10] + "…",
        token_hash=_token_hash(raw),
        created_at=utcnow(),
    )
    db.add(token)
    audit.record(
        db,
        action="创建 API 令牌",
        category="token",
        detail=f"「{token.name}」({token.prefix})",
        user_id=created_by_id,
        commit=False,
    )
    _commit(db)
    db.refresh(token)
    return token, raw


def revoke_token(db: Session, token_id: int) -> None:
    token = db.get(models.APIToken, token_id)
    if token is None:
        raise OpError("令牌不存在", 404)
    if token.revoked_at is None:
        token.revoked_at = utcnow()
        audit.record(
            db,
            action="撤销 API 令牌",
            category="token",
            detail=f"「{token.name}」({token.prefix})",
            commit=False,
        )
        _commit(db)


# Agent 令牌 last_used_at 仅用于后台展示，按时间窗口节流写库（与登录会话 last_seen_at 保持一致的 5 分钟窗口）
AGENT_TOKEN_TOUCH_INTERVAL_SECONDS = 300


def verify_api_token(db: Session, raw_token: str) -> models.APIToken | None:
    """校验 Agent API 令牌。

    last_used_at 只用于展示，不必每个请求都精确更新：距上次记录不足 5 分钟时只读不写，
    避免外部 Agent 高频轮询时每个请求都产生一次 UPDATE + commit（SQLite 单写者锁、MySQL 行锁与 binlog 写放大）。
    """
    if not raw_token:
        return None
    token = db.scalar(select(models.APIToken).where(models.APIToken.token_hash == _token_hash(raw_token)))
    if token is None or token.revoked_at is not None:
        return None
    now = utcnow()
    last = token.last_used_at
    if last is None or (now - last).total_seconds() >= AGENT_TOKEN_TOUCH_INTERVAL_SECONDS:
        token.last_used_at = now
        _commit(db)
    return token


# ---------------------------------------------------------------------------
# 外部 Agent API 视图
# ---------------------------------------------------------------------------


def agent_task_out(task: models.Task, base_url: str = "") -> schemas.AgentTaskOut:
    req = task.requirement
    return schemas.AgentTaskOut(
        id=task.id,
        title=task.title,
        status=task.status,
        priority=task.priority,
        project=ser.project_brief(task.project),
        requirement=ser.entity_ref(req),
        requirement_description=req.description if req else "",
        requirement_acceptance_criteria=req.acceptance_criteria if req else "",
        description=task.description,
        acceptance_criteria=task.acceptance_criteria,
        estimate_hours=task.estimate_hours,
        consumed_hours=task.consumed_hours,
        due_date=task.due_date,
        tags=list(task.tags or []),
        assignee=ser.user_out(task.assignee),
        claim_url=f"{base_url}/api/agent/tasks/{task.id}/claim",
        complete_url=f"{base_url}/api/agent/tasks/{task.id}/complete",
    )
