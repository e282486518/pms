"""管理员审计日志：记录登录、业务操作、管理员操作与兜底请求，供「操作日志」页面查询。

- 业务操作通过 `ops.log_activity` 自动写入（UI / REST / AI 工具 / 外部 Agent 共用）；
- 登录、账号、AI 设置、令牌、上传等非活动类操作显式调用 `record`；
- 中间件对未被上述路径覆盖的写请求做兜底记录，保证「每个操作」都有日志；
- 请求元数据（方法 / 路径 / IP / request_id / 操作人）通过 ContextVar 传递。
"""

from __future__ import annotations

import logging
import re
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from .. import models, schemas
from ..constants import AUDIT_CATEGORIES
from ..utils import utcnow
from . import tx

logger = logging.getLogger("pms.audit")

MUTATING_METHODS = {"POST", "PUT", "PATCH", "DELETE"}


@dataclass
class RequestAudit:
    request_id: str = ""
    method: str = ""
    path: str = ""
    ip: str = ""
    user_id: int | None = None
    user_name: str = ""
    recorded: bool = False


current_request_var: ContextVar[RequestAudit | None] = ContextVar("audit_request", default=None)


def set_request_context(ctx: RequestAudit | None):
    return current_request_var.set(ctx)


def reset_request_context(token) -> None:
    current_request_var.reset(token)


def get_request_context() -> RequestAudit | None:
    return current_request_var.get()


def _clip(value: Any, limit: int) -> str:
    text = "" if value is None else str(value)
    text = text.replace("\r", " ").replace("\n", " ").strip()
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _resolve_actor(db: Session, user_id: int | None, user_name: str) -> tuple[int | None, str]:
    ctx = current_request_var.get()
    if user_id is None and ctx is not None and ctx.user_id is not None:
        user_id = ctx.user_id
        user_name = user_name or ctx.user_name
    if user_id is not None and not user_name:
        user = db.get(models.User, user_id)
        user_name = user.name if user is not None else ""
    return user_id, user_name


def record(
    db: Session,
    *,
    action: str,
    category: str = "other",
    detail: str = "",
    entity_type: str = "",
    entity_id: int = 0,
    user_id: int | None = None,
    user_name: str = "",
    actor: models.User | None = None,
    commit: bool = True,
) -> models.AuditLog:
    """写入一条操作日志。`commit=False` 时只加入当前会话，由调用方统一提交。"""
    if actor is not None:
        user_id, user_name = actor.id, actor.name
    ctx = current_request_var.get()
    resolved_id, resolved_name = _resolve_actor(db, user_id, user_name)
    if ctx is not None:
        ctx.recorded = True
    entry = models.AuditLog(
        created_at=utcnow(),
        user_id=resolved_id,
        user_name=_clip(resolved_name, 80),
        category=category if category in AUDIT_CATEGORIES else "other",
        action=_clip(action, 120) or "操作",
        detail=_clip(detail, 500),
        entity_type=_clip(entity_type, 20),
        entity_id=int(entity_id or 0),
        method=(ctx.method if ctx else "")[:10],
        path=_clip(ctx.path if ctx else "", 200),
        status_code=0,
        ip=(ctx.ip if ctx else "")[:64],
        request_id=(ctx.request_id if ctx else "")[:40],
    )
    db.add(entry)
    if commit:
        tx.commit(db)
    logger.info(
        "操作审计 user=%s(%s) action=%s category=%s method=%s path=%s ip=%s detail=%s",
        resolved_name or "-",
        resolved_id if resolved_id is not None else "-",
        entry.action,
        entry.category,
        entry.method or "-",
        entry.path or "-",
        entry.ip or "-",
        entry.detail or "-",
    )
    return entry


