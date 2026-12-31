"""AI 对话 SSE 断线重连（run 回放）与取消记录测试。"""

import asyncio
import json

from app import models
from app.database import SessionLocal
from app.routers.ai import _run_chat_generation
from app.services import ai_runs, local_agent
from app.utils import utcnow


def _login(client, phone: str, password: str = "123456") -> dict[str, str]:
    resp = client.post("/api/auth/login", json={"phone": phone, "password": password})
    assert resp.status_code == 200, resp.text
    return {"Authorization": f"Bearer {resp.json()['token']}"}


def _parse_sse(text: str) -> list[tuple[int | None, str, dict]]:
    events: list[tuple[int | None, str, dict]] = []
    for block in text.replace("\r\n", "\n").split("\n\n"):
        if not block.strip():
            continue
        name = "message"
        event_id: int | None = None
        data_lines: list[str] = []
        for line in block.split("\n"):
            if line.startswith("id:"):
                raw = line[3:].strip()
                if raw.isdigit():
                    event_id = int(raw)
            elif line.startswith("event:"):
                name = line[6:].strip()
            elif line.startswith("data:"):
                data_lines.append(line[5:].lstrip())
        if data_lines:
            events.append((event_id, name, json.loads("\n".join(data_lines))))
    return events


def test_ai_run_events_replay_and_owner_isolation(client):
    resp = client.post("/api/ai/chat", json={"message": "查看我的任务"})
    assert resp.status_code == 200, resp.text
    events = _parse_sse(resp.text)
    names = [name for _, name, _ in events]
    assert "session" in names and "done" in names

    # 每条事件带连续 id，用于断线重连游标
    ids = [event_id for event_id, _, _ in events]
    assert all(x is not None for x in ids)
    assert ids == list(range(1, len(events) + 1))

    session_event = next(data for _, name, data in events if name == "session")
    run_id = session_event.get("run_id")
    sid = session_event["session_id"]
    assert isinstance(run_id, str) and run_id.startswith("run_")

    status = client.get(f"/api/ai/runs/{run_id}").json()
    assert status["run_id"] == run_id
    assert status["session_id"] == sid
    assert status["status"] == "done"
    assert status["last_seq"] == len(events)

    # 从头回放事件流（模拟刷新后重连）
    replay = client.get(f"/api/ai/runs/{run_id}/stream", params={"after": 0})
    assert replay.status_code == 200
    replay_events = _parse_sse(replay.text)
    assert [e[1] for e in replay_events] == names
    assert [e[0] for e in replay_events] == ids

    # 从中间重连：只返回 seq > after 的事件（同时支持 Last-Event-ID）
    mid = 2
    partial = client.get(
        f"/api/ai/runs/{run_id}/stream",
        params={"after": mid},
        headers={"Last-Event-ID": str(mid)},
    )
    partial_events = _parse_sse(partial.text)
    assert partial_events == replay_events[mid:]

    # 已结束的运行调用取消返回当前状态
    cancel = client.post(f"/api/ai/runs/{run_id}/cancel")
    assert cancel.status_code == 200
    assert cancel.json()["status"] == "done"

    # 其他成员无法访问 / 取消他人的运行（按成员隔离）
    member = _login(client, "13800000002")
    assert client.get(f"/api/ai/runs/{run_id}", headers=member).status_code == 404
    assert client.get(f"/api/ai/runs/{run_id}/stream", headers=member).status_code == 404
    assert client.post(f"/api/ai/runs/{run_id}/cancel", headers=member).status_code == 404

    assert client.delete(f"/api/ai/sessions/{sid}").status_code == 204


def test_ai_chat_cancel_persists_partial_reply_and_audit(client, monkeypatch):
    async def slow_agent(db, session, history, message, context):
        yield {"event": "delta", "data": {"text": "部分回复"}}
        await asyncio.sleep(30)
        yield {"event": "delta", "data": {"text": "继续完成"}}

    monkeypatch.setattr(local_agent, "run_local_agent", slow_agent)

    async def scenario() -> int:
        db = SessionLocal()
        try:
            session = models.AISession(user_id=1, title="取消测试会话")
            db.add(session)
            db.commit()
            db.refresh(session)
            sid = session.id
            db.add(
                models.AIMessage(
                    session_id=sid,
                    role="user",
                    content="慢速回复",
                    tool_trace=[],
                    created_at=utcnow(),
                )
            )
            db.commit()
        finally:
            db.close()

        run = ai_runs.create_run(sid, owner_id=1)
        cfg = {"api_key": "", "base_url": "", "model": "", "reasoning_effort": ""}
        run.task = asyncio.create_task(
            _run_chat_generation(
                run,
                cfg=cfg,
                history=[],
                message="慢速回复",
                context=None,
                session_id=sid,
                session_title="取消测试会话",
                owner_id=1,
            )
        )
        events: list[tuple[int, str, dict]] = []
        async for seq, name, data in ai_runs.follow(run, after=0):
            events.append((seq, name, data))
            if name == "delta" and data.get("text") == "部分回复":
                # 模拟用户点击“停止生成”：取消后台任务并等待部分回复落库
                run.cancel_requested = True
                assert run.task is not None
                run.task.cancel()
                await ai_runs.wait_done(run, timeout=5.0)

        names = [name for _, name, _ in events]
        assert "cancelled" in names
        cancelled_payload = next(data for _, name, data in events if name == "cancelled")
        msg = cancelled_payload["message"]
        assert msg["status"] == "cancelled"
        assert msg["content"] == "部分回复"
        assert run.status == "cancelled"
        assert run.done
        return sid

    sid = asyncio.run(scenario())

    # 会话详情中保留部分回复并标记 cancelled
    detail = client.get(f"/api/ai/sessions/{sid}").json()
    assistant = [m for m in detail["messages"] if m["role"] == "assistant"][-1]
    assert assistant["status"] == "cancelled"
    assert assistant["content"] == "部分回复"

    # 取消写入操作审计日志
    logs = client.get("/api/audit-logs", params={"category": "ai", "q": "取消 AI 对话", "limit": 10}).json()
    assert any(entry["action"] == "取消 AI 对话" and f"会话 #{sid}" in entry["detail"] for entry in logs["items"])

    assert client.delete(f"/api/ai/sessions/{sid}").status_code == 204
