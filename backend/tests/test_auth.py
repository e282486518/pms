"""用户系统、登录会话、管理员权限与全局模型配置测试。"""


def _login(client, phone: str, password: str = "123456") -> dict[str, str]:
    resp = client.post("/api/auth/login", json={"phone": phone, "password": password})
    assert resp.status_code == 200, resp.text
    return {"Authorization": f"Bearer {resp.json()['token']}"}


def test_unauthenticated_requests_are_rejected(client):
    assert client.get("/api/projects", headers={"Authorization": "Bearer invalid-token"}).status_code == 401
    assert client.get("/api/dashboard", headers={"Authorization": "Bearer invalid"}).status_code == 401
    assert client.get("/api/auth/me", headers={"Authorization": "Bearer nope"}).status_code == 401
    assert client.get("/api/meta", headers={"Authorization": "Bearer nope"}).status_code == 401

    # 健康检查、文档与 Agent 接入指南保持公开
    assert client.get("/api/health", headers={"Authorization": "Bearer invalid"}).status_code == 200
    assert client.get("/llms.txt").status_code == 200
    assert client.get("/api/agent/guide").status_code == 200
    assert client.get("/openapi.json").status_code == 200

    # 登录失败不泄露具体原因
    wrong = client.post("/api/auth/login", json={"phone": "13800000001", "password": "wrong-password"})
    assert wrong.status_code == 401
    assert "手机号或密码错误" in wrong.json()["detail"]
    unknown = client.post("/api/auth/login", json={"phone": "13999999999", "password": "123456"})
    assert unknown.status_code == 401


def test_login_profile_and_logout(client):
    headers = _login(client, "13800000002")
    me = client.get("/api/auth/me", headers=headers)
    assert me.status_code == 200
    data = me.json()
    assert data["name"] == "苏辰"
    assert data["phone"] == "13800000002"
    assert data["is_admin"] is False
    assert "password" not in data and "email" not in data

    # 修改姓名、手机号与密码
    updated = client.patch("/api/auth/me", headers=headers, json={"name": "苏辰辰", "phone": "13800000022", "password": "newpass9"})
    assert updated.status_code == 200
    assert updated.json()["name"] == "苏辰辰"
    assert updated.json()["phone"] == "13800000022"
    assert "password" not in updated.json()

    # 原手机号/密码不再可用，新密码可登录；当前会话保持有效
    assert client.post("/api/auth/login", json={"phone": "13800000002", "password": "123456"}).status_code == 401
    assert client.post("/api/auth/login", json={"phone": "13800000022", "password": "123456"}).status_code == 401
    headers2 = _login(client, "13800000022", "newpass9")
    assert client.get("/api/auth/me", headers=headers).status_code == 200

    # 手机号唯一校验
    dup = client.patch("/api/auth/me", headers=headers2, json={"phone": "13800000001"})
    assert dup.status_code == 400
    assert "已被" in dup.json()["detail"]

    # 恢复演示账号信息
    restored = client.patch("/api/auth/me", headers=headers2, json={"name": "苏辰", "phone": "13800000002", "password": "123456"})
    assert restored.status_code == 200 and restored.json()["name"] == "苏辰"

    # 退出登录后 Token 立即失效
    assert client.post("/api/auth/logout", headers=headers2).status_code == 204
    assert client.get("/api/auth/me", headers=headers2).status_code == 401
    client.post("/api/auth/logout", headers=headers)


