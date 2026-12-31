import asyncio
import json
from collections.abc import AsyncIterator

from fastapi import APIRouter, Depends, Query, Request, Response
from fastapi.responses import StreamingResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from .. import auth, models, schemas
from ..database import SessionLocal, get_db
from ..services import ai_runs, approvals, audit, llm_agent, local_agent, ops
from ..services.ai_tools import execute_tool
from ..services.llm_agent import test_llm_connection
from ..utils import utcnow

router = APIRouter(prefix="/api/ai", tags=["AI 助手"])

SSE_HEADERS = {"Cache-Control": "no-cache", "Connection": "keep-alive", "X-Accel-Buffering": "no"}


def _sse(event: str, data: dict, event_id: int | None = None) -> str:
    prefix = f"id: {event_id}\n" if event_id is not None else ""
    return f"{prefix}event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


def _session_out(s: models.AISession, message_count: int | None = None) -> schemas.SessionOut:
    return schemas.SessionOut(
        id=s.id,
        title=s.title,
        created_at=s.created_at,
        updated_at=s.updated_at,
        message_count=len(s.messages) if message_count is None else message_count,
    )


def _message_count(db: Session, session_id: int) -> int:
    return int(
        db.scalar(select(func.count(models.AIMessage.id)).where(models.AIMessage.session_id == session_id))
        or 0
    )


def _get_session(db: Session, session_id: int, owner_id: int, *, with_messages: bool = False) -> models.AISession:
    """按需加载会话消息：仅会话详情需要完整消息，其余场景不加载消息列表。"""
    stmt = select(models.AISession).where(models.AISession.id == session_id, models.AISession.user_id == owner_id)
    if with_messages:
        stmt = stmt.options(selectinload(models.AISession.messages))
    session = db.scalars(stmt).first()
    if session is None:
        raise ops.OpError(f"会话 #{session_id} 不存在", 404)
    return session


@router.get("/status", response_model=schemas.AIStatusOut, summary="AI 运行状态", description="返回当前是模型模式还是本地模式，以及使用的模型与提供方。")
def ai_status(db: Session = Depends(get_db)):
    return ops.ai_status_out(db)


@router.get("/sessions", response_model=list[schemas.SessionOut], summary="会话列表（仅当前登录成员）")
def list_sessions(db: Session = Depends(get_db)):
    me = ops.get_current_user(db)
    # 只聚合消息条数，不加载消息内容
    count_subq = (
        select(models.AIMessage.session_id.label("session_id"), func.count(models.AIMessage.id).label("message_count"))
        .group_by(models.AIMessage.session_id)
        .subquery()
    )
    rows = db.execute(
        select(models.AISession, func.coalesce(count_subq.c.message_count, 0))
        .outerjoin(count_subq, count_subq.c.session_id == models.AISession.id)
        .where(models.AISession.user_id == me.id)
        .order_by(models.AISession.updated_at.desc(), models.AISession.id.desc())
    ).all()
    return [_session_out(session, int(count or 0)) for session, count in rows]


@router.post("/sessions", response_model=schemas.SessionOut, status_code=201, summary="新建会话")
def create_session(payload: schemas.SessionCreate | None = None, db: Session = Depends(get_db)):
    me = ops.get_current_user(db)
    session = models.AISession(user_id=me.id, title=(payload.title if payload and payload.title else "新对话"))
    db.add(session)
    audit.record(db, action="新建 AI 会话", category="ai", detail=f"「{session.title}」", commit=False)
    db.commit()
    db.refresh(session)
    return _session_out(session, 0)


@router.get("/sessions/{session_id}", response_model=schemas.SessionDetail, summary="会话详情（含历史消息）")
def get_session(session_id: int, db: Session = Depends(get_db)):
    session = _get_session(db, session_id, ops.get_current_user(db).id, with_messages=True)
    return schemas.SessionDetail(
        id=session.id,
        title=session.title,
        created_at=session.created_at,
        updated_at=session.updated_at,
        message_count=len(session.messages),
        messages=[schemas.AIMessageOut.model_validate(m) for m in session.messages],
    )


@router.patch("/sessions/{session_id}", response_model=schemas.SessionOut, summary="重命名会话")
def rename_session(session_id: int, payload: schemas.SessionUpdate, db: Session = Depends(get_db)):
    session = _get_session(db, session_id, ops.get_current_user(db).id)
    session.title = payload.title.strip() or "新对话"
    session.updated_at = utcnow()
    audit.record(db, action="重命名 AI 会话", category="ai", detail=f"会话 #{session_id} →「{session.title}」", commit=False)
    db.commit()
    return _session_out(session, _message_count(db, session_id))


