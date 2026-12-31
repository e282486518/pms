"""成员账号与个人资料操作：管理员维护成员，成员维护自己的信息。"""

from __future__ import annotations

import re
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import models
from ..auth import revoke_user_sessions
from ..constants import PROJECT_COLORS, ENTITY_LABELS  # noqa: F401
from . import audit
from .ops import OpError, get_current_user, log_activity

PHONE_RE = re.compile(r"^\+?\d{6,20}$")


def _clean_phone(db: Session, phone: Any, exclude_user_id: int | None = None) -> str:
    value = re.sub(r"[\s\-]", "", str(phone or "").strip())
    if not PHONE_RE.match(value):
        raise OpError("请输入有效的手机号（6-20 位数字）")
    stmt = select(models.User).where(models.User.phone == value)
    if exclude_user_id is not None:
        stmt = stmt.where(models.User.id != exclude_user_id)
    if db.scalar(stmt) is not None:
        raise OpError("该手机号已被其他成员使用")
    return value


def _clean_password(password: Any, required: bool) -> str | None:
    if password is None or str(password) == "":
        if required:
            raise OpError("密码不能为空")
        return None
    value = str(password)
    if len(value) < 4 or len(value) > 64:
        raise OpError("密码长度需为 4-64 位")
    return value


def _clean_name(name: Any) -> str:
    value = str(name or "").strip()
    if not value:
        raise OpError("姓名不能为空")
    if len(value) > 40:
        raise OpError("姓名不能超过 40 个字符")
    return value


def admin_count(db: Session) -> int:
    return int(db.scalar(select(func.count(models.User.id)).where(models.User.is_admin.is_(True), models.User.is_ai.is_(False))) or 0)


def human_count(db: Session) -> int:
    return int(db.scalar(select(func.count(models.User.id)).where(models.User.is_ai.is_(False))) or 0)


def create_user(
    db: Session,
    *,
    name: str,
    phone: str,
    password: str,
    role: str = "成员",
    color: str | None = None,
    is_admin: bool = False,
) -> models.User:
    clean_name = _clean_name(name)
    clean_phone = _clean_phone(db, phone)
    clean_password = _clean_password(password, required=True)
    auto_color = PROJECT_COLORS[human_count(db) % len(PROJECT_COLORS)]
    user = models.User(
        name=clean_name,
        phone=clean_phone,
        password=clean_password,
        role=(str(role or "").strip() or "成员")[:80],
        color=color or auto_color,
        is_admin=bool(is_admin),
        is_ai=False,
    )
    db.add(user)
    audit.record(
        db,
        action="添加成员",
        category="user",
        detail=f"「{user.name}」· 手机号 {user.phone} · {'管理员' if user.is_admin else '普通成员'}",
        commit=False,
    )
    db.commit()
    db.refresh(user)
    return user


def update_profile(db: Session, user: models.User, data: dict[str, Any]) -> models.User:
    """成员修改自己的姓名、手机号与密码。"""
    if user.is_ai:
        raise OpError("内置 AI 成员不支持修改资料")
    changes: list[str] = []
    if "name" in data and data["name"] is not None:
        user.name = _clean_name(data["name"])
        changes.append("姓名")
    if "phone" in data and data["phone"] is not None:
        user.phone = _clean_phone(db, data["phone"], exclude_user_id=user.id)
        changes.append("手机号")
    if "password" in data and data["password"] not in (None, ""):
        pw = _clean_password(data["password"], required=False)
        if pw:
            user.password = pw
            changes.append("密码")
    if changes:
        audit.record(
            db,
            action="修改个人资料",
            category="auth",
            detail=f"「{user.name}」· {'、'.join(changes)}",
            user_id=user.id,
            user_name=user.name,
            commit=False,
        )
    db.commit()
    db.refresh(user)
    return user


def update_user(db: Session, target: models.User, data: dict[str, Any], actor: models.User, current_session_id: int | None = None) -> models.User:
    """管理员修改成员信息、角色（管理员/普通成员）或重置密码。"""
    if target.is_ai:
        raise OpError("内置 AI 成员不支持编辑")
    changes: list[str] = []
    if "name" in data and data["name"] is not None:
        target.name = _clean_name(data["name"])
        changes.append("姓名")
    if "phone" in data and data["phone"] is not None:
        target.phone = _clean_phone(db, data["phone"], exclude_user_id=target.id)
        changes.append("手机号")
    if "password" in data and data["password"] not in (None, ""):
        pw = _clean_password(data["password"], required=False)
        if pw:
            target.password = pw
            changes.append("重置密码")
    if "role" in data and data["role"] is not None:
        target.role = (str(data["role"]).strip() or "成员")[:80]
        changes.append("职位")
    if "color" in data and data["color"]:
        target.color = str(data["color"])[:20]
        changes.append("头像颜色")
    if "is_admin" in data and data["is_admin"] is not None:
        new_flag = bool(data["is_admin"])
        if target.is_admin and not new_flag and admin_count(db) <= 1:
            raise OpError("至少需要保留一位管理员，请先设置另一位管理员")
        target.is_admin = new_flag
        changes.append("设为管理员" if new_flag else "取消管理员")
    if target.id != actor.id and ("password" in data or "phone" in data):
        # 管理员重置密码或修改手机号后，让该成员的其他登录会话失效
        keep = current_session_id if target.id == actor.id else None
        revoke_user_sessions(db, target.id, keep_session_id=keep)
    audit.record(
        db,
        action="编辑成员",
        category="user",
        detail=f"「{target.name}」· {'、'.join(changes) or '无变更'}",
        actor=actor,
        commit=False,
    )
    db.commit()
    db.refresh(target)
    return target


def delete_user(db: Session, target: models.User, actor: models.User) -> None:
    if target.is_ai:
        raise OpError("内置 AI 成员不能删除")
    if target.id == actor.id:
        raise OpError("不能删除当前登录的账号")
    if target.is_admin and admin_count(db) <= 1:
        raise OpError("至少需要保留一位管理员")
    audit.record(
        db,
        action="删除成员",
        category="user",
        detail=f"「{target.name}」· 手机号 {target.phone or '—'}",
        actor=actor,
        commit=False,
    )
    db.delete(target)
    db.commit()
