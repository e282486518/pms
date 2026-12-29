import pytest
from sqlalchemy import func, select

from app import models
from app.database import SessionLocal
from app.services import approvals
from app.services.ai_tools import execute_tool
from app.services.tx import ReadOnlyViolation, read_only, transaction


def _new_session(client) -> int:
    resp = client.post("/api/ai/sessions", json={"title": "安全测试会话"})
    assert resp.status_code == 201, resp.text
    return resp.json()["id"]


def test_tool_requires_approval_and_readonly_guard(client):
    project = client.post("/api/projects", json={"name": "安全测试项目", "status": "active"}).json()
    task = client.post("/api/tasks", json={"title": "待审批删除任务", "project_id": project["id"]}).json()
    req = client.post("/api/requirements", json={"title": "安全测试需求", "project_id": project["id"]}).json()

    db = SessionLocal()
    try:
        # 读工具可在只读会话中正常执行
        overview = execute_tool(db, "get_overview", {})
        assert overview["ok"] is True

        # 破坏性工具未审批时拒绝执行
        blocked = execute_tool(db, "delete_task", {"task_id": task["id"]})
        assert blocked["ok"] is False and blocked.get("requires_approval") is True
        assert db.get(models.Task, task["id"]) is not None

        # 审批后正常删除
        allowed = execute_tool(db, "delete_task", {"task_id": task["id"]}, approved=True)
        assert allowed["ok"] is True
        db.expire_all()
        assert db.get(models.Task, task["id"]) is None

        # 批量拆解未审批时不创建任务
        blocked_decompose = execute_tool(
            db,
            "decompose_requirement",
            {"requirement_id": req["id"], "tasks": [{"title": "子任务 A"}]},
        )
        assert blocked_decompose["ok"] is False and blocked_decompose.get("requires_approval") is True
        count_before = db.scalar(select(func.count(models.Task.id)).where(models.Task.requirement_id == req["id"]))
        assert count_before == 0

        approved_decompose = execute_tool(
            db,
            "decompose_requirement",
            {
                "requirement_id": req["id"],
                "tasks": [
                    {"title": "子任务 A"},
                    {"title": "失败任务", "assignee": "不存在的成员 XYZ"},
                    {"title": "子任务 B"},
                ],
            },
            approved=True,
        )
        assert approved_decompose["ok"] is True
        assert len(approved_decompose["data"]["created"]) == 2
        assert len(approved_decompose["data"]["errors"]) == 1
        count_after = db.scalar(select(func.count(models.Task.id)).where(models.Task.requirement_id == req["id"]))
        assert count_after == 2

        # 只读守卫拦截任何写入
        with pytest.raises(ReadOnlyViolation):
            with read_only(db):
                db.add(models.Project(name="非法写入项目", key="BAD1", status="active"))
                db.flush()
        assert db.scalar(select(models.Project).where(models.Project.key == "BAD1")) is None
    finally:
        db.close()

    # 清理测试数据，避免影响依赖演示数据计数的用例
    assert client.delete(f"/api/requirements/{req['id']}").status_code == 204
    assert client.delete(f"/api/projects/{project['id']}").status_code == 204


def test_transaction_rolls_back_on_error(client):
    db = SessionLocal()
    try:
        before = db.scalar(select(func.count(models.Project.id)))
        with pytest.raises(RuntimeError):
            with transaction(db):
                db.add(models.Project(name="回滚测试项目", key="ROLL1", status="active"))
                db.flush()
                raise RuntimeError("boom")
        after = db.scalar(select(func.count(models.Project.id)))
        assert after == before
        assert db.scalar(select(models.Project).where(models.Project.key == "ROLL1")) is None
    finally:
        db.close()


def test_approval_approve_and_reject_endpoints(client):
    sid = _new_session(client)
    project = client.post("/api/projects", json={"name": "审批接口测试项目", "status": "active"}).json()
    task = client.post("/api/tasks", json={"title": "审批删除任务", "project_id": project["id"]}).json()

    # 模拟模型模式暂停后产生的待审批动作与 pending 工具时间线
    db = SessionLocal()
    try:
        session = db.get(models.AISession, sid)
        approval_id = approvals.register_pending(
            db, session, "delete_task", {"task_id": task["id"]}, f"将删除任务 TASK-{task['id']}「审批删除任务」，且不可恢复。"
        )
        db.add(
            models.AIMessage(
                session_id=sid,
                role="assistant",
                content="该操作需要你确认后才会执行。",
                tool_trace=[
                    {
                        "id": "call_delete_task",
                        "name": "delete_task",
                        "label": "删除任务",
                        "arguments": {"task_id": task["id"]},
                        "status": "pending",
                        "summary": f"将删除任务 TASK-{task['id']}「审批删除任务」，且不可恢复。",
                        "link": None,
                        "approval_id": approval_id,
                    }
                ],
            )
        )
        db.commit()
    finally:
        db.close()

    approved = client.post(f"/api/ai/approvals/{approval_id}/approve", json={"session_id": sid})
    assert approved.status_code == 200, approved.text
    result = approved.json()
    assert result["ok"] is True and result["status"] == "success"
    assert client.get(f"/api/tasks/{task['id']}").status_code == 404

    detail = client.get(f"/api/ai/sessions/{sid}").json()
    trace = next(t for m in detail["messages"] for t in m["tool_trace"] if t.get("approval_id") == approval_id)
    assert trace["status"] == "success"

    # 已消费的审批不能重复执行
    again = client.post(f"/api/ai/approvals/{approval_id}/approve", json={"session_id": sid})
    assert again.status_code == 404

    # 取消流程：不修改数据，trace 标记为 cancelled
    db = SessionLocal()
    try:
        session = db.get(models.AISession, sid)
        reject_id = approvals.register_pending(
            db, session, "delete_project", {"project_id": project["id"]}, f"将删除项目 PRJ-{project['id']}「审批接口测试项目」。"
        )
        db.add(
            models.AIMessage(
                session_id=sid,
                role="assistant",
                content="该操作需要你确认后才会执行。",
                tool_trace=[
                    {
                        "id": "call_delete_project",
                        "name": "delete_project",
                        "label": "删除项目",
                        "arguments": {"project_id": project["id"]},
                        "status": "pending",
                        "summary": "待确认",
                        "link": None,
                        "approval_id": reject_id,
                    }
                ],
            )
        )
        db.commit()
    finally:
        db.close()

    rejected = client.post(f"/api/ai/approvals/{reject_id}/reject", json={"session_id": sid})
    assert rejected.status_code == 200, rejected.text
    reject_result = rejected.json()
    assert reject_result["ok"] is True and reject_result["status"] == "cancelled"
    assert client.get(f"/api/projects/{project['id']}").status_code == 200
    detail = client.get(f"/api/ai/sessions/{sid}").json()
    trace = next(t for m in detail["messages"] for t in m["tool_trace"] if t.get("approval_id") == reject_id)
    assert trace["status"] == "cancelled"

    # 不存在的审批返回 404
    missing = client.post("/api/ai/approvals/apr_not_exists/approve", json={"session_id": sid})
    assert missing.status_code == 404

    # 清理测试数据
    assert client.delete(f"/api/projects/{project['id']}").status_code == 204
    assert client.delete(f"/api/ai/sessions/{sid}").status_code == 204
