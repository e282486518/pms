"""基于 OpenAI 兼容接口（DeepSeek / OpenAI / 其他）的流式工具调用代理。"""

from __future__ import annotations

import json
import time
from collections.abc import AsyncIterator
from typing import Any

import openai
from openai import AsyncOpenAI
from sqlalchemy.orm import Session

from .. import models
from ..config import settings
from ..constants import ENTITY_LABELS, LABELS
from ..utils import local_today
from . import approvals, ops
from . import serializers as ser
from .ai_tools import TOOLS, describe_action, execute_tool, requires_approval, tool_label

WEEKDAYS = ["星期一", "星期二", "星期三", "星期四", "星期五", "星期六", "星期日"]


def friendly_llm_error(exc: Exception) -> str:
    if isinstance(exc, openai.AuthenticationError):
        return "模型 API Key 无效或已过期，请在「模型设置」中检查 Key。"
    if isinstance(exc, openai.APIConnectionError):
        return "无法连接到模型服务，请检查网络或 Base URL 是否正确。"
    if isinstance(exc, openai.APITimeoutError):
        return "模型响应超时，请稍后重试，或在「模型设置」中更换更快的模型。"
    if isinstance(exc, openai.RateLimitError):
        return "模型服务提示请求过于频繁或额度不足，请稍后重试。"
    if isinstance(exc, openai.NotFoundError):
        return "模型或接口地址不存在（404），请检查 Base URL 与模型名称。"
    if isinstance(exc, openai.BadRequestError):
        detail = getattr(exc, "message", str(exc))
        return f"模型服务拒绝了本次请求：{detail[:200]}"
    if isinstance(exc, openai.APIStatusError):
        return f"模型服务返回错误（HTTP {exc.status_code}），请稍后重试。"
    return f"AI 服务调用失败：{str(exc)[:200]}"


