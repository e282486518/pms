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


@pytest.fixture(scope="session")
def client():
    with TestClient(app) as c:
        yield c
    for suffix in ("", "-wal", "-shm", "-journal"):
        p = Path(str(TEST_DB) + suffix)
        if p.exists():
            try:
                p.unlink()
            except OSError:
                pass
