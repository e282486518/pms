"""健康检查、分页、聚合查询与令牌节流相关接口测试。"""

from datetime import datetime

from app import models
from app.database import SessionLocal


def test_health_probe_checks_database(client):
    resp = client.get("/api/health")
    assert resp.status_code == 200
    assert resp.json() == {"ok": True, "database": "ok"}


def test_projects_pagination_and_stats(client):
    full = client.get("/api/projects").json()
    total = full["total"]
    assert total >= 2
    p1 = client.get("/api/projects", params={"limit": 2, "offset": 0}).json()
    p2 = client.get("/api/projects", params={"limit": 2, "offset": 2}).json()
    assert p1["total"] == total and p2["total"] == total
    assert len(p1["items"]) == 2
    assert len(p2["items"]) <= 2
    assert {p["id"] for p in p1["items"]}.isdisjoint({p["id"] for p in p2["items"]})
    assert all("task_status_counts" in p["stats"] and "requirement_status_counts" in p["stats"] for p in p1["items"])


def test_project_options_endpoint_is_lightweight(client):
    resp = client.get("/api/projects/options")
    assert resp.status_code == 200
    data = resp.json()
    full = client.get("/api/projects").json()
    assert data["total"] == full["total"]
    assert {p["id"] for p in data["items"]} == {p["id"] for p in full["items"]}
    sample = data["items"][0]
    assert set(sample.keys()) == {"id", "name", "key", "color", "status"}
    assert "stats" not in sample and "description" not in sample


def test_dashboard_lists_and_stats_consistent(client):
    dash = client.get("/api/dashboard").json()
    tasks = dash["tasks"]
    assert len(tasks["todo"]) <= 8 and len(tasks["doing"]) <= 8 and len(tasks["done"]) <= 6
    assert tasks["counts"]["todo"] >= len(tasks["todo"])
    assert tasks["counts"]["doing"] >= len(tasks["doing"])
    assert tasks["counts"]["done"] >= len(tasks["done"])
    assert dash["stats"]["my_todo"] == tasks["counts"]["todo"]
    assert dash["stats"]["my_doing"] == tasks["counts"]["doing"]
    assert dash["stats"]["open_bugs"] >= len(dash["bugs"])
    assert len(dash["projects"]) <= 4
    assert all("stats" in p for p in dash["projects"])


def test_ai_session_message_count_aggregate(client):
    created = client.post("/api/ai/sessions", json={"title": "计数聚合测试"})
    assert created.status_code == 201, created.text
    sid = created.json()["id"]
    assert created.json()["message_count"] == 0

    chat = client.post("/api/ai/chat", json={"message": "查看我的任务", "session_id": sid})
    assert chat.status_code == 200

    detail = client.get(f"/api/ai/sessions/{sid}").json()
    sessions = client.get("/api/ai/sessions").json()
    listed = next(s for s in sessions if s["id"] == sid)
    assert listed["message_count"] == detail["message_count"] == len(detail["messages"])
    assert listed["message_count"] >= 2

    renamed = client.patch(f"/api/ai/sessions/{sid}", json={"title": "重命名计数聚合测试"}).json()
    assert renamed["message_count"] == detail["message_count"]
    assert client.delete(f"/api/ai/sessions/{sid}").status_code == 204


def test_agent_token_last_used_at_is_throttled(client):
    created = client.post("/api/ai/tokens", json={"name": "节流测试令牌"})
    assert created.status_code == 201, created.text
    token_data = created.json()
    token_id = token_data["id"]
    headers = {"X-API-Key": token_data["token"]}

    def listed_last_used() -> str | None:
        tokens = client.get("/api/ai/tokens").json()
        return next(t for t in tokens if t["id"] == token_id)["last_used_at"]

    assert listed_last_used() is None

    # 首次使用写入 last_used_at
    assert client.get("/api/agent/tasks", headers=headers).status_code == 200
    first = listed_last_used()
    assert first is not None

    # 5 分钟窗口内再次请求：只读不写，last_used_at 保持不变
    assert client.get("/api/agent/tasks", headers=headers).status_code == 200
    assert listed_last_used() == first

    # 超过窗口后再次请求会刷新 last_used_at
    db = SessionLocal()
    try:
        row = db.get(models.APIToken, token_id)
        row.last_used_at = datetime(2020, 1, 1, 0, 0, 0)
        db.commit()
    finally:
        db.close()
    assert listed_last_used() == "2020-01-01T00:00:00Z"
    assert client.get("/api/agent/tasks", headers=headers).status_code == 200
    refreshed = listed_last_used()
    assert refreshed is not None and refreshed != "2020-01-01T00:00:00Z"

    assert client.delete(f"/api/ai/tokens/{token_id}").status_code == 204