def test_permissions_normal_member_vs_admin(client):
    headers = _login(client, "13800000002")  # 普通成员 苏辰

    # 除成员管理与模型配置外，普通成员可以使用全部业务接口
    for path in [
        "/api/meta",
        "/api/dashboard",
        "/api/projects",
        "/api/requirements",
        "/api/tasks",
        "/api/bugs",
        "/api/search?q=看板",
        "/api/ai/status",
        "/api/ai/sessions",
        "/api/ai/tokens",
    ]:
        assert client.get(path, headers=headers).status_code == 200, path

    meta = client.get("/api/meta", headers=headers).json()
    assert meta["current_user"]["name"] == "苏辰"
    assert meta["current_user"]["is_admin"] is False

    # 默认负责人语义：「me」即当前登录成员
    tasks = client.get("/api/tasks", headers=headers, params={"assignee": "me", "limit": 100}).json()
    assert tasks["total"] >= 3
    assert all(t["assignee"]["name"] == "苏辰" for t in tasks["items"])
    dash = client.get("/api/dashboard", headers=headers).json()
    assert dash["user"]["name"] == "苏辰"

    # 管理员专属接口：普通成员一律 403
    cases = [
        ("get", "/api/users", None),
        ("post", "/api/users", {"name": "越权添加", "phone": "13812340000", "password": "abcd1234"}),
        ("patch", "/api/users/1", {"name": "越权修改"}),
        ("delete", "/api/users/1", None),
        ("get", "/api/ai/settings", None),
        ("put", "/api/ai/settings", {"model": "other-model"}),
        ("post", "/api/ai/settings/test", {}),
    ]
    for method, path, body in cases:
        resp = getattr(client, method)(path, headers=headers, json=body) if body is not None else getattr(client, method)(path, headers=headers)
        assert resp.status_code == 403, (method, path, resp.status_code, resp.text[:120])
        assert "管理员" in resp.json()["detail"]

    # 不允许自助注册
    reg = client.post("/api/auth/register", headers={"Authorization": "Bearer invalid"}, json={"name": "路人", "phone": "13800000099", "password": "123456"})
    assert reg.status_code in (404, 405)

    # 普通成员的 AI 助手同样以自己的身份执行，且会话按成员隔离
    chat = client.post("/api/ai/chat", headers=headers, json={"message": "查看我的任务"})
    assert chat.status_code == 200
    assert "苏辰" in chat.text and "林墨" not in chat.text.split("我的任务")[1][:300]
    own_sessions = client.get("/api/ai/sessions", headers=headers).json()
    assert len(own_sessions) >= 1
    own_sid = own_sessions[0]["id"]
    # 管理员也不能直接读取其他成员的会话
    assert client.get(f"/api/ai/sessions/{own_sid}").status_code == 404
    assert all(s["id"] != own_sid for s in client.get("/api/ai/sessions").json())


