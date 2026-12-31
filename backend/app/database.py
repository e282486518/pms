from collections.abc import Generator
from pathlib import Path

from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from .config import settings


class Base(DeclarativeBase):
    pass


def _build_engine(url: str):
    kwargs: dict = {"future": True, "pool_pre_ping": True}
    if url.startswith("sqlite"):
        # 支持 sqlite:///相对路径 与 sqlite:///绝对路径
        if url.startswith("sqlite:///") and not url.startswith("sqlite:////"):
            raw_path = url[len("sqlite:///") :]
            if raw_path and raw_path != ":memory:":
                Path(raw_path).expanduser().resolve().parent.mkdir(parents=True, exist_ok=True)
        kwargs["connect_args"] = {"check_same_thread": False, "timeout": 15}
    else:
        # MySQL (mysql+pymysql://user:pass@host:3306/pms?charset=utf8mb4)
        kwargs.update({"pool_recycle": 3600, "pool_size": 10, "max_overflow": 20})
    return create_engine(url, **kwargs)


engine = _build_engine(settings.resolved_database_url)


if engine.dialect.name == "sqlite":

    @event.listens_for(engine, "connect")
    def _set_sqlite_pragma(dbapi_connection, _connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.close()


SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db() -> None:
    from sqlalchemy import inspect

    from . import models  # noqa: F401  确保模型已注册

    Base.metadata.create_all(bind=engine)
    insp = inspect(engine)
    # 为已有库补充新增列（create_all 不会修改已存在的表）
    if insp.has_table("ai_settings"):
        cols = {c["name"] for c in insp.get_columns("ai_settings")}
        if "reasoning_effort" not in cols:
            with engine.begin() as conn:
                conn.execute(text("ALTER TABLE ai_settings ADD COLUMN reasoning_effort VARCHAR(20) NOT NULL DEFAULT ''"))
    if insp.has_table("ai_messages"):
        cols = {c["name"] for c in insp.get_columns("ai_messages")}
        if "reasoning_content" not in cols:
            with engine.begin() as conn:
                if engine.dialect.name == "mysql":
                    conn.execute(text("ALTER TABLE ai_messages ADD COLUMN reasoning_content LONGTEXT NULL"))
                    conn.execute(text("UPDATE ai_messages SET reasoning_content = '' WHERE reasoning_content IS NULL"))
                else:
                    conn.execute(text("ALTER TABLE ai_messages ADD COLUMN reasoning_content TEXT NOT NULL DEFAULT ''"))
        if "status" not in cols:
            with engine.begin() as conn:
                conn.execute(text("ALTER TABLE ai_messages ADD COLUMN status VARCHAR(16) NOT NULL DEFAULT 'completed'"))
    # 旧版演示库（email / is_current 结构）无法直接升级，给出明确指引
    if insp.has_table("users"):
        cols = {c["name"] for c in insp.get_columns("users")}
        if "phone" not in cols or "is_admin" not in cols:
            raise RuntimeError(
                "检测到旧版数据库结构（缺少手机号/密码/管理员字段）。"
                "本次升级调整为手机号+密码登录，请先重置数据库：cd backend && python -m app.seed --reset"
            )
