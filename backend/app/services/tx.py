"""AI 工具层的事务与只读守卫。

- read_only(db)：把会话标记为只读，ORM 层 before_flush 拦截任何写入，退出时回滚。
- transaction(db)：单工具事务边界，配合 ops 层的延迟提交（defer_commit）实现整体提交 / 回滚。
- commit(db)：延迟提交模式下只 flush，否则正常 commit。
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy import event
from sqlalchemy.orm import Session


class ReadOnlyViolation(RuntimeError):
    """在只读会话中尝试写入时抛出。"""


@event.listens_for(Session, "before_flush")
def _guard_read_only(session: Session, _flush_context, _instances) -> None:
    if session.info.get("read_only") and (session.new or session.dirty or session.deleted):
        raise ReadOnlyViolation("只读会话中禁止写入数据")


@contextmanager
def read_only(db: Session) -> Iterator[None]:
    """在只读会话中执行读操作；任何 ORM 写入都会被拦截，退出时丢弃未提交状态。"""
    previous = db.info.get("read_only", False)
    db.info["read_only"] = True
    try:
        yield
    finally:
        db.info["read_only"] = previous
        db.rollback()


@contextmanager
def transaction(db: Session) -> Iterator[None]:
    """单工具事务：最外层正常退出提交，异常回滚；支持嵌套（仅最外层提交 / 回滚）。"""
    depth = int(db.info.get("_tx_depth", 0))
    db.info["_tx_depth"] = depth + 1
    if depth == 0:
        db.info["defer_commit"] = True
    try:
        yield
    except Exception:
        if depth == 0:
            db.info.pop("defer_commit", None)
            db.rollback()
        raise
    else:
        if depth == 0:
            db.info.pop("defer_commit", None)
            try:
                db.commit()
            except Exception:
                db.rollback()
                raise
    finally:
        db.info["_tx_depth"] = depth


def commit(db: Session) -> None:
    """延迟提交模式下只 flush，由外层 transaction 统一提交。"""
    if db.info.get("defer_commit"):
        db.flush()
    else:
        db.commit()
