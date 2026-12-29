#!/usr/bin/env python3
"""把当前 SQLite 数据迁移到 MySQL（也支持迁移到另一套同构数据库，便于演练）。

用法：
    python scripts/migrate_to_mysql.py --target "mysql+pymysql://pms:pass@127.0.0.1:3306/pms?charset=utf8mb4"

步骤：
    1. 在 MySQL 中创建空数据库（utf8mb4）；脚本会自动建表（与 SQLite 同一套 SQLAlchemy 模型）。
    2. 运行本脚本，按外键依赖顺序复制全部数据并保留原始 ID。
    3. 把 backend/.env 中的 DATABASE_URL 指向目标库并重启服务。

加 --force 会先清空目标库已有数据再复制（请确认目标库没有需要保留的数据）。
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
os.environ.setdefault("DATABASE_URL", f"sqlite:///{(ROOT / 'backend' / 'data' / 'pms.db').as_posix()}")

from sqlalchemy import create_engine, func, select, text  # noqa: E402

from app import models  # noqa: E402
from app.database import Base  # noqa: E402

# 按外键依赖排序：父表在前，子表在后
TABLES = [
    models.User.__table__,
    models.UserSession.__table__,
    models.Project.__table__,
    models.Requirement.__table__,
    models.Task.__table__,
    models.Bug.__table__,
    models.Comment.__table__,
    models.Activity.__table__,
    models.AISession.__table__,
    models.AIMessage.__table__,
    models.AISetting.__table__,
    models.APIToken.__table__,
]

BATCH_SIZE = 200


def normalize_sqlite(url: str) -> str:
    """允许传入 sqlite:///data/pms.db 之类的相对路径。"""
    if not url.startswith("sqlite:///"):
        return url
    prefix = "sqlite:///"
    raw = url[len(prefix) :]
    if raw == ":memory:" or Path(raw).is_absolute():
        return url
    candidate = (ROOT / "backend" / raw).resolve()
    candidate.parent.mkdir(parents=True, exist_ok=True)
    return f"sqlite:///{candidate.as_posix()}"


def main() -> int:
    parser = argparse.ArgumentParser(description="迁移飞舟 PMS 数据（SQLite → MySQL）")
    parser.add_argument("--source", default=os.environ.get("SOURCE_DATABASE_URL", ""), help="源库 URL，默认读取 DATABASE_URL 或 backend/data/pms.db")
    parser.add_argument("--target", default=os.environ.get("TARGET_DATABASE_URL", ""), help="目标库 URL，如 mysql+pymysql://user:pass@host:3306/pms?charset=utf8mb4")
    parser.add_argument("--force", action="store_true", help="目标库已有数据时，先清空再迁移")
    args = parser.parse_args()

    if not args.target:
        parser.error("必须提供 --target（例如 mysql+pymysql://user:pass@127.0.0.1:3306/pms?charset=utf8mb4）")
    if args.target.startswith("sqlite:///") and args.target == args.source:
        parser.error("源库与目标库不能相同")

    source_url = normalize_sqlite(args.source or os.environ.get("DATABASE_URL") or f"sqlite:///{(ROOT / 'backend' / 'data' / 'pms.db').as_posix()}")
    target_url = normalize_sqlite(args.target)
    if source_url == target_url:
        parser.error("源库与目标库不能相同")

    source = create_engine(source_url, future=True)
    target = create_engine(target_url, future=True, pool_pre_ping=True)
    is_mysql = target.dialect.name in ("mysql", "mariadb")
    print(f"源库：{source.url.render_as_string(hide_password=True)}")
    print(f"目标库：{target.url.render_as_string(hide_password=True)}")

    # 1) 在目标库建表（已存在则跳过）
    Base.metadata.create_all(target)

    with target.connect() as conn:
        existing = conn.execute(select(func.count()).select_from(models.User.__table__)).scalar() or 0
    if existing > 0:
        if not args.force:
            print(f"目标库已有 {existing} 个用户。为避免覆盖数据，迁移已中止；如确认要覆盖，请加 --force。", file=sys.stderr)
            return 2
        print("目标库已有数据，--force 已开启：先清空目标库…")

    counts: dict[str, int] = {}
    try:
        with source.connect() as sconn, target.connect() as tconn:
            if is_mysql:
                tconn.execute(text("SET FOREIGN_KEY_CHECKS=0"))
            trans = tconn.begin()
            try:
                if args.force:
                    for table in reversed(TABLES):
                        tconn.execute(table.delete())
                for table in TABLES:
                    rows = [dict(r._mapping) for r in sconn.execute(select(table)).all()]
                    for i in range(0, len(rows), BATCH_SIZE):
                        chunk = rows[i : i + BATCH_SIZE]
                        if chunk:
                            tconn.execute(table.insert(), chunk)
                    counts[table.name] = len(rows)
                trans.commit()
            except Exception:
                trans.rollback()
                raise
            finally:
                if is_mysql:
                    tconn.execute(text("SET FOREIGN_KEY_CHECKS=1"))
                    tconn.commit()

        # 2) MySQL：重置 AUTO_INCREMENT，避免后续插入与保留的旧 ID 冲突
        if is_mysql:
            with target.begin() as conn:
                for table in TABLES:
                    max_id = conn.execute(select(func.coalesce(func.max(table.c.id), 0))).scalar() or 0
                    conn.execute(text(f"ALTER TABLE `{table.name}` AUTO_INCREMENT = {int(max_id) + 1}"))

        # 3) 回读校验行数
        with target.connect() as conn:
            mismatched = []
            for table in TABLES:
                got = conn.execute(select(func.count()).select_from(table)).scalar() or 0
                if got != counts.get(table.name, 0):
                    mismatched.append(f"{table.name}: 期望 {counts.get(table.name, 0)}，实际 {got}")
        if mismatched:
            print("行数校验失败：\n  " + "\n  ".join(mismatched), file=sys.stderr)
            return 1
    finally:
        source.dispose()
        target.dispose()

    print("\n迁移完成，各表行数：")
    for name, n in counts.items():
        print(f"  {name:<14} {n}")
    print("\n下一步：把 backend/.env 的 DATABASE_URL 改为目标库地址并重启服务。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
