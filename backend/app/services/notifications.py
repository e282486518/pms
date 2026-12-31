"""站内通知：评论 @ 提及、实体负责人评论提醒。"""

from __future__ import annotations

import re

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session, joinedload

from .. import models
from ..constants import ENTITY_LABELS
from ..utils import utcnow
from . import tx

MENTION_MAX = 10


def _entity_link(entity_type: str, entity_id: int) -> str:
    if entity_type == "project":
        return f"/projects/{entity_id}"
    if entity_type == "requirement":
        return f"/requirements?open={entity_id}"
    if entity_type == "task":
        return f"/tasks?open={entity_id}"
    if entity_type == "bug":
        return f"/bugs?open={entity_id}"
    return "/"


def extract_mentions(db: Session, content: str) -> list[models.User]:
    """从评论内容中解析 @姓名：按已知成员姓名最长优先匹配，支持中文姓名后紧跟正文。"""
    if not content or "@" not in content:
        return []
    users = [
        user
        for user in db.scalars(select(models.User).where(models.User.is_ai.is_(False))).all()
        if (user.name or "").strip()
    ]
    if not users:
        return []
    by_name: dict[str, models.User] = {}
    for user in sorted(users, key=lambda u: len(u.name or ""), reverse=True):
        by_name.setdefault(user.name.strip(), user)
    pattern = re.compile("@(" + "|".join(re.escape(name) for name in by_name) + ")")
    mentioned: list[models.User] = []
    seen: set[int] = set()
    for match in pattern.finditer(content):
        user = by_name.get(match.group(1))
        if user is not None and user.id not in seen:
            seen.add(user.id)
            mentioned.append(user)
            if len(mentioned) >= MENTION_MAX:
                break
    return mentioned


def _responsible_user_id(entity_type: str, entity) -> int | None:
    if entity_type == "project":
        return getattr(entity, "owner_id", None)
    if entity_type in ("requirement", "task"):
        return getattr(entity, "assignee_id", None)
    if entity_type == "bug":
        return getattr(entity, "assignee_id", None) or getattr(entity, "reporter_id", None)
    return None


def create(
    db: Session,
    *,
    user_id: int,
    actor_id: int | None = None,
    type: str = "notice",
    title: str,
    content: str = "",
    link: str = "",
    entity_type: str = "",
    entity_id: int = 0,
    commit: bool = False,
) -> models.Notification:
    entry = models.Notification(
        user_id=user_id,
        actor_id=actor_id,
        type=(type or "notice")[:20],
        title=(title or "通知")[:120],
        content=(content or "")[:500],
        link=(link or "")[:200],
        entity_type=(entity_type or "")[:20],
        entity_id=int(entity_id or 0),
        is_read=False,
        created_at=utcnow(),
    )
    db.add(entry)
    if commit:
        tx.commit(db)
    return entry


def notify_comment(
    db: Session,
    *,
    entity_type: str,
    entity_id: int,
    entity,
    commenter: models.User | None,
    content: str,
    commit: bool = False,
) -> list[models.Notification]:
    """评论后生成站内通知：@ 提及优先，其次提醒实体负责人（去重、不通知自己与 AI 成员）。"""
    actor_id = commenter.id if commenter is not None else None
    actor_name = commenter.name if commenter is not None else "有人"
    label = ENTITY_LABELS.get(entity_type, entity_type)
    title_text = (getattr(entity, "title", None) or getattr(entity, "name", "") or f"#{entity_id}")[:60]
    link = _entity_link(entity_type, entity_id)
    preview = " ".join((content or "").split())[:160]
    created: list[models.Notification] = []
    notified_ids: set[int] = set()

    for user in extract_mentions(db, content):
        if user.id == actor_id:
            continue
        created.append(
            create(
                db,
                user_id=user.id,
                actor_id=actor_id,
                type="mention",
                title=f"{actor_name} 在{label}「{title_text}」中提到了你",
                content=preview,
                link=link,
                entity_type=entity_type,
                entity_id=entity_id,
            )
        )
        notified_ids.add(user.id)

    responsible_id = _responsible_user_id(entity_type, entity)
    if responsible_id and responsible_id != actor_id and responsible_id not in notified_ids:
        responsible = db.get(models.User, responsible_id)
        if responsible is not None and not responsible.is_ai:
            created.append(
                create(
                    db,
                    user_id=responsible.id,
                    actor_id=actor_id,
                    type="comment",
                    title=f"{actor_name} 评论了{label}「{title_text}」",
                    content=preview,
                    link=link,
                    entity_type=entity_type,
                    entity_id=entity_id,
                )
            )
    if commit and created:
        tx.commit(db)
    return created


def unread_count(db: Session, user_id: int) -> int:
    return int(
        db.scalar(
            select(func.count(models.Notification.id)).where(
                models.Notification.user_id == user_id,
                models.Notification.is_read.is_(False),
            )
        )
        or 0
    )


def list_for_user(
    db: Session,
    user_id: int,
    *,
    unread_only: bool = False,
    limit: int = 30,
) -> tuple[list[models.Notification], int]:
    conditions = [models.Notification.user_id == user_id]
    if unread_only:
        conditions.append(models.Notification.is_read.is_(False))
    total = int(db.scalar(select(func.count(models.Notification.id)).where(*conditions)) or 0)
    rows = db.scalars(
        select(models.Notification)
        .options(joinedload(models.Notification.actor))
        .where(*conditions)
        .order_by(models.Notification.created_at.desc(), models.Notification.id.desc())
        .limit(max(1, min(limit, 100)))
    ).unique().all()
    return list(rows), total


def mark_read(db: Session, user_id: int, notification_id: int) -> models.Notification | None:
    notification = db.scalars(
        select(models.Notification)
        .options(joinedload(models.Notification.actor))
        .where(models.Notification.id == notification_id, models.Notification.user_id == user_id)
    ).first()
    if notification is None:
        return None
    if not notification.is_read:
        notification.is_read = True
        tx.commit(db)
    return notification


def mark_all_read(db: Session, user_id: int) -> int:
    result = db.execute(
        update(models.Notification)
        .where(models.Notification.user_id == user_id, models.Notification.is_read.is_(False))
        .values(is_read=True)
    )
    tx.commit(db)
    return int(result.rowcount or 0)