@router.delete("/sessions/{session_id}", status_code=204, summary="删除会话")
def delete_session(session_id: int, db: Session = Depends(get_db)):
    session = _get_session(db, session_id, ops.get_current_user(db).id)
    audit.record(db, action="删除 AI 会话", category="ai", detail=f"会话 #{session_id}「{session.title}」", commit=False)
    db.delete(session)
    db.commit()
    return Response(status_code=204)


@router.post(
    "/chat",
    summary="发起对话（SSE 流式）",
    description=(
        "以 Server-Sent Events 返回（每条事件带 id 序号）：session（会话信息含 run_id）、delta（文本增量）、"
        "tool_start / tool_result（工具调用时间线）、suggestions（快捷回复建议）、error、cancelled（用户取消，保留部分回复）、"
        "done（最终消息已持久化）。生成在后台任务中执行，客户端断开不会中止生成，可用 run_id 通过 /api/ai/runs/{run_id}/stream 重连。"
        "未配置模型 Key 时自动使用内置本地模式；已配置时使用 OpenAI 兼容模型进行工具调用。"
    ),
    responses={200: {"content": {"text/event-stream": {}}}},
)
async def chat(payload: schemas.ChatRequest, db: Session = Depends(get_db)):
    owner_id = ops.get_current_user(db).id
    if payload.session_id is not None:
        session = _get_session(db, payload.session_id, owner_id)
    else:
        session = models.AISession(user_id=owner_id, title="新对话")
        db.add(session)
        db.flush()

    # 只取最近 40 条消息作为对话上下文，避免长会话每次加载全部历史消息
    recent_messages = list(
        db.scalars(
            select(models.AIMessage)
            .where(models.AIMessage.session_id == session.id)
            .order_by(models.AIMessage.id.desc())
            .limit(40)
        ).all()
    )
    recent_messages.reverse()
    history = [
        {"role": m.role, "content": m.content}
        for m in recent_messages
        if m.content and m.role in ("user", "assistant")
    ]
    first_user_message = (
        int(
            db.scalar(
                select(func.count(models.AIMessage.id)).where(
                    models.AIMessage.session_id == session.id,
                    models.AIMessage.role == "user",
                )
            )
            or 0
        )
        == 0
    )
    if first_user_message or session.title in ("新对话", "", None):
        title = " ".join(payload.message.strip().split())
        session.title = (title[:22] + "…") if len(title) > 22 else (title or "新对话")

    user_msg = models.AIMessage(session_id=session.id, role="user", content=payload.message, tool_trace=[], created_at=utcnow())
    db.add(user_msg)
    session.updated_at = utcnow()
    cfg = ops.effective_ai_config(db)
    if cfg["api_key"]:
        # 切换到模型模式后清理本地向导状态，避免残留流程影响自由对话（保留待审批动作）
        session.context = approvals.preserve_pending(session.context)
    audit.record(
        db,
        action="AI 对话",
        category="ai",
        detail=f"会话 #{session.id}：{payload.message.strip()[:80]}",
        commit=False,
    )
    db.commit()
    session_id = session.id
    session_title = session.title
    context = payload.context.model_dump() if payload.context else None

    run = ai_runs.create_run(session_id, owner_id)
    run.task = asyncio.create_task(
        _run_chat_generation(
            run,
            cfg=dict(cfg),
            history=history,
            message=payload.message,
            context=context,
            session_id=session_id,
            session_title=session_title,
            owner_id=owner_id,
        )
    )

    async def event_stream():
        # 客户端断开时仅停止当前订阅，后台任务继续执行，可用 run_id 重连
        async for seq, name, data in ai_runs.follow(run, after=0):
            yield _sse(name, data, seq)

    return StreamingResponse(event_stream(), media_type="text/event-stream", headers=SSE_HEADERS)


