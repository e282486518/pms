"""AI 工具人工审批的待处理动作管理。

不新增数据库表：待审批动作持久化在 ai_sessions.context["pending_approvals"] 中，
键为随机 approval_id，值为 {tool, args, preview, created_at}，默认 30 分钟过期。
"""

from __future__ import annotations

import secrets
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import models
from ..utils import utcnow

CONTEXT_KEY = "pending_approvals"
APPROVAL_TTL_SECONDS = 1800


def _expired(entry: dict[str, Any], now: datetime) -> bool:
    created_raw = entry.get("created_at")
    if not created_raw:
        return True
    try:
        created = datetime.fromisoformat(str(created_raw))
    except ValueError:
        return True
    return now - created > timedelta(seconds=APPROVAL_TTL_SECONDS)


def _cleanup(pending: dict[str, Any], now: datetime) -> dict[str, Any]:
    return {key: value for key, value in pending.items() if isinstance(value, dict) and not _expired(value, now)}


def preserve_pending(context: dict[str, Any] | None) -> dict[str, Any]:
    """返回仅保留待审批动作的上下文，用于模型模式切换或向导重置。"""
    pending = (context or {}).get(CONTEXT_KEY)
    if isinstance(pending, dict) and pending:
        return {CONTEXT_KEY: dict(pending)}
    return {}


def merge_flow_context(session: models.AISession, data: dict[str, Any] | None) -> None:
    """用新的向导状态替换上下文，同时保留待审批动作。"""
    merged = dict(data or {})
    pending = (session.context or {}).get(CONTEXT_KEY)
    if isinstance(pending, dict) and pending:
        merged[CONTEXT_KEY] = dict(pending)
    session.context = merged


def register_pending(
    db: Session,
    session: models.AISession,
    tool: str,
    args: dict[str, Any],
    preview: str,
) -> str:
    """登记一个待审批动作并立即持久化，返回 approval_id。"""
    now = utcnow()
    context = dict(session.context or {})
    pending = _cleanup(dict(context.get(CONTEXT_KEY) or {}), now)
    approval_id = "apr_" + secrets.token_urlsafe(12)
    pending[approval_id] = {
        "tool": tool,
        "args": args or {},
        "preview": preview,
        "created_at": now.isoformat(),
    }
    context[CONTEXT_KEY] = pending
    session.context = context
    db.commit()
    return approval_id


def pop_pending(db: Session, session: models.AISession, approval_id: str) -> dict[str, Any] | None:
    """取出并移除待审批动作；不存在或已过期返回 None。"""
    now = utcnow()
    context = dict(session.context or {})
    pending = dict(context.get(CONTEXT_KEY) or {})
    entry = pending.pop(approval_id, None)
    cleaned = _cleanup(pending, now)
    if cleaned:
        context[CONTEXT_KEY] = cleaned
    else:
        context.pop(CONTEXT_KEY, None)
    session.context = context
    db.commit()
    if not isinstance(entry, dict) or _expired(entry, now):
        return None
    return entry


def find_trace_message(db: Session, session_id: int, approval_id: str) -> tuple[int, list[Any]] | None:
    """只查询消息 ID 与 tool_trace（不加载正文 / 思考内容等大字段）定位审批所在消息。"""
    rows = db.execute(
        select(models.AIMessage.id, models.AIMessage.tool_trace)
        .where(models.AIMessage.session_id == session_id)
        .order_by(models.AIMessage.id.desc())
    ).all()
    for message_id, traces in rows:
        for trace in traces or []:
            if isinstance(trace, dict) and trace.get("approval_id") == approval_id:
                return int(message_id), list(traces or [])
    return None


def update_trace(
    db: Session,
    session: models.AISession,
    approval_id: str,
    *,
    status: str,
    summary: str,
    link: str | None = None,
) -> None:
    """把审批结果写回消息的工具时间线，便于刷新后回看。"""
    found = find_trace_message(db, session.id, approval_id)
    if found is None:
        return
    message_id, existing_traces = found
    traces: list[Any] = []
    for trace in existing_traces:
        item = dict(trace) if isinstance(trace, dict) else trace
        if isinstance(item, dict) and item.get("approval_id") == approval_id:
            item["status"] = status
            item["summary"] = summary
            if link is not None:
                item["link"] = link
        traces.append(item)
    message = db.get(models.AIMessage, message_id)
    if message is None:
        return
    message.tool_trace = traces
    db.commit()
