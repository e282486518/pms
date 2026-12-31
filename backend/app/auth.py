"""登录会话、请求上下文与权限依赖。

- 登录成功后签发随机 Bearer Token，服务端仅保存 SHA-256 哈希（user_sessions）。
- AuthContextMiddleware 为每个 /api 请求解析令牌（单次会话 + 单次联表查询），把用户 ID 与用户对象写入
  request.state 与 ContextVar；require_user 直接复用已解析的用户，不再重复查库。
- 中间件同时负责请求日志、未处理异常日志与统一响应头 X-Request-ID。
- require_user：任意已登录成员；require_admin：仅管理员（is_admin=1）。
"""

from __future__ import annotations

import logging
import secrets
import time
import uuid
from contextvars import ContextVar
from datetime import timedelta
from hashlib import sha256

from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session
from starlette.types import ASGIApp, Receive, Scope, Send

from . import models
from .database import SessionLocal, get_db  # noqa: F401  get_db 供路由层导入
from .services import audit
from .utils import utcnow

logger = logging.getLogger("pms.request")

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
    """一次联表查询完成令牌 → 会话 + 用户解析。"""
    if not raw_token:
        return None
    row = db.execute(
        select(models.UserSession, models.User)
        .join(models.User, models.User.id == models.UserSession.user_id)
        .where(models.UserSession.token_hash == hash_token(raw_token))
    ).first()
    if row is None:
        return None
    session, user = row
    if session.expires_at <= utcnow() or user is None or user.is_ai:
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
        method = scope.get("method", "GET")
        is_api = path.startswith("/api/")
        request_id = uuid.uuid4().hex[:12]
        client = scope.get("client")
        ip = (client[0] if client else "") or ""

        state = scope.setdefault("state", {})
        state["auth_user_id"] = None
        state["auth_session_id"] = None
        state["auth_token"] = ""
        state["auth_user"] = None

        # 免登录解析的路径：非 /api、Agent API（X-API-Key 自行鉴权）、健康检查、登录
        skip_auth = (
            not is_api
            or path.startswith("/api/agent/")
            or path in ("/api/health", "/api/auth/login")
        )

        raw = ""
        resolved_user: models.User | None = None
        session_id: int | None = None
        if not skip_auth:
            for key, value in scope.get("headers", []):
                if key == b"authorization":
                    text = value.decode("latin-1")
                    if text.lower().startswith("bearer "):
                        raw = text[7:].strip()
                    break

            if raw:
                db = SessionLocal()
                try:
                    found = find_session(db, raw)
                    if found is not None:
                        session, user = found
                        resolved_user = user
                        session_id = session.id
                        now = utcnow()
                        if (now - session.last_seen_at).total_seconds() > TOUCH_INTERVAL_SECONDS:
                            session.last_seen_at = now
                            db.commit()
                except Exception:
                    db.rollback()
                    logger.exception("解析登录会话失败 path=%s request_id=%s", path, request_id)
                finally:
                    db.close()

        user_id = resolved_user.id if resolved_user is not None else None
        state["auth_user_id"] = user_id
        state["auth_session_id"] = session_id
        state["auth_token"] = raw
        state["auth_user"] = resolved_user

        audit_ctx = (
            audit.RequestAudit(
                request_id=request_id,
                method=method,
                path=path,
                ip=ip,
                user_id=user_id,
                user_name=resolved_user.name if resolved_user is not None else "",
            )
            if is_api
            else None
        )
        audit_token = audit.set_request_context(audit_ctx)
        user_token = current_user_id_var.set(user_id)

        status_code = 500
        started = time.perf_counter()

        async def send_wrapper(message):
            nonlocal status_code
            if message["type"] == "http.response.start":
                status_code = int(message.get("status", 200))
                headers = list(message.get("headers") or [])
                headers.append((b"x-request-id", request_id.encode("ascii")))
                message = {**message, "headers": headers}
            await send(message)

        try:
            await self.app(scope, receive, send_wrapper)
        except Exception:
            logger.exception("请求处理异常 %s %s request_id=%s ip=%s", method, path, request_id, ip or "-")
            raise
        finally:
            if is_api:
                duration_ms = int((time.perf_counter() - started) * 1000)
                log = logger.info if status_code < 500 else logger.error
                log(
                    "%s %s -> %s %dms user=%s ip=%s request_id=%s",
                    method,
                    path,
                    status_code,
                    duration_ms,
                    user_id if user_id is not None else "-",
                    ip or "-",
                    request_id,
                )
                if (
                    audit_ctx is not None
                    and method in audit.MUTATING_METHODS
                    and not audit_ctx.recorded
                    and not audit.is_ignored(method, path)
                ):
                    category, action = audit.route_action(method, path)
                    detail = f"{method} {path} · HTTP {status_code}"
                    audit.record_fallback(
                        audit_ctx,
                        action=action,
                        category=category,
                        detail=detail,
                        status_code=status_code,
                    )
            current_user_id_var.reset(user_token)
            audit.reset_request_context(audit_token)


def require_user(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
) -> models.User:
    """复用中间件解析出的用户对象；仅在缺少上下文时回退查库，避免每请求重复查询。"""
    user = getattr(request.state, "auth_user", None)
    if user is not None:
        return user

    uid = getattr(request.state, "auth_user_id", None)
    if uid is not None:
        db = SessionLocal()
        try:
            fallback = db.get(models.User, uid)
            if fallback is not None and not fallback.is_ai:
                return fallback
        finally:
            db.close()

    if credentials is not None and credentials.credentials:
        db = SessionLocal()
        try:
            found = find_session(db, credentials.credentials)
            if found is not None:
                return found[1]
        finally:
            db.close()

    raise HTTPException(status_code=401, detail="请先登录后再操作。", headers={"WWW-Authenticate": "Bearer"})


def require_admin(user: models.User = Depends(require_user)) -> models.User:
    if not user.is_admin:
        raise HTTPException(status_code=403, detail="无权访问：该功能仅管理员可用。")
    return user
