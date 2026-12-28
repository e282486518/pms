"""登录会话、请求上下文与权限依赖。

- 登录成功后签发随机 Bearer Token，服务端仅保存 SHA-256 哈希（user_sessions）。
- AuthContextMiddleware 为每个 /api 请求解析令牌，把用户 ID 写入 request.state 与 ContextVar；
  业务层 ops.get_current_user() 因此总能拿到「当前登录成员」，AI 工具与本地向导也自动以该成员身份执行。
- require_user：任意已登录成员；require_admin：仅管理员（is_admin=1）。
"""

from __future__ import annotations

import secrets
from contextvars import ContextVar
from datetime import timedelta
from hashlib import sha256

from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session
from starlette.types import ASGIApp, Receive, Scope, Send

from . import models
from .database import SessionLocal, get_db
from .utils import utcnow

current_user_id_var: ContextVar[int | None] = ContextVar("current_user_id", default=None)

SESSION_TTL_DAYS = 30
TOUCH_INTERVAL_SECONDS = 300

bearer_scheme = HTTPBearer(
    auto_error=False,
    scheme_name="BearerAuth",
    description="登录接口返回的 token，填写时无需加 Bearer 前缀。",
)


def hash_token(raw: str) -> str:
    return sha256(raw.encode("utf-8")).hexdigest()


def create_session(db: Session, user: models.User) -> str:
    """为用户创建登录会话，返回仅此一次可见的原始令牌。"""
    raw = secrets.token_urlsafe(32)
    now = utcnow()
    # 顺手清理该用户已过期的会话
    for old in db.scalars(select(models.UserSession).where(models.UserSession.user_id == user.id, models.UserSession.expires_at <= now)).all():
        db.delete(old)
    session = models.UserSession(
        user_id=user.id,
        token_hash=hash_token(raw),
        created_at=now,
        last_seen_at=now,
        expires_at=now + timedelta(days=SESSION_TTL_DAYS),
    )
    db.add(session)
    db.commit()
    return raw


def find_session(db: Session, raw_token: str | None) -> tuple[models.UserSession, models.User] | None:
    if not raw_token:
        return None
    session = db.scalar(select(models.UserSession).where(models.UserSession.token_hash == hash_token(raw_token)))
    if session is None or session.expires_at <= utcnow():
        return None
    user = db.get(models.User, session.user_id)
    if user is None or user.is_ai:
        return None
    return session, user


def revoke_user_sessions(db: Session, user_id: int, keep_session_id: int | None = None) -> None:
    for session in db.scalars(select(models.UserSession).where(models.UserSession.user_id == user_id)).all():
        if keep_session_id is not None and session.id == keep_session_id:
            continue
        db.delete(session)


def _extract_bearer(request: Request) -> str:
    auth = request.headers.get("authorization") or ""
    if auth.lower().startswith("bearer "):
        return auth[7:].strip()
    return ""


class AuthContextMiddleware:
    """纯 ASGI 中间件：解析登录令牌并设置上下文（对 SSE 流式响应同样有效）。"""

    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        path = scope.get("path", "")
        state = scope.setdefault("state", {})
        state["auth_user_id"] = None
        state["auth_session_id"] = None
        state["auth_token"] = ""

        skip = (
            not path.startswith("/api/")
            or path.startswith("/api/agent/")
            or path in ("/api/health", "/api/auth/login")
        )
        if skip:
            await self.app(scope, receive, send)
            return

        raw = ""
        for key, value in scope.get("headers", []):
            if key == b"authorization":
                text = value.decode("latin-1")
                if text.lower().startswith("bearer "):
                    raw = text[7:].strip()
                break

        user_id: int | None = None
        session_id: int | None = None
        if raw:
            db = SessionLocal()
            try:
                found = find_session(db, raw)
                if found is not None:
                    session, user = found
                    user_id, session_id = user.id, session.id
                    now = utcnow()
                    if (now - session.last_seen_at).total_seconds() > TOUCH_INTERVAL_SECONDS:
                        session.last_seen_at = now
                        db.commit()
            except Exception:
                db.rollback()
            finally:
                db.close()

        state["auth_user_id"] = user_id
        state["auth_session_id"] = session_id
        state["auth_token"] = raw
        ctx_token = current_user_id_var.set(user_id)
        try:
            await self.app(scope, receive, send)
        finally:
            current_user_id_var.reset(ctx_token)


def require_user(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> models.User:
    uid = getattr(request.state, "auth_user_id", None)
    if uid is None and credentials is not None and credentials.credentials:
        found = find_session(db, credentials.credentials)
        if found is not None:
            uid = found[1].id
    if uid is None:
        raise HTTPException(status_code=401, detail="请先登录后再操作。", headers={"WWW-Authenticate": "Bearer"})
    user = db.get(models.User, uid)
    if user is None or user.is_ai:
        raise HTTPException(status_code=401, detail="登录状态已失效，请重新登录。", headers={"WWW-Authenticate": "Bearer"})
    return user


def require_admin(user: models.User = Depends(require_user)) -> models.User:
    if not user.is_admin:
        raise HTTPException(status_code=403, detail="无权访问：该功能仅管理员可用。")
    return user
