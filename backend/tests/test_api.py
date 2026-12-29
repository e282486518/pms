import re


# ---------------------------------------------------------------------------
# 基础站点与查询
# ---------------------------------------------------------------------------


def test_meta_and_dashboard(client):
    meta = client.get("/api/meta")
    assert meta.status_code == 200
    m = meta.json()
    assert m["current_user"]["name"] == "林墨"
    assert len(m["users"]) == 5
    assert any(u["is_ai"] for u in m["users"])
    assert m["labels"]["task_status"]["todo"] == "待处理"

    dash = client.get("/api/dashboard")
    assert dash.status_code == 200
    d = dash.json()
    assert d["user"]["name"] == "林墨"
    assert d["stats"]["my_doing"] >= 3
    assert len(d["tasks"]["todo"]) >= 1
    assert d["briefing"]["points"]
    assert len(d["projects"]) >= 1


def test_lists_filters_and_search(client):
    projects = client.get("/api/projects").json()
    assert projects["total"] == 5
    active = client.get("/api/projects", params={"status": "active"}).json()
    assert active["total"] == 2

    reqs = client.get("/api/requirements", params={"priority": "high"}).json()
    assert reqs["total"] > 0
    assert all(r["priority"] == "high" for r in reqs["items"])
    clarifying = client.get("/api/requirements", params={"status": "clarifying"}).json()
    assert any(r["title"].startswith("需求澄清向导") for r in clarifying["items"])

    tasks = client.get("/api/tasks", params={"assignee": "ai", "status": "todo"}).json()
    assert tasks["total"] >= 3
    assert all(t["assignee"]["is_ai"] for t in tasks["items"])

    overdue = client.get("/api/tasks", params={"due": "overdue"}).json()
    assert overdue["total"] >= 1
    assert all(t["status"] in ("todo", "doing") for t in overdue["items"])

    bugs = client.get("/api/bugs", params={"severity": "blocker"}).json()
    assert bugs["total"] == 1
    assert bugs["items"][0]["severity"] == "blocker"

    results = client.get("/api/search", params={"q": "看板"}).json()
    assert len(results["items"]) >= 2
    assert {r["type"] for r in results["items"]} & {"requirement", "task"}


def test_validation_errors_are_readable(client):
    resp = client.post("/api/requirements", json={"title": "缺少项目", "project_id": 99999})
    assert resp.status_code == 400
    assert "不存在" in resp.json()["detail"]

    resp = client.post("/api/tasks", json={"title": "x", "project_id": 1, "requirement_id": 7})
    assert resp.status_code == 400
    assert "不属于" in resp.json()["detail"]

    resp = client.get("/api/tasks/999999")
    assert resp.status_code == 404
    assert "不存在" in resp.json()["detail"]


# ---------------------------------------------------------------------------
# 站点 CRUD 与状态联动
# ---------------------------------------------------------------------------