async def _run_chat_generation(
    run: ai_runs.RunState,
    *,
    cfg: dict,
    history: list[dict[str, str]],
    message: str,
    context: dict | None,
    session_id: int,
    session_title: str,
    owner_id: int,
) -> None:
    """后台执行对话生成：与 HTTP 连接解耦；取消时保留部分回复并写入取消记录。"""
    stream_db = SessionLocal()
    text_parts: list[str] = []
    reasoning_parts: list[str] = []
    tool_trace: list[dict] = []
    error_message: str | None = None
    final_status = "error"
    try:
        await ai_runs.emit(
            run,
            "session",
            {
                "session_id": session_id,
                "run_id": run.run_id,
                "title": session_title,
                "mode": "llm" if cfg["api_key"] else "local",
            },
        )
        current_session = _get_session(stream_db, session_id, owner_id)
        generator = (
            llm_agent.run_llm_agent(stream_db, cfg, history, message, context, current_session)
            if cfg["api_key"]
            else local_agent.run_local_agent(stream_db, current_session, history, message, context)
        )
        try:
            async for event in generator:
                name = event.get("event")
                data = event.get("data") or {}
                if name == "_context":
                    approvals.merge_flow_context(current_session, data or {})
                    stream_db.commit()
                    continue
                if name == "delta":
                    text_parts.append(data.get("text", ""))
                elif name == "reasoning_delta":
                    reasoning_parts.append(data.get("text", ""))
                elif name == "tool_start":
                    tool_trace.append(
                        {
                            "id": data.get("id"),
                            "name": data.get("name"),
                            "label": data.get("label"),
                            "arguments": data.get("arguments") or {},
                            "status": "running",
                            "summary": "",
                            "link": None,
                        }
                    )
                elif name == "approval_required":
                    trace = next((t for t in tool_trace if t["id"] == data.get("id")), None)
                    if trace is None:
                        trace = {
                            "id": data.get("id"),
                            "name": data.get("name"),
                            "label": data.get("label"),
                            "arguments": data.get("arguments") or {},
                        }
                        tool_trace.append(trace)
                    trace["status"] = "pending"
                    trace["summary"] = data.get("preview", "")
                    trace["approval_id"] = data.get("approval_id")
                    trace["arguments"] = data.get("arguments") or trace.get("arguments") or {}
                elif name == "tool_result":
                    trace = next((t for t in tool_trace if t["id"] == data.get("id")), None)
                    if trace is None:
                        trace = {"id": data.get("id"), "name": data.get("name"), "label": data.get("label"), "arguments": data.get("arguments") or {}}
                        tool_trace.append(trace)
                    trace["status"] = "success" if data.get("ok") else "error"
                    trace["summary"] = data.get("summary", "")
                    trace["link"] = data.get("link")
                    if data.get("arguments") is not None:
                        trace["arguments"] = data.get("arguments")
                    trace.pop("ok", None)
                elif name == "error":
                    error_message = data.get("message") or "AI 服务调用失败"
                await ai_runs.emit(run, name, data)
        except asyncio.CancelledError:
            # 用户取消：保留已生成内容与工具轨迹，持久化 cancelled 消息并写入取消日志
            task = asyncio.current_task()
            if task is not None and hasattr(task, "uncancel"):
                task.uncancel()
            aclose = getattr(generator, "aclose", None)
            if aclose is not None:
                try:
                    await aclose()
                except Exception:
                    pass
            stream_db.rollback()
            partial = "".join(text_parts).strip()
            for trace in tool_trace:
                if trace.get("status") == "running":
                    trace["status"] = "cancelled"
            current_session = _get_session(stream_db, session_id, owner_id)
            current_session.updated_at = utcnow()
            if current_session.title in ("新对话", "", None):
                current_session.title = session_title
            assistant_msg = models.AIMessage(
                session_id=session_id,
                role="assistant",
                content=partial,
                reasoning_content="".join(reasoning_parts).strip(),
                tool_trace=tool_trace,
                status="cancelled",
                created_at=utcnow(),
            )
            stream_db.add(assistant_msg)
            stream_db.commit()
            stream_db.refresh(assistant_msg)
            audit.record(
                stream_db,
                action="取消 AI 对话",
                category="ai",
                detail=f"会话 #{session_id} · 已取消并保留部分回复（{len(partial)} 字）",
                user_id=owner_id,
                commit=True,
            )
            final_status = "cancelled"
            await ai_runs.emit(
                run,
                "cancelled",
                {
                    "session_id": session_id,
                    "run_id": run.run_id,
                    "title": current_session.title,
                    "reason": "cancelled",
                    "message": schemas.AIMessageOut.model_validate(assistant_msg).model_dump(mode="json"),
                },
            )
            return

        content = "".join(text_parts).strip()
        if not content:
            if error_message:
                content = f"抱歉，AI 服务暂时不可用：{error_message}"
            else:
                content = "已完成操作，结果已同步到页面。"
            await ai_runs.emit(run, "delta", {"text": content})

        current_session.updated_at = utcnow()
        if current_session.title in ("新对话", "", None):
            current_session.title = session_title
        assistant_msg = models.AIMessage(
            session_id=session_id,
            role="assistant",
            content=content,
            reasoning_content="".join(reasoning_parts).strip(),
            tool_trace=tool_trace,
            status="completed",
            created_at=utcnow(),
        )
        stream_db.add(assistant_msg)
        stream_db.commit()
        stream_db.refresh(assistant_msg)
        final_status = "done"
        await ai_runs.emit(
            run,
            "done",
            {
                "session_id": session_id,
                "run_id": run.run_id,
                "title": current_session.title,
                "message": schemas.AIMessageOut.model_validate(assistant_msg).model_dump(mode="json"),
            },
        )
    except Exception as exc:  # 后台任务异常：通过事件流告知前端
        stream_db.rollback()
        final_status = "error"
        message_text = f"服务内部错误：{str(exc)[:200]}"
        await ai_runs.emit(run, "error", {"message": message_text})
        await ai_runs.emit(run, "done", {"session_id": session_id, "run_id": run.run_id, "title": session_title, "error": True})
    finally:
        stream_db.close()
        await ai_runs.finish(run, final_status, error=error_message or "")


