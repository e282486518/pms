import logging
import re

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import auth, models, schemas
from ..database import get_db
from ..services import accounts, audit, serializers as ser
from ..services.ops import OpError

logger = logging.getLogger("pms.auth")

router = APIRouter(prefix="/api/auth", tags=["登录与账号"])


@router.post("/login", response_model=schemas.LoginResponse, summary="手机号 + 密码登录", description="登录成功返回 Bearer Token；后续请求在 Authorization 头携带 `Bearer <token>`。系统不开放自助注册，账号由管理员在成员管理中创建。")
def login(payload: schemas.LoginRequest, db: Session = Depends(get_db)):
    phone = re.sub(r"[\s\-]", "", payload.phone.strip())
    user = db.scalar(select(models.User).where(models.User.phone == phone, models.User.is_ai.is_(False)))
    if user is None or not user.password or user.password != payload.password:
        logger.warning("登录失败 phone=%s", phone)
        audit.record(
            db,
            action="登录失败",
            category="auth",
            detail=f"手机号 {phone}：手机号或密码错误",
            user_name=phone,
        )
        raise OpError("手机号或密码错误", 401)
    raw_token = auth.create_session(db, user)
    logger.info("登录成功 user=%s(%s)", user.name, user.id)
    audit.record(
        db,
        action="登录",
        category="auth",
        detail=f"手机号 {phone}",
        actor=user,
    )
    return schemas.LoginResponse(token=raw_token, user=ser.user_out(user))


@router.post("/logout", status_code=204, summary="退出登录", description="注销当前登录会话，旧 Token 立即失效。")
def logout(request: Request, _user: models.User = Depends(auth.require_user), db: Session = Depends(get_db)):
    session_id = getattr(request.state, "auth_session_id", None)
    if session_id is not None:
        session = db.get(models.UserSession, session_id)
        if session is not None:
            db.delete(session)
            db.commit()
    audit.record(
        db,
        action="退出登录",
        category="auth",
        detail=f"「{_user.name}」",
        actor=_user,
    )
    return Response(status_code=204)


@router.get("/me", response_model=schemas.UserOut, summary="当前登录成员信息")
def me(user: models.User = Depends(auth.require_user)):
    return ser.user_out(user)


@router.patch("/me", response_model=schemas.UserOut, summary="修改个人资料", description="当前登录成员可修改自己的姓名、手机号与密码（password 留空表示不修改）。")
def update_me(payload: schemas.ProfileUpdate, user: models.User = Depends(auth.require_user), db: Session = Depends(get_db)):
    # require_user 复用中间件解析出的用户对象，这里取当前会话中的实例再修改
    attached = db.get(models.User, user.id)
    if attached is None:
        raise OpError("登录状态已失效，请重新登录。", 401)
    updated = accounts.update_profile(db, attached, payload.model_dump(exclude_unset=True))
    return ser.user_out(updated)