def test_admin_member_management_and_last_admin_guard(client):
    admin_headers = {k: v for k, v in client.headers.items() if k.lower() == "authorization"}
    # 管理员可分页查看成员（含内置 AI）
    page = client.get("/api/users", params={"limit": 20, "offset": 0}).json()
    assert page["total"] == 5 and len(page["items"]) == 5
    assert any(u["is_ai"] for u in page["items"])
    p1 = client.get("/api/users", params={"limit": 2, "offset": 0}).json()
    p2 = client.get("/api/users", params={"limit": 2, "offset": 2}).json()
    assert len(p1["items"]) == 2 and len(p2["items"]) == 2
    assert {u["id"] for u in p1["items"]}.isdisjoint({u["id"] for u in p2["items"]})
    ai_user = next(u for u in page["items"] if u["is_ai"])

    # 管理员添加新成员（不开放注册）
    created = client.post(
        "/api/users",
        json={"name": "新成员", "phone": "13812345678", "password": "abc12345", "role": "设计师"},
    )
    assert created.status_code == 201, created.text
    member = created.json()
    uid = member["id"]
    assert member["is_admin"] is False and member["phone"] == "13812345678"
    assert "password" not in member

    # 手机号重复 / 非法
    assert client.post("/api/users", json={"name": "重复", "phone": "13812345678", "password": "abc12345"}).status_code == 400
    assert client.post("/api/users", json={"name": "非法", "phone": "abc", "password": "abc12345"}).status_code in (400, 422)
    assert client.post("/api/users", json={"name": "短密码", "phone": "13812340001", "password": "123"}).status_code == 422

    # 新成员可登录，但看不到成员管理
    member_headers = _login(client, "13812345678", "abc12345")
    me = client.get("/api/auth/me", headers=member_headers).json()
    assert me["name"] == "新成员" and me["is_admin"] is False
    assert client.get("/api/users", headers=member_headers).status_code == 403

    # 管理员编辑：改名、设为管理员、重置密码（旧会话失效）
    edited = client.patch(
        f"/api/users/{uid}",
        json={"name": "新成员甲", "is_admin": True, "password": "newpass1", "role": "设计负责人"},
    )
    assert edited.status_code == 200, edited.text
    assert edited.json()["name"] == "新成员甲" and edited.json()["is_admin"] is True
    assert client.get("/api/auth/me", headers=member_headers).status_code == 401
    promoted_headers = _login(client, "13812345678", "newpass1")
    assert client.get("/api/auth/me", headers=promoted_headers).json()["is_admin"] is True
    assert client.get("/api/users", headers=promoted_headers).status_code == 200

    # 内置 AI 成员不可编辑、不可删除
    assert client.patch(f"/api/users/{ai_user['id']}", json={"name": "改名"}).status_code == 400
    assert client.delete(f"/api/users/{ai_user['id']}").status_code == 400

    # 不能删除当前登录账号
    admin_me = client.get("/api/auth/me").json()
    assert client.delete(f"/api/users/{admin_me['id']}").status_code == 400

    # 取消新管理员身份；只剩一位管理员时不能将其降级
    demote = client.patch(f"/api/users/{uid}", json={"is_admin": False})
    assert demote.status_code == 200 and demote.json()["is_admin"] is False
    last_admin = client.patch(f"/api/users/{admin_me['id']}", json={"is_admin": False})
    assert last_admin.status_code == 400
    assert "至少" in last_admin.json()["detail"]

    # 删除成员后其会话失效、无法再登录
    assert client.delete(f"/api/users/{uid}").status_code == 204
    assert client.get("/api/users", params={"q": "新成员甲"}).json()["total"] == 0
    assert client.get("/api/auth/me", headers=promoted_headers).status_code == 401
    assert client.post("/api/auth/login", json={"phone": "13812345678", "password": "newpass1"}).status_code == 401
    # 清理：管理员会话仍有效
    assert client.get("/api/auth/me", headers=admin_headers).status_code == 200


def test_global_model_config_is_shared_and_admin_only(client):
    # 管理员保存全局模型配置（使用测试 Key，不发起真实请求）
    saved = client.put(
        "/api/ai/settings",
        json={"base_url": "https://api.deepseek.com", "model": "deepseek-chat", "api_key": "sk-global-test-123456789"},
    )
    assert saved.status_code == 200
    assert saved.json()["mode"] == "llm"
    assert "sk-global-test" not in str(saved.json())

    # 所有成员默认看到并使用该模型，但无法读取或修改模型配置
    member_headers = _login(client, "13800000002")
    status = client.get("/api/ai/status", headers=member_headers)
    assert status.status_code == 200
    assert status.json()["mode"] == "llm"
    assert status.json()["model"] == "deepseek-chat"
    assert client.get("/api/ai/settings", headers=member_headers).status_code == 403
    assert client.put("/api/ai/settings", headers=member_headers, json={"model": "hacked-model"}).status_code == 403
    assert client.post("/api/ai/settings/test", headers=member_headers, json={}).status_code == 403

    # 管理员读取仍只拿到掩码
    admin_view = client.get("/api/ai/settings").json()
    assert admin_view["has_api_key"] is True
    assert "sk-global-test" not in str(admin_view)
    assert client.get("/api/ai/status").json()["model"] == "deepseek-chat"

    # 清除 Key 后所有成员回退本地模式
    cleared = client.put(
        "/api/ai/settings",
        json={"clear_api_key": True, "base_url": "https://api.deepseek.com", "model": "deepseek-chat"},
    ).json()
    assert cleared["mode"] == "local"
    assert client.get("/api/ai/status", headers=member_headers).json()["mode"] == "local"