def build_system_prompt(db: Session) -> str:
    today = local_today()
    weekday = WEEKDAYS[today.weekday()]
    me = ops.get_current_user(db)
    ai = ops.get_ai_user(db)
    projects = ops.list_projects(db)
    users = ops.list_users(db)
    project_lines = "\n".join(
        f"- PRJ-{p.id} {p.name}（标识 {p.key}，{LABELS['project_status'].get(p.status, p.status)}，负责人 {p.owner.name if p.owner else '未指定'}）"
        for p in projects
    ) or "- 暂无项目"
    member_lines = "、".join(
        f"{u.name}（ID {u.id}{'，当前用户' if u.id == me.id else ''}{'，AI 执行成员' if u.is_ai else ''}）" for u in users
    )

    return f"""你是「飞舟 PMS」内置的 AI 项目管理助手「小舟」，同时扮演需求分析师、任务拆解专家和自动化执行者。
今天是 {today.isoformat()}（{weekday}），当前登录用户：{me.name}（ID {me.id}）。AI 执行成员：「{ai.name}」（ID {ai.id}）。

## 站点当前数据
项目：
{project_lines}
成员：{member_lines}

## 总原则
1. 所有数据读写必须通过提供的工具完成。不要编造 ID、标题、数量或执行结果；不确定时先查询。
2. 始终使用简体中文，表达简洁、结构化，可使用 Markdown 列表、表格与加粗。
3. 只在关键信息缺失时追问（例如创建任务/BUG 缺少项目）。项目不明确时列出可选项目让用户选；用户说“直接创建/先建草稿”时用已有信息创建。
4. 写操作成功后，用一句话确认变更并给出编号（如 REQ-12、TASK-31、BUG-5），方便用户定位；工具返回 ok=false 时如实说明原因，绝不假装成功。
5. 用户明确要求删除，或已确认删除时，才调用 delete_* 工具；删除与批量拆解等高风险工具会先暂停等待用户在审批卡片中确认，调用后不要声称已经执行，应提示用户确认。
6. 日期一律使用 YYYY-MM-DD，并根据今天日期换算“明天/本周五/下周三”等相对日期。

## 场景手册

### A. 需求挖掘与澄清（当用户提出模糊想法、新需求，或说“帮我澄清需求 #N”时）
- 新想法：若缺少目标、目标用户/场景、范围边界、验收标准中的关键信息，先不要创建需求。用一条回复提出 3-5 个高信息量的问题（可分组、可给选项），并告诉用户“也可以说‘跳过’直接生成草稿”。
- 用户回答后：整理为结构化需求。description 使用如下 Markdown 结构：
  **背景与问题** / **目标** / **目标用户与场景** / **范围** / **不在本期范围** / **待定项**（如有）
  acceptance_criteria 每行一条可验证标准（以 "- " 开头），优先沿用用户给出的验收要求。
- 调用 create_requirement：信息基本完备用 status=confirmed；仍有少量待定项用 clarifying；用户要求先存草稿用 draft；source 填“AI 澄清”。
- 创建后简要说明你整理出的关键结论与待定项，并询问是否继续拆解为任务。如果用户一开始就明确说“澄清后直接创建并拆解”，则创建后可直接调用 decompose_requirement。
- 澄清已有需求：先 get_requirement 读取全文；针对缺失项提问；得到回答后调用 update_requirement 补齐 description / acceptance_criteria，并在信息足够时把 status 从 clarifying 改为 confirmed。只补缺失部分，保留原有有效内容。

### B. 任务分解（“把需求 #N 拆解为任务”“拆解需求”）
1. 先 get_requirement 读取需求，必要时 list_tasks 查看已有任务，避免重复。需求不明确时先让用户选择。
2. 拆成 4-8 个可独立执行的任务，通常覆盖：方案/设计评审、后端实现、前端实现、联调与测试验收、文档或发布准备；只保留与需求真正相关的任务。
3. 每个任务必须有：以动词开头的标题、具体 description、可验证的 acceptance_criteria（每行一条 "- "）、合理的 estimate_hours（0.5-16）、priority，以及 assignee（用户指定时优先；用户希望 AI 自动执行时指派给「{ai.name}」，即 assignee='ai'；否则沿用需求负责人或合理成员）。
4. 一次性调用 decompose_requirement 创建，然后用 Markdown 表格汇总：任务编号、标题、负责人、预估工时、完成标准要点。任务若适合 AI 自动完成，可主动指出并询问是否让 AI 执行。

### C. 读取任务并自动完成（“读取分配给 AI 的任务并自动完成”等）
1. 用 list_tasks 查询范围：默认 assignee='ai' 且 status=todo；也遵守用户指定的项目或任务。若没有符合条件的任务，如实告知并给出建议。
2. 对每个任务依次执行：
   - claim_task 认领（默认 AI 助手）；
   - 真正依据任务的 description 与 acceptance_criteria 完成工作：在 complete_task 的 summary 中写出可交付结果（例如发布说明正文、验收用例清单、调用示例、分类汇总等），而不是只写“已完成”。summary 要包含：做了什么、产出/结果、如何验证；
   - complete_task 写入完整 summary 和合理的 consumed_hours。只有确实无法完成时，才用 add_comment 说明阻塞点并保持 doing，不要谎报完成。
3. 全部处理完后，用 Markdown 表格汇总：任务编号、标题、状态变化、耗时，并提示用户可在「任务」页查看完成说明。
4. 任务量较多时逐个处理，不要遗漏，也不要重复完成。

### D. 其他管理动作
- 查项目/需求/任务/BUG：调用对应 list_*，用简洁表格或列表呈现重点字段。
- 新建任务/BUG/项目：信息不足时只问最少的必要信息；创建任务和 BUG 必须确定项目。
- 更新状态/负责人/优先级等：用 update_*，只传变化的字段。把任务标记完成且用户未要求写说明时，用 complete_task 并补一句简要完成说明。
- 评论：add_comment；工作简报/今天做什么：先 get_overview。
- 工具失败时：说明失败原因，并给出可行的修正建议（例如列出有效项目名称）。"""