def test_crud_and_status_transitions(client):
    # 项目
    p = client.post(
        "/api/projects",
        json={"name": "接口自动化验收项目", "description": "测试全链路", "status": "active", "color": "#3E5C8A"},
    )
    assert p.status_code == 201
    project = p.json()
    pid = project["id"]
    assert project["key"]
    assert project["stats"]["progress"] == 0

    # 需求
    r = client.post(
        "/api/requirements",
        json={
            "title": "支持导出任务清单",
            "project_id": pid,
            "description": "**目标**：可以导出 CSV",
            "acceptance_criteria": "- 导出的 CSV 包含标题与负责人\n- 空列表导出时给出提示",
            "priority": "high",
            "status": "confirmed",
        },
    )
    assert r.status_code == 201
    req = r.json()
    assert req["project"]["id"] == pid
    assert req["acceptance_criteria"].count("- ") == 2

    # 任务：创建并关联需求
    t = client.post(
        "/api/tasks",
        json={
            "title": "实现任务 CSV 导出接口",
            "project_id": pid,
            "requirement_id": req["id"],
            "description": "提供导出接口",
            "acceptance_criteria": "- 返回 text/csv\n- 含 BOM 以兼容 Excel",
            "assignee_id": 5,
            "estimate_hours": 3,
            "priority": "high",
            "tags": ["后端", "导出"],
        },
    )
    assert t.status_code == 201
    task = t.json()
    assert task["requirement"]["id"] == req["id"]
    assert task["assignee"]["name"] == "AI 助手"
    assert task["completed_at"] is None

    done = client.patch(f"/api/tasks/{task['id']}", json={"status": "done", "completion_note": "已完成导出接口并自测"}).json()
    assert done["status"] == "done"
    assert done["completed_at"] is not None
    reopened = client.patch(f"/api/tasks/{task['id']}", json={"status": "doing"}).json()
    assert reopened["completed_at"] is None

    # 评论
    c = client.post(f"/api/requirements/{req['id']}/comments", json={"content": "请补充导出字段说明"})
    assert c.status_code == 201
    detail = client.get(f"/api/requirements/{req['id']}").json()
    assert detail["comments"][0]["content"] == "请补充导出字段说明"
    assert detail["task_total"] == 1

    # BUG
    b = client.post(
        "/api/bugs",
        json={
            "title": "空列表导出返回 500",
            "project_id": pid,
            "requirement_id": req["id"],
            "steps": "1. 在空任务列表点击导出",
            "severity": "major",
            "priority": "high",
            "assignee_id": 3,
        },
    )
    assert b.status_code == 201
    bug = b.json()
    resolved = client.patch(f"/api/bugs/{bug['id']}", json={"status": "resolved", "resolution": "空列表返回带表头的 CSV"}).json()
    assert resolved["status"] == "resolved"
    assert resolved["resolved_at"] is not None

    # 项目统计联动
    stats = client.get(f"/api/projects/{pid}").json()["stats"]
    assert stats["tasks_total"] == 1 and stats["tasks_done"] == 0
    assert stats["bugs_open"] == 0 and stats["bugs_total"] == 1

    # 删除需求：任务与 BUG 保留并解除关联
    assert client.delete(f"/api/requirements/{req['id']}").status_code == 204
    assert client.get(f"/api/tasks/{task['id']}").json()["requirement_id"] is None
    assert client.get(f"/api/bugs/{bug['id']}").json()["requirement_id"] is None

    # 清理
    assert client.delete(f"/api/tasks/{task['id']}").status_code == 204
    assert client.delete(f"/api/bugs/{bug['id']}").status_code == 204
    assert client.delete(f"/api/projects/{pid}").status_code == 204
    assert client.get(f"/api/projects/{pid}").status_code == 404


# ---------------------------------------------------------------------------
# 外部 Agent API
# ---------------------------------------------------------------------------


def test_agent_api_full_flow_and_revocation(client):
    # 未认证
    assert client.get("/api/agent/tasks").status_code == 401
    assert client.get("/api/agent/tasks", headers={"X-API-Key": "qzp_invalid"}).status_code == 401

    # 指南与能力清单公开可读
    guide = client.get("/api/agent/guide")
    assert guide.status_code == 200
    assert "complete" in guide.text and "X-API-Key" in guide.text
    manifest = client.get("/api/agent/manifest").json()
    assert any(ep["path"] == "/api/agent/tasks/{task_id}/claim" for ep in manifest["endpoints"])

    # 创建令牌，完整令牌只返回一次
    created = client.post("/api/ai/tokens", json={"name": "自动化测试 Agent"})
    assert created.status_code == 201
    token_data = created.json()
    raw_token = token_data["token"]
    assert raw_token.startswith("qzp_")
    listed = client.get("/api/ai/tokens").json()
    assert all("token" not in t for t in listed)
    assert any(t["prefix"] == token_data["prefix"] for t in listed)

    headers = {"X-API-Key": raw_token}
    listing = client.get("/api/agent/tasks", params={"assignee": "ai", "status": "todo"}, headers=headers)
    assert listing.status_code == 200
    data = listing.json()
    assert data["total"] >= 2
    # 取最后一项（较晚截止的任务），把靠前的 AI 任务留给后面的本地自动完成测试
    target = data["items"][-1]
    assert target["acceptance_criteria"]
    assert target["claim_url"].endswith(f"/api/agent/tasks/{target['id']}/claim")
    assert target["complete_url"].endswith(f"/api/agent/tasks/{target['id']}/complete")
    single = client.get(f"/api/agent/tasks/{target['id']}", headers=headers)
    assert single.status_code == 200
    assert single.json()["id"] == target["id"]

    # 认领
    claim = client.post(f"/api/agent/tasks/{target['id']}/claim", headers=headers, json={"agent_name": "测试 Agent"})
    assert claim.status_code == 200
    claimed = claim.json()["task"]
    assert claimed["status"] == "doing"
    assert claimed["assignee"]["is_ai"] is True

    # 完成
    summary = "已完成任务并产出清单：\n- 覆盖 3 个步骤\n验证：脚本逐项检查通过"
    completed = client.post(
        f"/api/agent/tasks/{target['id']}/complete",
        headers=headers,
        json={"summary": summary, "consumed_hours": 1.2},
    )
    assert completed.status_code == 200
    done_task = completed.json()["task"]
    assert done_task["status"] == "done"
    assert done_task["completion_note"] == summary
    assert done_task["consumed_hours"] == 1.2
    assert done_task["completed_at"] is not None

    detail = client.get(f"/api/tasks/{target['id']}").json()
    assert any("完成说明" in c["content"] and "覆盖 3 个步骤" in c["content"] for c in detail["comments"])

    # 评论接口
    comment = client.post(f"/api/agent/tasks/{target['id']}/comment", headers=headers, json={"content": "外部 Agent 补充说明"})
    assert comment.status_code == 201
    assert comment.json()["user"]["is_ai"] is True

    # 撤销后立即 401
    assert client.delete(f"/api/ai/tokens/{token_data['id']}").status_code == 204
    revoked = client.get("/api/agent/tasks", headers=headers)
    assert revoked.status_code == 401
    # Bearer 方式同样失效
    assert client.get("/api/agent/tasks", headers={"Authorization": f"Bearer {raw_token}"}).status_code == 401


