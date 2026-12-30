import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

TEST_DB = ROOT / "data" / "test_pms.db"
for suffix in ("", "-wal", "-shm", "-journal"):
    p = Path(str(TEST_DB) + suffix)
    if p.exists():
        p.unlink()

os.environ["DATABASE_URL"] = f"sqlite:///{TEST_DB.as_posix()}"
os.environ["LLM_API_KEY"] = ""
# 避免本地 .env 中可能存在的模型配置影响测试
os.environ["LLM_BASE_URL"] = "http://127.0.0.1:9/v1"
os.environ["LLM_MODEL"] = "test-model"
for key in (
    "OSS_ACCESS_KEY_ID",
    "OSS_ACCESS_KEY_SECRET",
    "OSS_BUCKET",
    "OSS_ENDPOINT",
    "OSS_PUBLIC_BASE_URL",
):
    os.environ[key] = ""

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402


def parse_sse(text: str) -> list[tuple[str, dict]]:
    import json

    events: list[tuple[str, dict]] = []
    for block in text.replace("\r\n", "\n").split("\n\n"):
        if not block.strip():
            continue
        name = "message"
        data_lines: list[str] = []
        for line in block.split("\n"):
            if line.startswith("event:"):
                name = line[6:].strip()
            elif line.startswith("data:"):
                data_lines.append(line[5:].lstrip())
        if data_lines:
            events.append((name, json.loads("\n".join(data_lines))))
    return events


ADMIN_PHONE = "13800000001"
DEMO_PASSWORD = "123456"
MEMBER_PHONE = "13800000002"


def login_headers(client: TestClient, phone: str, password: str = DEMO_PASSWORD) -> dict[str, str]:
    resp = client.post("/api/auth/login", json={"phone": phone, "password": password})
    assert resp.status_code == 200, resp.text
    return {"Authorization": f"Bearer {resp.json()['token']}"}


@pytest.fixture(scope="session")
def client():
    """默认以管理员「林墨」登录的客户端；需要匿名或普通成员时覆盖 Authorization 头。"""
    with TestClient(app) as c:
        headers = login_headers(c, ADMIN_PHONE)
        c.headers.update(headers)
        yield c
    for suffix in ("", "-wal", "-shm", "-journal"):
        p = Path(str(TEST_DB) + suffix)
        if p.exists():
            try:
                p.unlink()
            except OSError:
                pass