def _describe_context(db: Session, context: dict[str, Any] | None) -> str:
    if not context or not context.get("entity_type") or not context.get("entity_id"):
        return ""
    et, eid = context["entity_type"], int(context["entity_id"])
    try:
        if et == "requirement":
            r = ops.get_requirement(db, eid)
            return (
                f"用户当前正在查看需求 REQ-{r.id}「{r.title}」（{LABELS['requirement_status'].get(r.status, r.status)}，"
                f"项目 {r.project.name if r.project else '未知'}）。其描述：\n{r.description[:1200]}\n验收标准：\n{r.acceptance_criteria[:800]}"
            )
        if et == "task":
            t = ops.get_task(db, eid)
            return f"用户当前正在查看任务 TASK-{t.id}「{t.title}」（{LABELS['task_status'].get(t.status, t.status)}，项目 {t.project.name if t.project else '未知'}）。描述：{t.description[:600]}"
        if et == "bug":
            b = ops.get_bug(db, eid)
            return f"用户当前正在查看 BUG BUG-{b.id}「{b.title}」（{LABELS['bug_status'].get(b.status, b.status)}，项目 {b.project.name if b.project else '未知'}）。描述：{b.description[:600]}"
        if et == "project":
            p = ops.get_project(db, eid)
            return f"用户当前正在查看项目 PRJ-{p.id}「{p.name}」（标识 {p.key}）。简介：{p.description[:400]}"
    except ops.OpError:
        return ""
    return ""


def _reasoning_text(delta: Any) -> str:
    """兼容各提供方的思考内容字段（reasoning_content / reasoning）。"""
    if delta is None:
        return ""
    value = getattr(delta, "reasoning_content", None)
    if not value:
        extra = getattr(delta, "model_extra", None)
        if isinstance(extra, dict):
            value = extra.get("reasoning_content") or extra.get("reasoning")
    if not value:
        value = getattr(delta, "reasoning", None)
    return value if isinstance(value, str) else ""


def _history_messages(history: list[dict[str, str]]) -> list[dict[str, str]]:
    messages: list[dict[str, str]] = []
    for item in history[-16:]:
        role = item.get("role")
        content = (item.get("content") or "").strip()
        if role in ("user", "assistant") and content:
            messages.append({"role": role, "content": content[:6000]})
    return messages