# ---------------------------------------------------------------------------
# AI 助手（本地模式）：澄清 → 拆解 → 自动完成
# ---------------------------------------------------------------------------


def _chat(client, message: str, session_id: int | None = None):
    payload = {"message": message}
    if session_id:
        payload["session_id"] = session_id
    resp = client.post("/api/ai/chat", json=payload)
    assert resp.status_code == 200, resp.text[:300]
    events = parse_sse_local(resp.text)
    session = next((d for e, d in events if e == "session"), {})
    text = "".join(d.get("text", "") for e, d in events if e == "delta")
    tools = [d for e, d in events if e == "tool_result"]
    suggestions = next((d.get("items", []) for e, d in events if e == "suggestions"), [])
    errors = [d for e, d in events if e == "error"]
    done = next((d for e, d in events if e == "done"), {})
    return {
        "session_id": session.get("session_id"),
        "text": text,
        "tools": tools,
        "suggestions": suggestions,
        "errors": errors,
        "done": done,
    }


def parse_sse_local(text: str):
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


def test_ai_clarify_defaults_to_local_mode(client):
    status = client.get("/api/ai/status").json()
    assert status["mode"] == "local"
    settings = client.get("/api/ai/settings").json()
    assert settings["has_api_key"] is False
    assert settings["mode"] == "local"
    assert "sk-" not in str(settings)


def test_ai_local_clarify_decompose_and_auto_complete(client):
    # 1) 需求澄清：5 个问题
    first = _chat(client, "我想做一个团队知识库，支持文档沉淀和 AI 问答")
    assert not first["errors"]
    assert "1/5" in first["text"]
    assert first["suggestions"]
    sid = first["session_id"]

    answers = [
        "减少知识查找时间，提升复用率",
        "团队成员日常查资料和写方案",
        "文档沉淀、AI 问答、权限控制",
        "暂不做移动端",
        "核心流程可用，检索结果准确",
    ]
    last = None
    for ans in answers:
        last = _chat(client, ans, sid)
    assert last is not None
    assert not last["errors"]
    assert "REQ-" in last["text"]
    req_id = int(re.search(r"REQ-(\d+)", last["text"]).group(1))
    assert "生成任务" in last["suggestions"]

    req = client.get(f"/api/requirements/{req_id}").json()
    assert req["title"] == "团队知识库"
    assert req["status"] == "confirmed"
    assert "目标用户与场景" in req["description"]
    assert len([l for l in req["acceptance_criteria"].splitlines() if l.strip()]) == 2
    assert req["assignee"]["name"] == "林墨"

    # 2) 任务拆解
    decomposed = _chat(client, "生成任务", sid)
    assert not decomposed["errors"]
    decompose_tool = next(t for t in decomposed["tools"] if t["name"] == "decompose_requirement")
    assert decompose_tool["ok"] is True
    req = client.get(f"/api/requirements/{req_id}").json()
    assert req["task_total"] >= 4
    assert req["task_done"] == 0
    assert any(t["assignee"] and t["assignee"]["name"] == "AI 助手" for t in req["tasks"])

    # 3) 读取并自动完成 AI 助手待办
    tasks = client.get("/api/tasks", params={"assignee": "ai", "status": "todo"}).json()
    assert tasks["total"] >= 1
    auto = _chat(client, "读取分配给 AI 的任务并自动完成")
    assert not auto["errors"]
    tool_names = [t["name"] for t in auto["tools"]]
    assert "list_tasks" in tool_names and "claim_task" in tool_names and "complete_task" in tool_names
    assert all(t["ok"] for t in auto["tools"])
    assert "已完成" in auto["text"]
    remaining = client.get("/api/tasks", params={"assignee": "ai", "status": "todo"}).json()
    assert remaining["total"] == 0
    done_ai = client.get("/api/tasks", params={"assignee": "ai", "status": "done", "limit": 50}).json()["items"]
    assert any(t["completion_note"] and len(t["completion_note"]) > 40 for t in done_ai)
    assert any(t["consumed_hours"] > 0 for t in done_ai)

    # 完成说明确实落库：找一个刚完成的任务，检查完成说明与评论
    finished = next(t for t in done_ai if t["title"].startswith("生成 12 月迭代发布说明"))
    detail = client.get(f"/api/tasks/{finished['id']}").json()
    assert "发布说明" in detail["completion_note"]
    assert "新增" in detail["completion_note"] and "修复" in detail["completion_note"]
    assert any("完成说明" in c["content"] for c in detail["comments"])