# 方法与路径 →（分类，中文动作）映射；未命中的写请求在中间件兜底记录
_ROUTE_ACTIONS: list[tuple[str, re.Pattern[str], str, str]] = [
    ("POST", re.compile(r"^/api/auth/login$"), "auth", "登录"),
    ("POST", re.compile(r"^/api/auth/logout$"), "auth", "退出登录"),
    ("PATCH", re.compile(r"^/api/auth/me$"), "auth", "修改个人资料"),
    ("POST", re.compile(r"^/api/users$"), "user", "添加成员"),
    ("PATCH", re.compile(r"^/api/users/\d+$"), "user", "编辑成员"),
    ("DELETE", re.compile(r"^/api/users/\d+$"), "user", "删除成员"),
    ("POST", re.compile(r"^/api/projects$"), "project", "创建项目"),
    ("PATCH", re.compile(r"^/api/projects/\d+$"), "project", "更新项目"),
    ("DELETE", re.compile(r"^/api/projects/\d+$"), "project", "删除项目"),
    ("POST", re.compile(r"^/api/projects/\d+/comments$"), "comment", "发表项目评论"),
    ("POST", re.compile(r"^/api/requirements$"), "requirement", "创建需求"),
    ("PATCH", re.compile(r"^/api/requirements/\d+$"), "requirement", "更新需求"),
    ("DELETE", re.compile(r"^/api/requirements/\d+$"), "requirement", "删除需求"),
    ("POST", re.compile(r"^/api/requirements/\d+/comments$"), "comment", "发表需求评论"),
    ("POST", re.compile(r"^/api/tasks$"), "task", "创建任务"),
    ("PATCH", re.compile(r"^/api/tasks/\d+$"), "task", "更新任务"),
    ("DELETE", re.compile(r"^/api/tasks/\d+$"), "task", "删除任务"),
    ("POST", re.compile(r"^/api/tasks/\d+/comments$"), "comment", "发表任务评论"),
    ("POST", re.compile(r"^/api/bugs$"), "bug", "创建 BUG"),
    ("PATCH", re.compile(r"^/api/bugs/\d+$"), "bug", "更新 BUG"),
    ("DELETE", re.compile(r"^/api/bugs/\d+$"), "bug", "删除 BUG"),
    ("POST", re.compile(r"^/api/bugs/\d+/comments$"), "comment", "发表 BUG 评论"),
    ("POST", re.compile(r"^/api/ai/chat$"), "ai", "AI 对话"),
    ("POST", re.compile(r"^/api/ai/sessions$"), "ai", "新建 AI 会话"),
    ("PATCH", re.compile(r"^/api/ai/sessions/\d+$"), "ai", "重命名 AI 会话"),
    ("DELETE", re.compile(r"^/api/ai/sessions/\d+$"), "ai", "删除 AI 会话"),
    ("POST", re.compile(r"^/api/ai/approvals/[^/]+/approve$"), "ai", "确认执行 AI 操作"),
    ("POST", re.compile(r"^/api/ai/approvals/[^/]+/reject$"), "ai", "取消 AI 待审批操作"),
    ("PUT", re.compile(r"^/api/ai/settings$"), "ai", "保存模型设置"),
    ("POST", re.compile(r"^/api/ai/settings/test$"), "ai", "测试模型连接"),
    ("POST", re.compile(r"^/api/ai/tokens$"), "token", "创建 API 令牌"),
    ("DELETE", re.compile(r"^/api/ai/tokens/\d+$"), "token", "撤销 API 令牌"),
    ("POST", re.compile(r"^/api/uploads/image$"), "upload", "上传图片"),
    ("POST", re.compile(r"^/api/attachments$"), "attachment", "上传附件"),
    ("DELETE", re.compile(r"^/api/attachments/\d+$"), "attachment", "删除附件"),
    ("POST", re.compile(r"^/api/agent/tasks/\d+/claim$"), "agent", "认领任务（外部 Agent）"),
    ("POST", re.compile(r"^/api/agent/tasks/\d+/complete$"), "agent", "提交完成说明（外部 Agent）"),
    ("POST", re.compile(r"^/api/agent/tasks/\d+/comment$"), "agent", "追加任务评论（外部 Agent）"),
]


def route_action(method: str, path: str) -> tuple[str, str]:
    upper = (method or "").upper()
    for m, pattern, category, action in _ROUTE_ACTIONS:
        if m == upper and pattern.match(path or ""):
            return category, action
    return "other", f"{upper} {path}".strip()


# 标记通知已读属于个人高频操作，不写入操作审计日志（避免污染审计记录）
_IGNORED_PATTERNS = [
    ("POST", re.compile(r"^/api/notifications/\d+/read$")),
    ("POST", re.compile(r"^/api/notifications/read-all$")),
]


def is_ignored(method: str, path: str) -> bool:
    upper = (method or "").upper()
    return any(m == upper and pattern.match(path or "") for m, pattern in _IGNORED_PATTERNS)


def mark_recorded() -> None:
    """标记当前请求已显式记录审计（用于抑制中间件兜底日志）。"""
    ctx = current_request_var.get()
    if ctx is not None:
        ctx.recorded = True


def record_fallback(ctx: RequestAudit, *, action: str, category: str, detail: str, status_code: int) -> None:
    """中间件兜底写入：当写请求未命中任何显式审计入口时记录一条通用操作日志。"""
    from ..database import SessionLocal

    db = SessionLocal()
    try:
        entry = models.AuditLog(
            created_at=utcnow(),
            user_id=ctx.user_id,
            user_name=_clip(ctx.user_name, 80),
            category=category if category in AUDIT_CATEGORIES else "other",
            action=_clip(action, 120) or "操作",
            detail=_clip(detail, 500),
            entity_type="",
            entity_id=0,
            method=_clip(ctx.method, 10),
            path=_clip(ctx.path, 200),
            status_code=int(status_code or 0),
            ip=_clip(ctx.ip, 64),
            request_id=_clip(ctx.request_id, 40),
        )
        db.add(entry)
        db.commit()
        ctx.recorded = True
        logger.info(
            "操作审计 user=%s action=%s category=%s method=%s path=%s status=%s ip=%s detail=%s",
            ctx.user_name or "-",
            entry.action,
            entry.category,
            entry.method or "-",
            entry.path or "-",
            status_code,
            entry.ip or "-",
            entry.detail or "-",
        )
    except Exception:
        logger.exception("写入兜底操作日志失败 path=%s request_id=%s", ctx.path, ctx.request_id)
        db.rollback()
    finally:
        db.close()


def list_logs(
    db: Session,
    *,
    q: str | None = None,
    category: str | None = None,
    user_id: int | None = None,
    limit: int = 20,
    offset: int = 0,
) -> tuple[list[models.AuditLog], int]:
    stmt = select(models.AuditLog)
    count_stmt = select(func.count(models.AuditLog.id))
    conditions: list[Any] = []
    if category:
        conditions.append(models.AuditLog.category == category)
    if user_id:
        conditions.append(models.AuditLog.user_id == user_id)
    if q and q.strip():
        kw = f"%{q.strip()}%"
        conditions.append(
            or_(
                models.AuditLog.user_name.like(kw),
                models.AuditLog.action.like(kw),
                models.AuditLog.detail.like(kw),
                models.AuditLog.path.like(kw),
            )
        )
    for cond in conditions:
        stmt = stmt.where(cond)
        count_stmt = count_stmt.where(cond)
    total = int(db.scalar(count_stmt) or 0)
    stmt = stmt.order_by(models.AuditLog.created_at.desc(), models.AuditLog.id.desc()).limit(max(1, min(limit, 100))).offset(max(0, offset))
    return list(db.scalars(stmt).all()), total