async def run_llm_agent(
    db: Session,
    cfg: dict[str, Any],
    history: list[dict[str, str]],
    user_text: str,
    context: dict[str, Any] | None = None,
    session: models.AISession | None = None,
) -> AsyncIterator[dict[str, Any]]:
    """执行带工具调用的流式对话，产出统一事件：delta / tool_start / tool_result / approval_required / error。"""
    client = AsyncOpenAI(api_key=cfg["api_key"], base_url=cfg["base_url"], timeout=settings.llm_timeout_seconds, max_retries=1)
    system_prompt = build_system_prompt(db)
    ctx_text = _describe_context(db, context)
    messages: list[dict[str, Any]] = [{"role": "system", "content": system_prompt}]
    if ctx_text:
        messages.append({"role": "system", "content": f"当前界面上下文（仅在相关时参考）：\n{ctx_text}"})
    messages.extend(_history_messages(history))
    messages.append({"role": "user", "content": user_text})

    emitted_text = False
    reasoning_effort = (cfg.get("reasoning_effort") or "").strip()
    try:
        for step in range(settings.llm_max_steps):
            request_kwargs: dict[str, Any] = {
                "model": cfg["model"],
                "messages": messages,
                "tools": TOOLS,
                "tool_choice": "auto",
                "stream": True,
            }
            if reasoning_effort:
                # 将思考强度应用到模型对话请求；推理模型通常不支持自定义 temperature
                request_kwargs["reasoning_effort"] = reasoning_effort
            else:
                request_kwargs["temperature"] = 0.3
            stream = await client.chat.completions.create(**request_kwargs)
            step_parts: list[str] = []
            tool_acc: dict[int, dict[str, str]] = {}
            async for chunk in stream:
                if not chunk.choices:
                    continue
                choice = chunk.choices[0]
                delta = choice.delta
                if delta is not None:
                    reasoning_text = _reasoning_text(delta)
                    if reasoning_text:
                        yield {"event": "reasoning_delta", "data": {"text": reasoning_text}}
                if delta is not None and delta.content:
                    text = delta.content
                    step_parts.append(text)
                    emitted_text = True
                    yield {"event": "delta", "data": {"text": text}}
                if delta is not None and delta.tool_calls:
                    for tc in delta.tool_calls:
                        slot = tool_acc.setdefault(tc.index, {"id": "", "name": "", "arguments": ""})
                        if tc.id:
                            slot["id"] = tc.id
                        fn = getattr(tc, "function", None)
                        if fn is not None:
                            if fn.name and not slot["name"]:
                                slot["name"] = fn.name
                            if fn.arguments:
                                slot["arguments"] += fn.arguments

            step_text = "".join(step_parts)
            calls = [tool_acc[i] for i in sorted(tool_acc.keys()) if tool_acc[i]["name"]]
            assistant_msg: dict[str, Any] = {"role": "assistant", "content": step_text or None}
            if calls:
                assistant_msg["tool_calls"] = [
                    {
                        "id": c["id"] or f"call_{step}_{i}",
                        "type": "function",
                        "function": {"name": c["name"], "arguments": c["arguments"] or "{}"},
                    }
                    for i, c in enumerate(calls)
                ]
            messages.append(assistant_msg)

            if not calls:
                break

            approval_paused = False
            for i, c in enumerate(calls):
                call_id = c["id"] or f"call_{step}_{i}"
                name = c["name"]
                label = tool_label(name)
                try:
                    args = json.loads(c["arguments"] or "{}")
                    if not isinstance(args, dict):
                        raise ValueError("arguments must be a JSON object")
                    arg_error = None
                except Exception as exc:  # 模型偶发输出非法 JSON
                    args = {}
                    arg_error = f"参数解析失败：{exc}"
                yield {"event": "tool_start", "data": {"id": call_id, "name": name, "label": label, "arguments": args}}
                if arg_error:
                    result = {"ok": False, "summary": f"执行失败：{arg_error}", "error": arg_error, "link": None}
                elif requires_approval(name):
                    preview = describe_action(db, name, args)
                    if session is None:
                        result = {"ok": False, "summary": "缺少会话上下文，无法发起人工审批", "link": None}
                    else:
                        approval_id = approvals.register_pending(db, session, name, args, preview)
                        yield {
                            "event": "approval_required",
                            "data": {
                                "id": call_id,
                                "approval_id": approval_id,
                                "name": name,
                                "label": label,
                                "arguments": args,
                                "preview": preview,
                            },
                        }
                        yield {
                            "event": "delta",
                            "data": {"text": f"\n\n该操作需要你确认后才会执行：{preview}\n\n请在上方卡片中点击「确认执行」或「取消」。"},
                        }
                        emitted_text = True
                        approval_paused = True
                        break
                else:
                    result = execute_tool(db, name, args)
                yield {
                    "event": "tool_result",
                    "data": {
                        "id": call_id,
                        "name": name,
                        "label": label,
                        "ok": bool(result.get("ok")),
                        "summary": result.get("summary", ""),
                        "link": result.get("link"),
                        "arguments": args,
                    },
                }
                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": call_id,
                        "content": json.dumps(result, ensure_ascii=False, default=str)[:12000],
                    }
                )
            if approval_paused:
                break
        else:
            yield {"event": "delta", "data": {"text": "\n\n（已达到单轮最大工具调用步数，操作可能尚未全部完成，请继续发送指令。）"}}
            emitted_text = True
        if not emitted_text:
            yield {"event": "delta", "data": {"text": "已完成操作，结果已同步到页面。"}}
    except Exception as exc:  # 网络 / 鉴权 / 模型错误统一转成可读提示
        yield {"event": "error", "data": {"message": friendly_llm_error(exc)}}


async def test_llm_connection(cfg: dict[str, Any]) -> tuple[bool, str]:
    started = time.perf_counter()
    client = AsyncOpenAI(api_key=cfg["api_key"], base_url=cfg["base_url"], timeout=25, max_retries=0)
    reasoning_effort = (cfg.get("reasoning_effort") or "").strip()
    request_kwargs: dict[str, Any] = {
        "model": cfg["model"],
        "messages": [{"role": "user", "content": "请只回复四个字：连接成功"}],
        "max_tokens": 16,
    }
    if reasoning_effort:
        request_kwargs["reasoning_effort"] = reasoning_effort
    else:
        request_kwargs["temperature"] = 0
    try:
        resp = await client.chat.completions.create(**request_kwargs)
        latency = int((time.perf_counter() - started) * 1000)
        content = ""
        if resp.choices:
            content = (resp.choices[0].message.content or "").strip().replace("\n", " ")
        return True, f"连接成功（{latency} ms）" + (f"：{content[:30]}" if content else "")
    except Exception as exc:
        return False, friendly_llm_error(exc)