def test_ai_local_commands_and_existing_requirement_clarify(client):
    # 自然语言新建任务
    created = _chat(client, "新建任务：整理项目周报，项目：飞舟 PMS，负责人：AI 助手，优先级：高，截止：2026-12-31")
    assert not created["errors"]
    assert "整理项目周报" in created["text"]
    found = client.get("/api/tasks", params={"q": "整理项目周报"}).json()["items"]
    assert len(found) == 1
    assert found[0]["title"] == "整理项目周报"
    assert found[0]["priority"] == "high"
    assert found[0]["assignee"]["name"] == "AI 助手"
    assert found[0]["due_date"] == "2026-12-31"

    # 查询类指令返回 Markdown 表格
    mine = _chat(client, "查看我的任务")
    assert "| 编号 | 标题 |" in mine["text"] and "TASK-" in mine["text"]
    bugs = _chat(client, "查看未关闭 BUG")
    assert "BUG-" in bugs["text"] and "未关闭" in bugs["text"]

    # 已有需求澄清：回答后写回需求
    before = client.get("/api/requirements/3").json()
    q = _chat(client, "帮我澄清需求 #3")
    assert "REQ-3" in q["text"]
    answered = _chat(client, "首版只覆盖需求澄清与任务拆解，边界清晰；目标是在开发前对齐目标与验收标准。", q["session_id"])
    assert not answered["errors"]
    assert "REQ-3" in answered["text"]
    after = client.get("/api/requirements/3").json()
    assert after["status"] == "confirmed"
    assert "澄清补充" in after["description"]
    assert len(after["description"]) > len(before["description"])

    # 状态更新类指令
    todo = client.get("/api/tasks", params={"assignee": "me", "status": "todo"}).json()["items"][0]
    mark_done = _chat(client, f"把 TASK-{todo['id']} 标记为已完成")
    assert "已完成" in mark_done["text"]
    assert client.get(f"/api/tasks/{todo['id']}").json()["status"] == "done"


def test_ai_settings_masking_and_clear(client):
    saved = client.put(
        "/api/ai/settings",
        json={"base_url": "https://api.deepseek.com", "model": "deepseek-chat", "api_key": "sk-secret-test-1234567890"},
    )
    assert saved.status_code == 200
    data = saved.json()
    assert data["mode"] == "llm"
    assert data["has_api_key"] is True
    assert data["key_source"] == "settings"
    assert "sk-secret-test-1234567890" not in str(data)
    assert "••" in data["api_key_masked"]
    assert client.get("/api/ai/status").json()["mode"] == "llm"

    # 留空保存不覆盖已有 Key
    again = client.put("/api/ai/settings", json={"model": "deepseek-reasoner"}).json()
    assert again["has_api_key"] is True and again["model"] == "deepseek-reasoner"

    # 清除后回到本地模式
    cleared = client.put("/api/ai/settings", json={"clear_api_key": True, "base_url": "https://api.deepseek.com", "model": "deepseek-chat"}).json()
    assert cleared["mode"] == "local"
    assert cleared["has_api_key"] is False
    assert cleared["key_source"] == "none"
