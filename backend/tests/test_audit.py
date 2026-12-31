"""操作日志（管理员审计）与列表统计接口测试。"""


def _login(client, phone: str, password: str = "123456") -> dict[str, str]:
    resp = client.post("/api/auth/login", json={"phone": phone, "password": password})
    assert resp.status_code == 200, resp.text
    return {"Authorization": f"Bearer {resp.json()['token']}"}


def test_audit_log_admin_only_and_records_operations(client):
    # 普通成员无权访问操作日志
    member = _login(client, "13800000002")
    forbidden = client.get("/api/audit-logs", headers=member)
    assert forbidden.status_code == 403
    assert "管理员" in forbidden.json()["detail"]

    # 管理员可访问，且响应带统一请求 ID 头
    resp = client.get("/api/audit-logs", params={"limit": 10})
    assert resp.status_code == 200
    assert resp.headers.get("x-request-id")
    body = resp.json()
    assert "items" in body and "total" in body

    # 创建 / 更新 / 删除项目 → 记录业务操作日志
    project = client.post("/api/projects", json={"name": "审计日志测试项目", "status": "active"}).json()
    pid = project["id"]
    logs = client.get("/api/audit-logs", params={"q": "审计日志测试项目", "limit": 50}).json()
    created = next((x for x in logs["items"] if x["action"] == "创建了项目"), None)
    assert created is not None
    assert created["category"] == "project"
    assert created["method"] == "POST"
    assert created["path"] == "/api/projects"
    assert created["user_name"] == "林墨"

    client.patch(f"/api/projects/{pid}", json={"description": "审计日志测试项目更新"})
    logs = client.get("/api/audit-logs", params={"q": "更新了项目", "category": "project", "limit": 20}).json()
    assert any("审计日志测试项目" in x["detail"] and "简介" in x["detail"] for x in logs["items"])

    # 评论同样记录
    client.post(f"/api/projects/{pid}/comments", json={"content": "审计评论内容"})
    logs = client.get("/api/audit-logs", params={"q": "审计评论内容", "category": "comment", "limit": 20}).json()
    assert any(x["action"] == "评论了项目" for x in logs["items"])

    # 登录失败记录（匿名，保留手机号便于排查）
    bad = client.post("/api/auth/login", json={"phone": "13800000002", "password": "wrong-pass"})
    assert bad.status_code == 401
    logs = client.get("/api/audit-logs", params={"category": "auth", "q": "登录失败", "limit": 20}).json()
    assert any("13800000002" in x["detail"] for x in logs["items"])
    assert any(x["user_name"] == "13800000002" for x in logs["items"])

    # 成员管理记录（添加后清理）
    created_user = client.post(
        "/api/users",
        json={"name": "审计临时成员", "phone": "13812340009", "password": "abcd1234"},
    )
    assert created_user.status_code == 201, created_user.text
    uid = created_user.json()["id"]
    logs = client.get("/api/audit-logs", params={"category": "user", "q": "审计临时成员", "limit": 20}).json()
    assert any(x["action"] == "添加成员" for x in logs["items"])
    assert client.delete(f"/api/users/{uid}").status_code == 204
    logs = client.get("/api/audit-logs", params={"category": "user", "q": "审计临时成员", "limit": 20}).json()
    assert any(x["action"] == "删除成员" for x in logs["items"])

    # 清理项目
    assert client.delete(f"/api/projects/{pid}").status_code == 204


def test_audit_log_password_not_stored(client):
    """成员管理 / 个人资料日志不得记录密码明文。"""
    client.patch("/api/auth/me", json={"name": "林墨", "password": "123456"})
    logs = client.get("/api/audit-logs", params={"category": "auth", "q": "修改个人资料", "limit": 20}).json()
    assert logs["items"]
    assert all("123456" not in (x["detail"] + x["action"]) for x in logs["items"])


def test_bug_list_aggregate_stats(client):
    all_resp = client.get("/api/bugs", params={"limit": 200}).json()
    stats = all_resp["stats"]
    items = all_resp["items"]
    assert stats["total"] == all_resp["total"]
    assert stats["open"] == len([b for b in items if b["status"] in ("open", "confirmed")])
    assert stats["critical"] == len([b for b in items if b["status"] in ("open", "confirmed") and b["severity"] in ("blocker", "critical")])
    assert stats["resolved"] == len([b for b in items if b["status"] == "resolved"])
    assert stats["closed"] == len([b for b in items if b["status"] == "closed"])

    # 分页不影响聚合统计
    page = client.get("/api/bugs", params={"limit": 2, "offset": 0}).json()
    assert len(page["items"]) <= 2
    assert page["stats"] == stats

    # 筛选条件会同步作用到统计
    critical = client.get("/api/bugs", params={"severity": "blocker", "limit": 50}).json()
    assert critical["stats"]["total"] == critical["total"]
    assert all(b["severity"] == "blocker" for b in critical["items"])


def test_project_stats_include_status_distributions(client):
    data = client.get("/api/projects/1").json()
    stats = data["stats"]
    assert isinstance(stats.get("task_status_counts"), dict)
    assert isinstance(stats.get("requirement_status_counts"), dict)
    assert sum(stats["requirement_status_counts"].values()) == stats["requirements_total"]
    # tasks_total 不计已取消，分布包含全部状态
    assert sum(stats["task_status_counts"].values()) == stats["tasks_total"] + stats["task_status_counts"].get("cancelled", 0)
