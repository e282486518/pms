"""路由层共享工具：为项目 / 需求 / 任务 / BUG 注册一致的评论接口，避免重复实现。"""

from __future__ import annotations

from collections.abc import Callable

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from .. import schemas
from ..database import get_db
from ..services import ops, serializers as ser


def register_comment_routes(
    router: APIRouter,
    *,
    entity_type: str,
    id_param: str,
    label: str,
    loader: Callable[[Session, int], object],
) -> None:
    """为资源路由注册 GET/POST /{id}/comments 两个接口。"""

    def _entity_id(request: Request) -> int:
        try:
            return int(request.path_params[id_param])
        except (KeyError, TypeError, ValueError):
            raise ops.OpError(f"{label}编号无效", 422)

    @router.get(
        f"/{{{id_param}}}/comments",
        response_model=list[schemas.CommentOut],
        summary=f"{label}评论列表",
        name=f"list_{entity_type}_comments",
    )
    def list_comments(request: Request, db: Session = Depends(get_db)):
        entity_id = _entity_id(request)
        loader(db, entity_id)
        return [ser.comment_out(c) for c in ops.get_comments(db, entity_type, entity_id)]

    @router.post(
        f"/{{{id_param}}}/comments",
        response_model=schemas.CommentOut,
        status_code=201,
        summary=f"发表{label}评论",
        name=f"add_{entity_type}_comment",
    )
    def add_entity_comment(request: Request, payload: schemas.CommentCreate, db: Session = Depends(get_db)):
        entity_id = _entity_id(request)
        loader(db, entity_id)
        user_id = payload.user_id or ops.get_current_user(db).id
        return ser.comment_out(ops.add_comment(db, entity_type, entity_id, payload.content, user_id=user_id))