@router.get("/runs/{run_id}", response_model=schemas.RunStatusOut, summary="查询 AI 对话运行状态", description="用于断线重连：返回运行状态（running / done / cancelled / error）与已产出事件的最大序号。")
def get_run_status(run_id: str, db: Session = Depends(get_db)):
    owner_id = ops.get_current_user(db).id
    run = ai_runs.get_run(run_id, owner_id)
    if run is None:
        raise ops.OpError("运行记录不存在或已过期", 404)
    return schemas.RunStatusOut(run_id=run.run_id, session_id=run.session_id, status=run.status, last_seq=run.last_seq)


@router.get(
    "/runs/{run_id}/stream",
    summary="重连 AI 对话事件流（SSE）",
    description="断线重连：从 after 序号之后（或 Last-Event-ID 请求头）继续回放 / 订阅事件；后台生成继续执行，结束后自动关闭流。",
)
async def stream_run(run_id: str, request: Request, after: int = Query(0, ge=0), db: Session = Depends(get_db)):
    owner_id = ops.get_current_user(db).id
    run = ai_runs.get_run(run_id, owner_id)
    if run is None:
        raise ops.OpError("运行记录不存在或已过期", 404)
    header_after = (request.headers.get("last-event-id") or "").strip()
    start = after
    if header_after.isdigit():
        start = max(start, int(header_after))

    async def event_stream():
        async for seq, name, data in ai_runs.follow(run, after=start):
            yield _sse(name, data, seq)

    return StreamingResponse(event_stream(), media_type="text/event-stream", headers=SSE_HEADERS)


@router.post(
    "/runs/{run_id}/cancel",
    response_model=schemas.RunCancelOut,
    summary="取消进行中的 AI 对话",
    description="取消后台生成并保留已生成的部分回复（消息状态 status=cancelled），写入操作日志「取消 AI 对话」；若运行已结束则直接返回当前状态。",
)
async def cancel_run(run_id: str, db: Session = Depends(get_db)):
    owner_id = ops.get_current_user(db).id
    run = ai_runs.get_run(run_id, owner_id)
    if run is None:
        raise ops.OpError("运行记录不存在或已过期", 404)
    audit.mark_recorded()
    if not run.done:
        run.cancel_requested = True
        if run.task is not None and not run.task.done():
            run.task.cancel()
        await ai_runs.wait_done(run, timeout=5.0)
    return schemas.RunCancelOut(ok=True, run_id=run_id, status=run.status)


@router.post("/approvals/{approval_id}/approve", response_model=schemas.ApprovalResult, summary="确认执行待审批的 AI 工具动作", description="高风险 AI 工具（删除、批量拆解）在对话中暂停后，由用户点击确认执行。参数由服务端保存，前端只回传会话与审批 ID。")
def approve_tool_action(approval_id: str, payload: schemas.ApprovalDecisionRequest, db: Session = Depends(get_db)):
    owner_id = ops.get_current_user(db).id
    session = _get_session(db, payload.session_id, owner_id)
    pending = approvals.pop_pending(db, session, approval_id)
    if pending is None:
        raise ops.OpError("审批不存在或已过期，请重新发起操作", 404)
    result = execute_tool(db, pending.get("tool", ""), pending.get("args") or {}, approved=True)
    ok = bool(result.get("ok"))
    summary = result.get("summary", "")
    link = result.get("link")
    approvals.update_trace(db, session, approval_id, status="success" if ok else "error", summary=summary, link=link)
    audit.record(
        db,
        action="确认执行 AI 操作",
        category="ai",
        detail=f"{pending.get('tool', '')} · {summary}",
    )
    return schemas.ApprovalResult(ok=ok, status="success" if ok else "error", summary=summary, link=link)


