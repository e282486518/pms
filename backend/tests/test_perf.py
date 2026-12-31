"""健康检查、分页与聚合查询相关接口测试。"""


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