@router.post("/approvals/{approval_id}/reject", response_model=schemas.ApprovalResult, summary="取消待审批的 AI 工具动作", description="放弃执行高风险 AI 工具，不修改任何数据。")
def reject_tool_action(approval_id: str, payload: schemas.ApprovalDecisionRequest, db: Session = Depends(get_db)):
    owner_id = ops.get_current_user(db).id
    session = _get_session(db, payload.session_id, owner_id)
    pending = approvals.pop_pending(db, session, approval_id)
    if pending is None:
        raise ops.OpError("审批不存在或已过期，请重新发起操作", 404)
    summary = "已取消，未执行任何操作"
    approvals.update_trace(db, session, approval_id, status="cancelled", summary=summary)
    audit.record(
        db,
        action="取消 AI 待审批操作",
        category="ai",
        detail=str(pending.get("tool", "")),
    )
    return schemas.ApprovalResult(ok=True, status="cancelled", summary=summary)


@router.get("/settings", response_model=schemas.AISettingsOut, dependencies=[Depends(auth.require_admin)], summary="读取模型设置（仅管理员）", description="仅管理员可用。API Key 永不回显明文，只返回掩码与来源；所有成员共用这一份全局模型配置。")
def get_ai_settings(db: Session = Depends(get_db)):
    return ops.ai_settings_out(db)


@router.put("/settings", response_model=schemas.AISettingsOut, dependencies=[Depends(auth.require_admin)], summary="保存模型设置（仅管理员）", description="仅管理员可用。支持 DeepSeek、OpenAI 及任何 OpenAI 兼容服务；保存后所有成员默认使用该模型；清除 Key 后回退本地模式（或环境变量 Key）。")
def update_ai_settings(payload: schemas.AISettingsUpdate, db: Session = Depends(get_db)):
    return ops.update_ai_settings(db, payload.model_dump(exclude_unset=True))


@router.post("/settings/test", dependencies=[Depends(auth.require_admin)], summary="测试模型连接（仅管理员）", description="仅管理员可用。使用已保存配置与本次传入的临时配置发起一次最小请求，不保存设置。")
async def test_ai_settings(payload: schemas.AISettingsUpdate, db: Session = Depends(get_db)):
    cfg = ops.effective_ai_config(db)
    base_url = (payload.base_url or cfg["base_url"]).strip().rstrip("/")
    model = (payload.model or cfg["model"]).strip()
    api_key = (payload.api_key or "").strip() or cfg["api_key"]
    reasoning_effort = payload.reasoning_effort if payload.reasoning_effort is not None else cfg["reasoning_effort"]
    if not base_url.startswith(("http://", "https://")):
        return {"ok": False, "message": "Base URL 需以 http:// 或 https:// 开头"}
    if not api_key:
        return {"ok": False, "message": "尚未填写 API Key，无法测试连接。"}
    ok, message = await test_llm_connection(
        {"base_url": base_url, "model": model, "api_key": api_key, "reasoning_effort": reasoning_effort}
    )
    audit.record(
        db,
        action="测试模型连接",
        category="ai",
        detail=f"{model} · {'成功' if ok else '失败'}：{message[:120]}",
    )
    return {"ok": ok, "message": message}


@router.get("/tokens", response_model=list[schemas.TokenOut], summary="API 令牌列表")
def list_tokens(db: Session = Depends(get_db)):
    return [ops.token_out(t) for t in ops.list_tokens(db)]


@router.post("/tokens", response_model=schemas.TokenCreated, status_code=201, summary="创建 API 令牌", description="完整令牌只在创建时返回一次，服务端仅保存哈希。")
def create_token(payload: schemas.TokenCreate, db: Session = Depends(get_db)):
    token, raw = ops.create_token(db, payload.name, created_by_id=ops.get_current_user(db).id)
    base = ops.token_out(token)
    return schemas.TokenCreated(**base.model_dump(), token=raw)


@router.delete("/tokens/{token_id}", status_code=204, summary="撤销 API 令牌", description="撤销立即生效，旧令牌再次请求 Agent API 将返回 401。")
def revoke_token(token_id: int, db: Session = Depends(get_db)):
    ops.revoke_token(db, token_id)
    return Response(status_code=204)
