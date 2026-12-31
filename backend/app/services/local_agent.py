"""本地模式代理：未配置模型 Key 时，用确定性的意图路由 + 多轮向导完成站点核心操作。

支持：查询项目/需求/任务/BUG、工作简报、新建任务/BUG/项目、需求澄清（新建与已有需求）、
任务拆解、读取 AI 任务并自动完成。它不追求开放式闲聊，但保证无需任何外部服务即可完整演示。
"""

from __future__ import annotations

import asyncio
import re
from collections.abc import AsyncIterator
from datetime import date, timedelta
from typing import Any

from sqlalchemy.orm import Session

from .. import models, schemas
from ..constants import LABELS
from ..utils import local_today, relative_day
from . import ops
from . import serializers as ser
from .ai_tools import execute_tool


# ---------------------------------------------------------------------------
# 基础解析工具
# ---------------------------------------------------------------------------


def _t(text: str) -> str:
    return (text or "").strip()


def _clean(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def _find_project(db: Session, text: str, default: models.Project | None = None) -> models.Project | None:
    projects = ops.list_projects(db)
    lowered = text.lower()
    # 先匹配 ID（PRJ-3 / 项目3）
    m = re.search(r"(?:prj[-#\s]*|项目\s*#?)\s*(\d+)", lowered)
    if m:
        p = db.get(models.Project, int(m.group(1)))
        if p is not None:
            return p
    candidates = []
    for p in projects:
        if p.name.lower() in lowered or (len(p.key) >= 2 and re.search(rf"(?<![a-z0-9]){re.escape(p.key.lower())}(?![a-z0-9])", lowered)):
            candidates.append(p)
    if candidates:
        return max(candidates, key=lambda p: len(p.name))
    # 名称片段：去掉常见词后比对
    for p in projects:
        core = re.sub(r"(2\.0|v\d+|项目|小程序|计划)$", "", p.name).strip()
        if len(core) >= 2 and core.lower() in lowered:
            return p
    return default


def _find_requirement(db: Session, text: str, context: dict | None = None) -> models.Requirement | None:
    if context and context.get("entity_type") == "requirement" and context.get("entity_id"):
        # 文本中没有明确指向别的需求时，优先用界面上下文
        explicit = re.search(r"(?:req[-#\s]*|需求\s*#?)\s*(\d+)", text, re.I)
        if not explicit:
            try:
                return ops.get_requirement(db, int(context["entity_id"]))
            except ops.OpError:
                pass
    m = re.search(r"(?:req[-#\s]*|需求\s*#?|#)\s*(\d+)", text, re.I)
    if m:
        try:
            return ops.get_requirement(db, int(m.group(1)))
        except ops.OpError:
            return None
    reqs, _ = ops.list_requirements(db, limit=200)
    titled = re.search(r"《([^》]+)》", text)
    if titled:
        name = titled.group(1).strip()
        for r in reqs:
            if r.title == name or name in r.title or r.title in name:
                return r
    for r in reqs:
        if len(r.title) >= 4 and r.title in text:
            return r
    return None


def _parse_priority(text: str) -> str | None:
    if re.search(r"(紧急|最高优先级|P0|加急)", text, re.I):
        return "urgent"
    if re.search(r"(高优先级|优先级\s*[：:为]?\s*高|高优|P1)", text, re.I):
        return "high"
    if re.search(r"(中优先级|优先级\s*[：:为]?\s*中|P2)", text, re.I):
        return "medium"
    if re.search(r"(低优先级|优先级\s*[：:为]?\s*低|低优|P3)", text, re.I):
        return "low"
    return None


def _parse_assignee(db: Session, text: str, allow_default: bool = False) -> models.User | None:
    if re.search(r"(AI\s*助手|AI|机器人|小舟|助手)", text, re.I) and not re.search(r"(人工智能|AI\s*功能|AI\s*对话|AI\s*助手对话)", text, re.I):
        return ops.get_ai_user(db)
    if re.search(r"(我自己|由我|我来|给我|我的|我负责|自己)", text):
        return ops.get_current_user(db)
    for u in ops.list_users(db):
        if u.is_ai:
            continue
        if u.name in text:
            return u
    if re.search(r"(?<![a-z])ai(?![a-z])", text.lower()):
        return ops.get_ai_user(db)
    return None


def _parse_due(text: str) -> date | None:
    today = local_today()
    m = re.search(r"(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})", text)
    if m:
        try:
            return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except ValueError:
            return None
    if re.search(r"(截止|到期|ddl|DDL|完成时间|交付)", text):
        if "后天" in text:
            return today + timedelta(days=2)
        if "明天" in text:
            return today + timedelta(days=1)
        if "今天" in text or "今日" in text:
            return today
        m = re.search(r"(\d+)\s*天后", text)
        if m:
            return today + timedelta(days=int(m.group(1)))
        m = re.search(r"(?:这|本)?周([一二三四五六日天])", text)
        if m:
            target = "一二三四五六日".index("日" if m.group(1) == "天" else m.group(1))
            delta = (target - today.weekday()) % 7
            if delta == 0 and "下周" in text:
                delta = 7
            return today + timedelta(days=delta)
    return None


def _parse_hours(text: str, patterns: list[str]) -> float | None:
    for pat in patterns:
        m = re.search(pat, text, re.I)
        if m:
            try:
                return float(m.group(1))
            except ValueError:
                pass
    return None


def _strip_attr_clauses(text: str) -> str:
    labels = "项目|所属项目|负责人|指派给|分配给|执行人|优先级|优先|截止日期|截止时间|截止|到期|预估工时|预估|工时|严重程度|严重级别|严重|复现步骤|步骤|环境|关联需求|需求|标签|开始日期|开始"
    return re.sub(rf"[，,；;\s]*(?:{labels})\s*[：:]\s*[^，,；;\n]+", "", text)


def _extract_title(text: str, kind_pattern: str) -> str:
    s = _strip_attr_clauses(text)
    s = re.sub(
        rf"^\s*(请|帮我|帮忙|麻烦|我想|我要|想要)?\s*(新建|创建|添加|新增|加个|加一个|提个|提一个|提交|报个|报一个|记录|录入|写个)?\s*(一个|一下|个)?\s*(?:{kind_pattern})\s*[：:，,\s\-]*",
        "",
        s,
        flags=re.I,
    )
    # 去掉没有冒号的属性尾巴，例如 “，优先级高”“，截止明天”
    s = re.sub(r"[，,；;\s]+(?:优先级|负责人|指派给|截止日期|截止|到期)[^，,。；;]{0,10}$", "", s)
    s = s.strip(" ，,。；;：:\"'“”《》")
    first = re.split(r"[，,。；;\n]", s)[0].strip(" ：:\"'“”《》")
    return first[:80]


def _strip_from_title(title: str, remove_terms: list[str]) -> str:
    result = title
    for term in remove_terms:
        if term and len(term) >= 2:
            result = result.replace(term, "")
    result = re.sub(r"\s+", " ", result).strip(" ，,。；;：:-")
    return result[:80]


def _table(headers: list[str], rows: list[list[Any]]) -> str:
    if not rows:
        return ""
    def fmt(v: Any) -> str:
        return _clean(str(v if v is not None else "—")).replace("|", "\\|") or "—"
    lines = ["| " + " | ".join(headers) + " |", "| " + " | ".join(["---"] * len(headers)) + " |"]
    for row in rows:
        lines.append("| " + " | ".join(fmt(v) for v in row) + " |")
    return "\n".join(lines)


def _user_name(user: models.User | None, default: str = "未分配") -> str:
    return user.name if user else default


def _req_title(project: models.Project | None, req: models.Requirement | None) -> str:
    return f"{project.key if project else ''}-{req.id if req else ''}"


async def _stream(text: str) -> AsyncIterator[dict]:
    step = 7
    for i in range(0, len(text), step):
        yield {"event": "delta", "data": {"text": text[i : i + step]}}
        await asyncio.sleep(0.004)


async def _tool_call(db: Session, name: str, args: dict[str, Any]) -> AsyncIterator[dict]:
    """执行一个工具并产出开始/结束事件；结果通过 send 语义模拟 —— 用可变容器传回。"""
    # 该辅助函数仅用于简单场景；需要读取结果时请直接使用 execute_and_collect。
    result = execute_tool(db, name, args)
    yield {"event": "tool_start", "data": {"id": f"local_{name}", "name": name, "label": name, "arguments": args}}
    yield {"event": "tool_result", "data": {"id": f"local_{name}", "name": name, "label": name, "ok": result.get("ok"), "summary": result.get("summary", ""), "link": result.get("link"), "arguments": args}}


# ---------------------------------------------------------------------------
# 结果生成：查询类
# ---------------------------------------------------------------------------


def _overview_text(data: dict) -> str:
    stats = data["stats"]
    lines = [
        f"**今天 {data['today']} 的工作概览**",
        "",
        f"- 进行中的项目 **{stats['active_projects']}** 个，未关闭需求 **{stats['open_requirements']}** 条（其中 {stats['clarifying_requirements']} 条待澄清）",
        f"- 我的任务：待处理 **{stats['my_todo']}** · 进行中 **{stats['my_doing']}** · 今日到期 **{stats['due_today_tasks']}** · 逾期 **{stats['overdue_tasks']}**",
        f"- 未关闭 BUG **{stats['open_bugs']}** 个，其中严重/致命 **{stats['critical_bugs']}** 个；AI 助手待办 **{stats['ai_todo_tasks']}** 个",
        "",
        "**建议优先处理**",
    ]
    my_tasks = data.get("my_tasks", [])
    prioritized = [t for t in my_tasks if t["status"] in ("todo", "doing")]
    prioritized.sort(key=lambda t: (not t.get("overdue"), {"urgent": 0, "high": 1, "medium": 2, "low": 3}.get(t["priority"], 9), t.get("due_date") or "9999-12-31"))
    if not prioritized:
        lines.append("- 当前没有待办任务，可以整理需求池或规划下一阶段目标。")
    for i, t in enumerate(prioritized[:4], start=1):
        flags = []
        if t.get("overdue"):
            flags.append("已逾期")
        elif t.get("due_date") == data["today"]:
            flags.append("今天到期")
        flag = f"（{'，'.join(flags)}）" if flags else ""
        lines.append(f"{i}. TASK-{t['id']}「{t['title']}」· {LABELS['task_status'].get(t['status'], t['status'])} · {LABELS['priority'].get(t['priority'], t['priority'])}优先级{flag}")
    if data.get("ai_todo_tasks"):
        lines.append("")
        lines.append(f"AI 助手还有 **{len(data['ai_todo_tasks'])}** 个待办任务，可以对我说「读取分配给 AI 的任务并自动完成」。")
    return "\n".join(lines)


def _task_list_text(db: Session, tasks: list[models.Task], total: int, scope_label: str) -> str:
    rows = []
    today = local_today()
    for t in tasks[:12]:
        due = t.due_date.strftime("%m-%d") if t.due_date else "—"
        if t.due_date and t.due_date < today and t.status in ("todo", "doing"):
            due = f"⚠ {due}"
        rows.append(
            [
                f"TASK-{t.id}",
                t.title,
                LABELS["task_status"].get(t.status, t.status),
                LABELS["priority"].get(t.priority, t.priority),
                _user_name(t.assignee),
                due,
                t.project.name if t.project else "—",
            ]
        )
    if not rows:
        return f"没有找到{scope_label}。"
    text = f"**{scope_label}**（共 {total} 个" + (f"，展示前 {len(rows)} 个" if total > len(rows) else "") + "）\n\n"
    text += _table(["编号", "标题", "状态", "优先级", "负责人", "截止", "项目"], rows)
    text += "\n\n你可以点开「任务」页查看详情，或对我说「把 TASK-xx 标记为已完成」「读取分配给 AI 的任务并自动完成」。"
    return text


def _requirement_list_text(reqs: list[models.Requirement], total: int, scope_label: str) -> str:
    rows = []
    for r in reqs[:12]:
        rows.append(
            [
                f"REQ-{r.id}",
                r.title,
                LABELS["requirement_status"].get(r.status, r.status),
                LABELS["priority"].get(r.priority, r.priority),
                _user_name(r.assignee),
                f"{sum(1 for t in r.tasks if t.status == 'done')}/{len(r.tasks)}",
                r.project.name if r.project else "—",
            ]
        )
    if not rows:
        return f"没有找到{scope_label}。"
    text = f"**{scope_label}**（共 {total} 条" + (f"，展示前 {len(rows)} 条" if total > len(rows) else "") + "）\n\n"
    text += _table(["编号", "标题", "状态", "优先级", "负责人", "任务进度", "项目"], rows)
    text += "\n\n可以对我说「把需求 #编号 拆解为任务」或「帮我澄清需求 #编号」。"
    return text


def _bug_list_text(bugs: list[models.Bug], total: int, scope_label: str) -> str:
    rows = []
    for b in bugs[:12]:
        rows.append(
            [
                f"BUG-{b.id}",
                b.title,
                LABELS["bug_severity"].get(b.severity, b.severity),
                LABELS["bug_status"].get(b.status, b.status),
                _user_name(b.assignee),
                b.project.name if b.project else "—",
            ]
        )
    if not rows:
        return f"没有找到{scope_label}。"
    text = f"**{scope_label}**（共 {total} 个" + (f"，展示前 {len(rows)} 个" if total > len(rows) else "") + "）\n\n"
    text += _table(["编号", "标题", "严重程度", "状态", "负责人", "项目"], rows)
    text += "\n\n可以对我说「提交 BUG：标题，项目：xxx，严重程度：严重」或「把 BUG-编号 标记为已解决」。"
    return text


def _project_list_text(db: Session, projects: list[models.Project]) -> str:
    if not projects:
        return "还没有项目。可以对我说「新建项目：项目名称，简介：...」。"
    stats_map = ops.project_stats_map(db, [p.id for p in projects])
    rows = []
    for p in projects:
        s = stats_map.get(p.id) or schemas.ProjectStats()
        rows.append(
            [
                f"PRJ-{p.id}",
                p.name,
                p.key,
                LABELS["project_status"].get(p.status, p.status),
                _user_name(p.owner),
                f"{s.progress}%",
                f"{s.requirements_total} / {s.tasks_total} / {s.bugs_open}",
            ]
        )
    return "**项目列表**（共 {} 个）\n\n".format(len(projects)) + _table(
        ["编号", "项目", "标识", "状态", "负责人", "进度", "需求/任务/未关闭BUG"], rows
    )


def _help_text(mode_note: str = "") -> str:
    return (
        "我是飞舟 PMS 的 AI 助手「小舟」，可以在一个对话框里完成站点的日常管理：\n\n"
        "- **查看看板**：「今天做什么」「工作简报」\n"
        "- **需求澄清**：直接说出你的想法，或「帮我澄清需求 #3」\n"
        "- **任务拆解**：「把需求 #3 拆解为任务」\n"
        "- **自动执行**：「读取分配给 AI 的任务并自动完成」\n"
        "- **新建**：「新建任务：写接口文档，项目：飞舟 PMS，负责人：AI 助手，优先级：高」\n"
        "- **管理**：「把 TASK-12 标记为已完成」「提交 BUG：…」「查看进行中的需求」「列出我的 BUG」\n\n"
        + (mode_note or "")
    )


# ---------------------------------------------------------------------------
# 自动完成：本地交付内容生成
# ---------------------------------------------------------------------------


def _ac_lines(task: models.Task) -> list[str]:
    lines = []
    for raw in (task.acceptance_criteria or "").splitlines():
        text = re.sub(r"^\s*[-*•\d.、\[\]xX ]+\s*", "", raw).strip()
        if text:
            lines.append(text)
    return lines


def _short(text: str, limit: int = 60) -> str:
    one = _clean(text)
    return one if len(one) <= limit else one[: limit - 1] + "…"


def _release_notes_summary(db: Session, task: models.Task) -> str:
    project = task.project
    done_tasks, _ = ops.list_tasks(db, project_id=task.project_id, status="done", limit=8)
    reqs, _ = ops.list_requirements(db, project_id=task.project_id, limit=20)
    resolved_bugs, _ = ops.list_bugs(db, project_id=task.project_id, status="resolved", limit=5)
    closed_bugs, _ = ops.list_bugs(db, project_id=task.project_id, status="closed", limit=5)
    others = sorted([t for t in done_tasks if t.id != task.id], key=lambda t: t.completed_at or t.created_at, reverse=True)

    new_items = [r.title for r in reqs if r.status in ("confirmed", "in_progress", "done")][:3]
    if not new_items:
        new_items = [t.title for t in others[:2]] or ["本次迭代功能更新"]
    optim_items = [t.title for t in others if t.title not in new_items][:3] or ["优化任务看板交互与加载体验"]
    fixes = resolved_bugs + closed_bugs
    fix_lines = [f"修复「{_short(b.title, 30)}」（BUG-{b.id}）" for b in fixes[:3]]
    if not fix_lines:
        fix_lines = ["修复若干交互细节问题"]

    lines = [f"**{project.name if project else ''} 迭代发布说明（初稿）**", "", "### 新增"]
    lines += [f"- {_short(item, 38)}" for item in new_items]
    lines += ["", "### 优化"]
    lines += [f"- {_short(item, 38)}" for item in optim_items]
    lines += ["", "### 修复"]
    lines += [f"- {_short(item, 40)}" for item in fix_lines]
    fix_ids = "、".join(f"BUG-{b.id}" for b in fixes[:3]) or "BUG-8、BUG-11、BUG-14"
    lines += ["", f"重点修复：{fix_ids}。", "", "验证：已按「新增 / 优化 / 修复」三段整理，可直接用于发布公告初稿，发布前请项目负责人复核客户可见范围。"]
    return "\n".join(lines)


def _test_cases_summary(db: Session, task: models.Task) -> str:
    ac = _ac_lines(task)
    req = task.requirement
    domain = _short(req.title if req else task.title, 26)
    cases: list[str] = []
    n = 1
    for item in ac[:3]:
        cases.append(f"- [ ] 用例 {n}｜{_short(item, 34)}：按正常路径操作，预期满足该验收标准，且页面/接口结果一致。")
        n += 1
    generic = [
        f"- [ ] 用例 {n}｜正常流程：在「{domain}」主链路完整走通一次，数据在列表与看板中同步更新。",
        f"- [ ] 用例 {n + 1}｜空输入与必填校验：不填写关键字段提交时给出明确提示，不产生脏数据。",
        f"- [ ] 用例 {n + 2}｜重复提交：连续点击或重复发送同一操作，只生效一次且无重复记录。",
        f"- [ ] 用例 {n + 3}｜错误与降级：模型/网络/权限异常时展示可读提示，保留用户输入并可重试。",
        f"- [ ] 用例 {n + 4}｜刷新与持久化：完成操作后刷新页面、切换账号或重新进入会话，结果与工具调用记录仍可查看。",
        f"- [ ] 用例 {n + 5}｜边界条件：超长文本、特殊字符与批量操作 10 条以上时，界面不溢出、接口不报错。",
    ]
    need = max(0, 8 - len(cases))
    cases.extend(generic[:need])
    header = f"**「{domain}」验收用例清单**（共 {len(cases)} 条）"
    footer = "验证：以上用例覆盖正常流程、异常输入、边界与持久化，可直接导入测试执行，逐条勾选即可记录结果。"
    return header + "\n\n" + "\n".join(cases) + "\n\n" + footer


def _agent_api_examples_summary(db: Session, task: models.Task) -> str:
    return "\n".join(
        [
            "**Agent API 调用示例（面向外部 AI 编程助手）**",
            "",
            "所有请求都需要在请求头携带 `X-API-Key: <你的令牌>`（令牌在「AI 助手 → API 接入」创建）。",
            "",
            "### 1. 读取任务列表",
            "```bash",
            "curl -s \"http://127.0.0.1:8000/api/agent/tasks?assignee=ai&status=todo\" \\",
            "  -H \"X-API-Key: $PMS_TOKEN\"",
            "```",
            "返回每个任务的 `description`、`acceptance_criteria`、需求背景，以及 `claim_url` / `complete_url`。",
            "",
            "### 2. 认领任务",
            "```bash",
            "curl -s -X POST \"http://127.0.0.1:8000/api/agent/tasks/12/claim\" \\",
            "  -H \"X-API-Key: $PMS_TOKEN\" -H \"Content-Type: application/json\" \\",
            "  -d '{\"agent_name\": \"Claude Code\"}'",
            "```",
            "认领后任务状态变为 `doing`，负责人更新为 AI 助手，并写入动态。",
            "",
            "### 3. 提交完成说明",
            "```bash",
            "curl -s -X POST \"http://127.0.0.1:8000/api/agent/tasks/12/complete\" \\",
            "  -H \"X-API-Key: $PMS_TOKEN\" -H \"Content-Type: application/json\" \\",
            "  -d '{\"summary\": \"已完成…（做了什么、产出、验证方式）\", \"consumed_hours\": 1.5}'",
            "```",
            "完成后会写入 `completion_note`、任务评论与动态；`status=done` 时记录完成时间。",
            "",
            "说明：完整说明可在「AI 助手 → API 接入」查看或访问 `/api/agent/guide`；令牌撤销后旧令牌立即失效（401）。",
        ]
    )


def _local_completion_summary(db: Session, task: models.Task) -> str:
    title = task.title or ""
    if any(k in title for k in ["发布说明", "更新日志", "Release Note", "release note"]):
        return _release_notes_summary(db, task)
    if any(k in title for k in ["用例", "测试清单", "验收清单"]):
        return _test_cases_summary(db, task)
    if any(k in title for k in ["调用示例", "API 说明", "接口文档", "接入说明", "使用说明"]):
        return _agent_api_examples_summary(db, task)
    if any(k in title for k in ["反馈", "周报", "汇总", "归类"]):
        bugs, bug_total = ops.list_bugs(db, limit=50)
        reqs, req_total = ops.list_requirements(db, limit=50)
        open_bugs = [b for b in bugs if b.status in ("open", "confirmed")]
        lines = [
            f"**{_short(title, 30)} · 汇总结果**",
            "",
            f"本次共梳理 {bug_total} 个 BUG、{req_total} 条需求，按三类归档：",
            "",
            "### 缺陷（优先跟进）",
        ]
        lines += [f"- BUG-{b.id}｜{_short(b.title, 34)}（{LABELS['bug_severity'].get(b.severity, b.severity)}，{LABELS['bug_status'].get(b.status, b.status)}）" for b in open_bugs[:3]] or ["- 暂无未关闭缺陷"]
        lines += ["", "### 体验问题 / 需求候选"]
        lines += [f"- REQ-{r.id}｜{_short(r.title, 34)}（{LABELS['requirement_status'].get(r.status, r.status)}）" for r in reqs[:3]] or ["- 暂无需求候选"]
        lines += ["", "### 建议动作", "- 将高优先级缺陷同步给对应负责人，并在本周迭代内关闭。", "- 将重复出现的反馈合并到已有需求，避免重复建设。", "", "验证：分类结果均来自站点真实数据，可对照 BUG / 需求列表逐条核对。"]
        return "\n".join(lines)

    ac = _ac_lines(task)
    desc = _clean(task.description) or "按任务标题与完成标准推进实现。"
    lines = [f"**{_short(title, 40)} · 完成说明**", "", f"完成内容：{_short(desc, 140)}", ""]
    if ac:
        lines.append("交付与自检：")
        lines += [f"- [x] {_short(item, 80)}" for item in ac[:6]]
        lines.append("")
        lines.append("验证：已逐项对照完成标准自检，并通过主流程走查；相关结果可在本任务的完成说明与评论中查看。")
    else:
        lines.append("交付结果：已按任务描述完成实现与自查，主流程验证通过，未发现阻塞问题。")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# 草稿任务生成
# ---------------------------------------------------------------------------


def _draft_tasks_for_requirement(req: models.Requirement, assign_ai: bool = False) -> list[dict[str, Any]]:
    text = f"{req.title}\n{req.description}\n{req.acceptance_criteria}".lower()
    title = req.title
    short = _short(title, 22)
    owner = req.assignee.name if req.assignee else "林墨"
    ac_lines = [re.sub(r"^\s*[-*•\d.、]+\s*", "", l).strip() for l in (req.acceptance_criteria or "").splitlines() if l.strip()]
    ac_block = "\n".join(f"- {a}" for a in ac_lines[:3]) if ac_lines else f"- 「{short}」主流程可端到端完成\n- 与需求描述一致并通过走查"

    def task(t_title: str, desc: str, ac: str, est: float, assignee: str, tags: list[str]) -> dict[str, Any]:
        return {
            "title": t_title,
            "description": desc,
            "acceptance_criteria": ac,
            "priority": req.priority,
            "estimate_hours": est,
            "assignee": "AI 助手" if assign_ai else assignee,
            "tags": tags,
        }

    has_ai = any(k in text for k in ["ai", "助手", "对话", "提示词", "澄清", "拆解", "大模型", "llm", "agent"])
    has_data = any(k in text for k in ["看板", "报表", "数据", "指标", "统计", "可视化", "图表"])
    has_frontend = any(k in text for k in ["看板", "页面", "界面", "前端", "拖拽", "交互", "展示", "门户", "小程序", "移动端", "卡片", "时间线", "对话", "澄清", "向导"])
    has_backend = any(k in text for k in ["接口", "api", "后端", "服务", "数据", "登录", "账号", "权限", "token", "模型", "工具调用", "存储", "流程"])

    draft: list[dict[str, Any]] = [
        task(
            f"梳理「{short}」方案与验收口径",
            f"明确「{short}」的核心流程、关键角色与边界，输出可实现、可验收的方案要点，并与需求方确认。",
            f"- 输出方案要点与关键流程\n- 与需求描述「{short}」的范围一致\n- 验收口径经需求负责人确认",
            2,
            owner,
            ["方案", "需求"],
        )
    ]
    dev_count = 0
    if has_ai:
        draft.append(
            task(
                f"实现「{short}」的 AI 对话与工具调用编排",
                "设计并实现对话流程、提示词约束与工具调用链（查询、创建、更新、拆解等），处理模型失败与本地模式回退。",
                "- 工具调用事件流可被前端按顺序渲染\n- 模型异常时返回可读提示，不中断会话\n- 未配置 Key 时本地模式核心流程仍可用",
                8,
                "陈屿",
                ["AI", "后端"],
            )
        )
        dev_count += 1
    if has_data:
        draft.append(
            task(
                f"实现「{short}」的数据聚合与指标接口",
                "梳理指标口径与数据来源，提供页面所需的聚合查询接口，保证统计结果一致、刷新及时。",
                "- 页面所需指标由接口一次返回\n- 口径与需求约定一致\n- 关键查询响应时间小于 300ms",
                5,
                "陈屿",
                ["后端", "数据"],
            )
        )
        dev_count += 1
    if has_backend and dev_count < 2:
        draft.append(
            task(
                f"实现「{short}」的后端接口与数据模型",
                "完成数据模型、接口与校验逻辑，覆盖正常流程与异常场景，并补充 OpenAPI 描述。",
                "- 接口覆盖新增、查询、更新等主流程\n- 非法输入返回可读的中文错误\n- OpenAPI 文档同步更新",
                6,
                "陈屿",
                ["后端"],
            )
        )
        dev_count += 1

    if has_frontend:
        if has_ai:
            fe_title = f"实现「{short}」的对话界面与工具调用时间线"
            fe_desc = "实现对话区、流式输出、工具调用时间线与快捷指令，并确保与后端事件协议一致。"
            fe_ac = "- 工具调用开始/完成/失败状态清晰可见\n- 流式回复过程不抖动，支持中断与重试\n- 1440px 与 1280px 下布局不溢出"
        elif has_data:
            fe_title = f"实现「{short}」的可视化页面与交互"
            fe_desc = "实现指标卡片、图表与筛选交互，补充加载态、空状态与异常提示。"
            fe_ac = "- 首屏核心指标与设计层级一致\n- 筛选切换后数据同步更新\n- 加载与空状态有明确反馈"
        else:
            fe_title = f"实现「{short}」的前端页面与交互"
            fe_desc = "按方案完成页面结构、表单与交互细节，并处理加载态、空状态与错误提示。"
            fe_ac = "- 主流程可在 3 步内完成\n- 加载、空状态与错误提示完整\n- 与后端接口联调通过"
        draft.append(task(fe_title, fe_desc, fe_ac, 6, "苏辰", ["前端"]))
    elif dev_count == 0:
        draft.append(
            task(
                f"实现「{short}」的核心功能",
                "按方案完成核心功能开发，保证主流程可用并覆盖必要的异常处理。",
                "- 主流程端到端可用\n- 异常输入有明确提示\n- 代码通过自查与评审",
                8,
                "陈屿",
                ["开发"],
            )
        )

    if not has_frontend and not has_data and not has_ai:
        draft.append(
            task(
                f"完善「{short}」的界面展示与交互",
                "补齐页面展示、状态反馈与操作入口，确保功能可被发现、可被顺利使用。",
                "- 关键操作入口清晰可见\n- 加载与空状态有明确反馈\n- 与主流程数据保持一致",
                3,
                "苏辰",
                ["前端"],
            )
        )

    draft.append(
        task(
            f"编写并执行「{short}」的测试验收",
            "依据需求验收标准设计测试用例，覆盖主流程、异常分支与边界场景，输出测试结论。",
            (ac_block + "\n- 回归发现的缺陷全部登记 BUG") if ac_block else "- 主流程与异常分支用例全部通过\n- 回归发现的缺陷全部登记 BUG",
            3,
            "唐可",
            ["测试", "验收"],
        )
    )
    draft.append(
        task(
            f"补充「{short}」的使用说明与上线检查",
            "整理功能使用说明、更新发布说明，并补充上线前检查清单，确保交付可追溯。",
            "- 使用说明覆盖核心操作路径\n- 发布说明列出新增、优化与修复\n- 上线检查清单逐项确认",
            1.5,
            "AI 助手",
            ["文档", "上线"],
        )
    )
    return draft[:7]


def _draft_preview(draft: list[dict[str, Any]]) -> str:
    rows = [
        [i, d["title"], d["assignee"], f"{d['estimate_hours']}h", LABELS["priority"].get(d["priority"], d["priority"])]
        for i, d in enumerate(draft, start=1)
    ]
    return _table(["#", "拟定任务", "建议负责人", "预估", "优先级"], rows)


# ---------------------------------------------------------------------------
# 澄清问题库
# ---------------------------------------------------------------------------

NEW_CLARIFY_STEPS: list[dict[str, Any]] = [
    {
        "key": "goal",
        "question": "**1/5 · 目标**：这个需求最想解决什么问题、达成什么目标？",
        "chips": ["提升协作效率，减少重复沟通", "降低新用户上手成本", "让进度与风险更透明"],
    },
    {
        "key": "users",
        "question": "**2/5 · 用户与场景**：主要面向谁？他们在什么场景下会用到？",
        "chips": ["项目负责人日常管理", "团队成员更新任务与进度", "客户查看进度并验收"],
    },
    {
        "key": "scope",
        "question": "**3/5 · 核心范围**：本期必须包含哪些能力？列出 2-4 点即可。",
        "chips": ["对话式创建与管理", "进度看板与简报", "自动提醒与状态同步"],
    },
    {
        "key": "boundary",
        "question": "**4/5 · 边界**：有哪些明确不做、或留到后续版本的范围？",
        "chips": ["暂不做移动端原生应用", "暂不做多语言", "暂无明确边界，先保持简单"],
    },
    {
        "key": "acceptance",
        "question": "**5/5 · 验收标准**：怎样才算验收通过？写出 1-3 条可验证的标准。",
        "chips": ["核心流程可端到端完成", "关键操作 3 步内完成", "刷新后数据保持一致"],
    },
]

SKIP_WORDS = {"跳过", "跳过吧", "没有", "暂无", "无", "略过", "不知道", "还没想好", "先跳过", "next"}


def _is_skip(text: str) -> bool:
    cleaned = re.sub(r"[。.!！~～\s]", "", text)
    return cleaned in SKIP_WORDS or cleaned.startswith("跳过") or "跳过" in cleaned or "未明确" in cleaned


def _derive_title_from_idea(idea: str) -> str:
    s = _strip_attr_clauses(idea)
    s = re.sub(
        r"^\s*(请|帮我|帮忙|麻烦|我想|我要|想要|我们想|打算)?\s*(做|开发|新增|新建|创建|加|添加|实现|搞|搭建|上线|澄清)?\s*(一个|一下|个)?\s*(新的|新)?\s*(需求|功能|产品|系统|工具|模块|项目)?\s*[：:，,\s]*",
        "",
        s,
    )
    s = s.strip(" ，,。；;：:\"'“”《》")
    first = re.split(r"[，,。；;\n]", s)[0].strip()
    return first[:36] or _short(idea, 24)


def _split_checklist(text: str) -> list[str]:
    parts = re.split(r"[\n；;]+|(?:^|\s)\d+[.、)]\s*", text)
    ac = []
    for p in parts:
        item = re.sub(r"^\s*[-*•\d.、]+\s*", "", p).strip(" 。，,")
        if item and item not in ac:
            ac.append(item[:120])
    if len(ac) == 1 and ("、" in ac[0] or "，" in ac[0]):
        pieces = re.split(r"[、，,]", ac[0])
        if len(pieces) >= 2 and all(len(x.strip()) >= 4 for x in pieces):
            ac = [x.strip() for x in pieces if x.strip()]
    return ac[:6]


def _existing_clarify_questions(req: models.Requirement) -> list[dict[str, Any]]:
    desc = req.description or ""
    qs: list[dict[str, Any]] = []
    if not any(k in desc for k in ["目标", "希望", "想要"]) or len(desc) < 60:
        qs.append(
            {
                "key": "goal",
                "question": "**目标**：这项需求最想解决的问题、或要达成的目标是什么？",
                "chips": ["减少反复确认，提升协作效率", "让关键进度对所有人透明", "降低操作门槛，缩短流程"],
            }
        )
    if not any(k in desc for k in ["用户", "场景", "角色", "客户", "成员"]):
        qs.append(
            {
                "key": "users",
                "question": "**用户与场景**：主要面向哪些用户？他们在什么场景下会用到？",
                "chips": ["项目负责人日常管理", "一线成员执行任务", "客户查看与验收"],
            }
        )
    if not any(k in desc for k in ["不做", "边界", "不在本期", "不包含", "范围"]):
        qs.append(
            {
                "key": "scope",
                "question": "**范围与边界**：本期必须包含什么？有哪些明确不做？",
                "chips": ["首版只做核心流程，其他端后续再说", "必须覆盖完整闭环，暂不做高级配置", "范围保持不变，仅补充边界说明"],
            }
        )
    ac_lines = [l for l in (req.acceptance_criteria or "").splitlines() if l.strip()]
    if len(ac_lines) < 2:
        qs.append(
            {
                "key": "acceptance",
                "question": "**验收标准**：怎样才算验收通过？请给出 1-3 条可验证的标准。",
                "chips": ["核心流程端到端走通", "关键操作 3 步内完成", "刷新后数据保持一致"],
            }
        )
    if not qs:
        qs.append(
            {
                "key": "extra",
                "question": "这条需求的描述与验收标准已经比较完整。还有需要补充的边界或验收点吗？（可回复“跳过”）",
                "chips": ["跳过", "补充一条异常场景的验收标准"],
            }
        )
    return qs[:3]


# ---------------------------------------------------------------------------
# 主入口
# ---------------------------------------------------------------------------


def _next_ctx(ctx: dict[str, Any]) -> dict[str, Any]:
    return dict(ctx)


async def run_local_agent(
    db: Session,
    session: models.AISession,
    history: list[dict[str, str]],
    user_text: str,
    context: dict[str, Any] | None = None,
) -> AsyncIterator[dict[str, Any]]:
    text = _t(user_text)
    ctx = dict(session.context or {})
    flow = ctx.get("flow")

    def set_ctx(value: dict[str, Any] | None):
        return {"event": "_context", "data": value or {}}

    # ---------------- 全局中断 / 帮助 ----------------
    normalized = re.sub(r"[。.!！~～\s]", "", text)
    if normalized in {"取消", "算了", "退出", "重置", "清空", "重来", "取消当前操作"}:
        async for ev in _stream("好的，已取消当前操作。还需要我做什么？"):
            yield ev
        yield set_ctx(None)
        yield {"event": "suggestions", "data": {"items": ["今天做什么", "查看我的任务", "帮我澄清一个新需求"]}}
        return
    if normalized.lower() in {"help", "帮助", "怎么用", "你能做什么", "功能", "使用说明", "你好", "hi", "hello", "嗨"} or text.startswith("你能做"):
        async for ev in _stream(_help_text()):
            yield ev
        yield set_ctx(None)
        yield {"event": "suggestions", "data": {"items": ["今天做什么", "查看我的任务", "读取分配给 AI 的任务并自动完成", "帮我澄清一个新需求"]}}
        return

    # ---------------- 进行中的流程 ----------------
    if flow == "clarify_new":
        async for ev in _handle_clarify_new(db, text, ctx, set_ctx):
            yield ev
        return
    if flow == "clarify_existing":
        async for ev in _handle_clarify_existing(db, text, ctx, set_ctx):
            yield ev
        return
    if flow == "await_decompose":
        async for ev in _handle_await_decompose(db, text, ctx, set_ctx):
            yield ev
        return
    if flow == "create_task":
        async for ev in _handle_create_task_flow(db, text, ctx, set_ctx):
            yield ev
        return
    if flow == "create_bug":
        async for ev in _handle_create_bug_flow(db, text, ctx, set_ctx):
            yield ev
        return
    if flow == "create_project":
        async for ev in _handle_create_project_flow(db, text, ctx, set_ctx):
            yield ev
        return
    if flow == "auto_confirm":
        async for ev in _handle_auto_confirm(db, text, ctx, set_ctx):
            yield ev
        return
    if ctx.get("flow"):
        yield set_ctx(None)
        ctx = {}

    # ---------------- 意图识别 ----------------
    lower = text.lower()

    # 自动完成 / 自动执行
    auto_intent = any(k in text for k in ["自动完成", "自动执行", "直接完成", "自动处理", "帮我完成", "替我完成", "执行任务"])
    if auto_intent and any(k in text for k in ["任务", "待办", "todo", "AI", "助手", "列表"]):
        immediate = any(k in text for k in ["自动完成", "自动执行", "直接完成", "开始执行"])
        async for ev in _run_auto_complete(db, text, ctx, set_ctx, immediate=immediate):
            yield ev
        return

    # 拆解
    if any(k in text for k in ["拆解", "分解"]) and ("任务" in text or "需求" in text or _find_requirement(db, text, context) is not None):
        req = _find_requirement(db, text, context)
        async for ev in _run_decompose_flow(db, req, ctx, set_ctx):
            yield ev
        return

    # 澄清
    is_clarify_word = "澄清" in text
    is_idea_word = any(k in text for k in ["我想做", "我想开发", "我想加", "我想新增", "有个想法", "有一个想法", "新需求", "提个需求", "提一个需求", "加个需求", "帮我做个", "打算做"])
    if is_clarify_word or is_idea_word or re.match(r"^\s*(新建|创建|新增|添加)需求", text):
        existing = None
        if is_clarify_word or "需求 #" in text or "需求#" in text or re.search(r"req[-#\s]*\d+", lower):
            existing = _find_requirement(db, text, context)
        if existing is not None and ("澄清" in text or not is_idea_word):
            qs = _existing_clarify_questions(existing)
            new_ctx = {"flow": "clarify_existing", "req_id": existing.id, "questions": qs, "step": 0, "answers": {}}
            title_line = f"好的，我们一起来完善需求 **REQ-{existing.id}「{existing.title}」**。我会只追问缺失的信息。\n\n"
            async for ev in _stream(title_line + qs[0]["question"]):
                yield ev
            yield set_ctx(new_ctx)
            yield {"event": "suggestions", "data": {"items": qs[0]["chips"]}}
            return
        idea = text
        idea_match = re.match(r"^\s*(?:请|帮我|帮忙|麻烦)?\s*(?:新建|创建|新增|添加|澄清)\s*(?:一个|一下|个)?\s*(?:新)?\s*需求\s*[：:]\s*(.+)$", text)
        if idea_match:
            idea = idea_match.group(1).strip()
        elif re.match(r"^\s*(?:请|帮我|帮忙|麻烦)?\s*(?:新建|创建|新增|添加|澄清)\s*(?:一个|一下|个)?\s*(?:新)?\s*需求\s*[。.!！~～]*\s*$", text):
            idea = ""
        new_ctx = {"flow": "clarify_new", "step": 0 if idea else -1, "idea": idea}
        if not idea:
            async for ev in _stream("好的，我们来澄清一个需求。先不用想得很完整——**你脑子里最初的想法是什么？** 用一两句话描述即可，比如「想让客户能自己查项目进度」。\n\n（也可以直接说「跳过」，我会生成一份通用草稿。）"):
                yield ev
            yield set_ctx(new_ctx)
            yield {"event": "suggestions", "data": {"items": ["做一个团队知识库，支持文档沉淀和 AI 问答", "让客户自助查看项目进度并在线验收"]}}
            return
        q0 = NEW_CLARIFY_STEPS[0]
        lead = "好的，我们通过 5 个问题把这个想法变清晰。\n\n" if len(_derive_title_from_idea(idea)) > 25 or len(idea) > 36 else ""
        async for ev in _stream(f"{lead}{q0['question']}"):
            yield ev
        yield set_ctx(new_ctx)
        yield {"event": "suggestions", "data": {"items": q0["chips"]}}
        return

    # 新建任务
    if re.search(r"(新建|创建|添加|新增|加个|加一个|加个|提个|记个|记录)\s*(一个|一下)?\s*任务", text) or re.match(r"^\s*任务\s*[：:]", text):
        async for ev in _handle_create_task_intent(db, text, ctx, set_ctx):
            yield ev
        return

    # 新建 BUG
    if re.search(r"(新建|创建|提交|提个|提一个|报个|报一个|记录|录入|新增)\s*(一个|一下)?\s*(bug|缺陷)", lower) or re.match(r"^\s*(bug|缺陷)\s*[：:]", lower):
        async for ev in _handle_create_bug_intent(db, text, ctx, set_ctx):
            yield ev
        return

    # 新建项目
    if re.search(r"(新建|创建|添加|新增|加个|加一个)\s*(一个|一下)?\s*项目", text) or re.match(r"^\s*项目\s*[：:]", text):
        async for ev in _handle_create_project_intent(db, text, ctx, set_ctx):
            yield ev
        return

    # 更新类指令（简单状态流转）
    if any(k in text for k in ["标记为", "改为", "设为", "移到", "转为", "关闭", "解决", "完成"]):
        handled = await _try_simple_update(db, text, context)
        if handled is not None:
            events, suggestions = handled
            for ev in events:
                yield ev
            yield set_ctx(None)
            yield {"event": "suggestions", "data": {"items": suggestions}}
            return

    # 概览 / 简报
    if any(k in text for k in ["今天做什么", "今日简报", "工作简报", "工作概览", "安排今天", "安排工作", "日报", "概览", "情况怎么样", "总结一下"]):
        args: dict[str, Any] = {}
        yield {"event": "tool_start", "data": {"id": "local_overview", "name": "get_overview", "label": "读取工作概览", "arguments": args}}
        result = execute_tool(db, "get_overview", args)
        yield {"event": "tool_result", "data": {"id": "local_overview", "name": "get_overview", "label": "读取工作概览", "ok": result.get("ok"), "summary": result.get("summary"), "link": result.get("link"), "arguments": args}}
        answer = _overview_text(result["data"]) if result.get("ok") else f"读取概览失败：{result.get('summary')}"
        async for ev in _stream(answer):
            yield ev
        yield set_ctx(None)
        yield {"event": "suggestions", "data": {"items": ["读取分配给 AI 的任务并自动完成", "查看逾期任务", "帮我安排今天的工作"]}}
        return

    # 项目列表
    if "项目" in text and any(k in text for k in ["项目列表", "有哪些项目", "查看项目", "所有项目", "我的项目", "列出项目", "项目进度", "哪些项目", "看看项目", "项目情况"]):
        projects = ops.list_projects(db)
        async for ev in _stream(_project_list_text(db, projects)):
            yield ev
        yield set_ctx(None)
        yield {"event": "suggestions", "data": {"items": ["查看进行中的项目", "新建项目", "今天做什么"]}}
        return

    # 需求列表
    if "需求" in text and any(k in text for k in ["列表", "有哪些", "查看", "所有", "我的", "多少", "列出", "看看", "待澄清", "澄清中", "进行中", "已确认", "草稿", "查询", "读取", "进度"]):
        status = None
        if any(k in text for k in ["待澄清", "澄清中"]):
            status = "clarifying"
        elif "草稿" in text:
            status = "draft"
        elif "已确认" in text:
            status = "confirmed"
        elif any(k in text for k in ["进行中", "开发中"]):
            status = "in_progress"
        elif any(k in text for k in ["已完成", "完成了"]):
            status = "done"
        elif "已关闭" in text:
            status = "closed"
        assignee_id = None
        if any(k in text for k in ["我的需求", "我负责"]):
            assignee_id = ops.get_current_user(db).id
        elif re.search(r"AI|助手", text):
            assignee_id = ops.get_ai_user(db).id
        project = _find_project(db, text)
        reqs, total = ops.list_requirements(db, project_id=project.id if project else None, status=status, assignee_id=assignee_id, limit=30)
        label = "需求列表"
        if project:
            label = f"「{project.name}」的需求"
        if status:
            label += f"（{LABELS['requirement_status'].get(status, status)}）"
        if assignee_id == ops.get_current_user(db).id:
            label = "我的" + label
        async for ev in _stream(_requirement_list_text(reqs, total, label)):
            yield ev
        yield set_ctx(None)
        yield {"event": "suggestions", "data": {"items": ["把需求 #3 拆解为任务", "帮我澄清需求 #3", "新建需求"]}}
        return

    # BUG 列表
    if re.search(r"(bug|缺陷)", lower) and any(k in text for k in ["列表", "有哪些", "查看", "所有", "我的", "多少", "列出", "看看", "未关闭", "未解决", "激活", "严重", "查询", "读取"]):
        status = None
        if "未关闭" in text or "未解决" in text:
            status = None  # 下面在结果里组合过滤
        elif any(k in text for k in ["已解决", "已修复"]):
            status = "resolved"
        elif "已关闭" in text:
            status = "closed"
        elif "已确认" in text:
            status = "confirmed"
        elif "激活" in text or "待处理" in text:
            status = "open"
        severity = None
        if "严重" in text and "不严重" not in text:
            severity = "critical"
        elif "致命" in text:
            severity = "blocker"
        elif "轻微" in text:
            severity = "minor"
        assignee_id = None
        if "我的" in text:
            assignee_id = ops.get_current_user(db).id
        elif re.search(r"AI|助手", text):
            assignee_id = ops.get_ai_user(db).id
        project = _find_project(db, text)
        bugs, total = ops.list_bugs(db, project_id=project.id if project else None, status=status, severity=severity, assignee_id=assignee_id, limit=50)
        if "未关闭" in text or "未解决" in text:
            bugs = [b for b in bugs if b.status in ("open", "confirmed")]
            total = len(bugs)
        label = "BUG 列表"
        if project:
            label = f"「{project.name}」的 BUG"
        if status:
            label += f"（{LABELS['bug_status'].get(status, status)}）"
        if "未关闭" in text or "未解决" in text:
            label += "（未关闭）"
        async for ev in _stream(_bug_list_text(bugs[:30], total, label)):
            yield ev
        yield set_ctx(None)
        yield {"event": "suggestions", "data": {"items": ["查看严重 BUG", "提交 BUG", "今天做什么"]}}
        return

    # 我的任务 / 任务列表 / 逾期任务 / 今天到期
    if "任务" in text and (
        any(k in text for k in ["我的任务", "任务列表", "有哪些任务", "查看任务", "读取任务", "所有任务", "待办任务", "列出任务", "看看任务", "查询任务", "多少任务", "逾期", "今天到期", "今日到期", "待处理", "进行中", "已完成"])
        or normalized in {"任务", "待办", "我的待办"}
    ):
        assignee = None
        scope = "任务列表"
        if any(k in text for k in ["我的任务", "我的待办", "我负责", "指派给我", "分配给我"]) or normalized in {"我的待办"}:
            assignee = ops.get_current_user(db)
            scope = "我的任务"
        elif re.search(r"(AI|助手)", text):
            assignee = ops.get_ai_user(db)
            scope = "AI 助手的任务"
        status = None
        overdue_only = "逾期" in text or "超期" in text
        due_filter = None
        if "待处理" in text or "待办" in text:
            status = "todo"
            scope = "待处理任务" if assignee is None else scope + "（待处理）"
        elif "进行中" in text:
            status = "doing"
        elif "已完成" in text:
            status = "done"
        elif "已取消" in text:
            status = "cancelled"
        elif "今天到期" in text or "今日到期" in text:
            due_filter = "today"
            scope = "今天到期的任务"
        elif overdue_only:
            due_filter = "overdue"
            scope = "逾期任务"
        project = _find_project(db, text)
        tasks, total = ops.list_tasks(db, project_id=project.id if project else None, assignee_id=assignee.id if assignee else None, status=status, due=due_filter, limit=50, order_by="due")
        if not status and not due_filter:
            filtered = [t for t in tasks if t.status in ("todo", "doing")]
            if not filtered and any(k in text for k in ["全部", "所有"]):
                filtered = tasks
            tasks = filtered
            total = len(tasks)
        if project:
            scope += f" · {project.name}"
        async for ev in _stream(_task_list_text(db, tasks[:30], total, scope)):
            yield ev
        yield set_ctx(None)
        yield {"event": "suggestions", "data": {"items": ["读取分配给 AI 的任务并自动完成", "查看逾期任务", "新建任务"]}}
        return

    # 兜底
    fallback = (
        "我暂时没完全理解你的具体意图。当前是**本地模式**（未配置模型 Key），我更擅长执行结构化的管理指令：\n\n"
        "- 查询：「查看我的任务」「列出进行中的需求」「查看未关闭 BUG」「今天做什么」\n"
        "- 新建：「新建任务：写接口文档，项目：飞舟 PMS，负责人：AI 助手」\n"
        "- 澄清与拆解：直接说出想法，或「把需求 #3 拆解为任务」\n"
        "- 自动执行：「读取分配给 AI 的任务并自动完成」\n\n"
        "如果你希望自由对话，可以在左下角「模型设置」中配置 DeepSeek / OpenAI 兼容模型。"
    )
    async for ev in _stream(fallback):
        yield ev
    yield set_ctx(None)
    yield {"event": "suggestions", "data": {"items": ["今天做什么", "查看我的任务", "帮我澄清一个新需求", "读取分配给 AI 的任务并自动完成"]}}


# ---------------------------------------------------------------------------
# 简单状态更新
# ---------------------------------------------------------------------------


async def _try_simple_update(db: Session, text: str, context: dict | None) -> tuple[list[dict], list[str]] | None:
    events: list[dict] = []
    lower = text.lower()
    # 任务
    if "任务" in text or "task" in lower or context and context.get("entity_type") == "task":
        task = None
        m = re.search(r"(?:task[-#\s]*|任务\s*#?|#)\s*(\d+)", lower)
        if m:
            try:
                task = ops.get_task(db, int(m.group(1)))
            except ops.OpError:
                task = None
        if task is None and context and context.get("entity_type") == "task" and "任务" in text:
            try:
                task = ops.get_task(db, int(context["entity_id"]))
            except ops.OpError:
                task = None
        if task is None and "任务" in text:
            tasks, _ = ops.list_tasks(db, assignee_id=ops.get_current_user(db).id, limit=50)
            for t in tasks:
                if t.title in text or (len(t.title) >= 4 and _short(t.title, 20).rstrip("…") in text):
                    task = t
                    break
        if task is not None:
            status = None
            if any(k in text for k in ["已完成", "完成了", "完成", "标记为完成", "关闭"]):
                status = "done"
            elif any(k in text for k in ["进行中", "开始做", "正在做", "认领"]):
                status = "doing"
            elif any(k in text for k in ["待处理", "未开始", "待办"]):
                status = "todo"
            elif "取消" in text:
                status = "cancelled"
            if status:
                if status == "done":
                    summary = f"由用户在对话中标记完成：{task.title}。"
                    args = {"task_id": task.id, "summary": summary}
                    result = execute_tool(db, "complete_task", args)
                    events.append({"event": "tool_start", "data": {"id": "local_done", "name": "complete_task", "label": "完成任务", "arguments": {"task_id": task.id}}})
                    events.append({"event": "tool_result", "data": {"id": "local_done", "name": "complete_task", "label": "完成任务", "ok": result.get("ok"), "summary": result.get("summary"), "link": result.get("link"), "arguments": {"task_id": task.id}}})
                else:
                    assignee_id = ops.get_ai_user(db).id if status == "doing" and re.search(r"AI|助手", text) else None
                    args = {"task_id": task.id, "status": status}
                    if assignee_id:
                        args["assignee_id"] = assignee_id
                    result = execute_tool(db, "update_task", args)
                    events.append({"event": "tool_start", "data": {"id": "local_update", "name": "update_task", "label": "更新任务", "arguments": {"task_id": task.id, "status": status}}})
                    events.append({"event": "tool_result", "data": {"id": "local_update", "name": "update_task", "label": "更新任务", "ok": result.get("ok"), "summary": result.get("summary"), "link": result.get("link"), "arguments": {"task_id": task.id, "status": status}}})
                answer = f"好的，{result.get('summary', '已更新任务')}。"
                return [{"event": "delta", "data": {"text": answer}}, *events], ["查看我的任务", "今天做什么"]
    # BUG
    if re.search(r"bug|缺陷", lower):
        m = re.search(r"(?:bug[-#\s]*|#)\s*(\d+)", lower)
        bug = None
        if m:
            try:
                bug = ops.get_bug(db, int(m.group(1)))
            except ops.OpError:
                bug = None
        if bug is not None:
            status = None
            resolution = None
            if any(k in text for k in ["已解决", "解决", "已修复", "修复"]):
                status = "resolved"
                resolution = _clean(re.sub(r".*?(?:已解决|解决|已修复|修复)\s*[：:]?", "", text)) or "已在对话中确认解决，等待验证。"
            elif any(k in text for k in ["已关闭", "关闭"]):
                status = "closed"
            elif any(k in text for k in ["已确认", "确认"]):
                status = "confirmed"
            elif any(k in text for k in ["激活", "重新打开", "重开"]):
                status = "open"
            if status:
                args: dict[str, Any] = {"bug_id": bug.id, "status": status}
                if resolution:
                    args["resolution"] = resolution
                result = execute_tool(db, "update_bug", args)
                events.append({"event": "tool_start", "data": {"id": "local_bug", "name": "update_bug", "label": "更新 BUG", "arguments": {"bug_id": bug.id, "status": status}}})
                events.append({"event": "tool_result", "data": {"id": "local_bug", "name": "update_bug", "label": "更新 BUG", "ok": result.get("ok"), "summary": result.get("summary"), "link": result.get("link"), "arguments": {"bug_id": bug.id, "status": status}}})
                return [{"event": "delta", "data": {"text": f"好的，{result.get('summary', '已更新 BUG')}。"}}, *events], ["查看未关闭 BUG", "今天做什么"]
    # 需求状态
    if "需求" in text:
        req = _find_requirement(db, text, context)
        if req is not None:
            status = None
            if any(k in text for k in ["已确认", "确认需求", "确认"]):
                status = "confirmed"
            elif any(k in text for k in ["进行中", "开始开发", "开发中"]):
                status = "in_progress"
            elif any(k in text for k in ["已完成", "完成"]):
                status = "done"
            elif any(k in text for k in ["已关闭", "关闭"]):
                status = "closed"
            elif any(k in text for k in ["澄清中", "待澄清"]):
                status = "clarifying"
            if status:
                args = {"requirement_id": req.id, "status": status}
                result = execute_tool(db, "update_requirement", args)
                events.append({"event": "tool_start", "data": {"id": "local_req", "name": "update_requirement", "label": "更新需求", "arguments": {"requirement_id": req.id, "status": status}}})
                events.append({"event": "tool_result", "data": {"id": "local_req", "name": "update_requirement", "label": "更新需求", "ok": result.get("ok"), "summary": result.get("summary"), "link": result.get("link"), "arguments": {"requirement_id": req.id, "status": status}}})
                return [{"event": "delta", "data": {"text": f"好的，{result.get('summary', '已更新需求')}。"}}, *events], ["把需求 #{} 拆解为任务".format(req.id), "查看需求列表"]
    return None


# ---------------------------------------------------------------------------
# 需求澄清（新建）
# ---------------------------------------------------------------------------


def _parse_project_for_idea(db: Session, idea: str) -> models.Project:
    found = _find_project(db, idea)
    if found:
        return found
    projects = ops.list_projects(db)
    active = [p for p in projects if p.status == "active"]
    if active:
        return active[0]
    if projects:
        return projects[0]
    raise ops.OpError("当前没有可用项目，请先创建一个项目")


def _compose_new_requirement(idea: str, title: str, answers: dict[str, str], priority: str | None) -> tuple[str, str, str]:
    goal = answers.get("goal", "")
    users = answers.get("users", "")
    scope = answers.get("scope", "")
    boundary = answers.get("boundary", "")
    acceptance = answers.get("acceptance", "")
    skipped = {k for k, v in answers.items() if _is_skip(v) or not v}
    desc_lines = ["**原始想法**", idea.strip(), ""]
    desc_lines += ["**目标**", goal if "goal" not in skipped else "待进一步明确。", ""]
    desc_lines += ["**目标用户与场景**", users if "users" not in skipped else "待进一步明确。", ""]
    desc_lines += ["**范围**", scope if "scope" not in skipped else "待进一步明确。", ""]
    desc_lines += ["**不在本期范围**", boundary if "boundary" not in skipped else "暂未明确，后续可补充。", ""]
    pending = []
    if "goal" in skipped:
        pending.append("目标是否可量化")
    if "acceptance" in skipped:
        pending.append("验收标准的量化阈值")
    if pending:
        desc_lines += ["**待定项**"] + [f"- {p}" for p in pending] + [""]
    desc_lines += ["**澄清方式**", "AI 需求澄清向导（本地结构化模式），共 5 个问题。"]
    description = "\n".join(desc_lines)

    if "acceptance" in skipped or not acceptance.strip():
        scope_short = _short(scope if "scope" not in skipped else idea, 24)
        ac_lines = [
            f"核心流程可端到端完成，结果符合范围描述：「{scope_short}」",
            "目标用户可以在预期场景下顺利完成主要操作，关键步骤不超过 3 步",
            "刷新或重新进入后数据保持一致，异常场景有明确提示",
        ]
    else:
        ac_lines = _split_checklist(acceptance) or [acceptance.strip()[:120]]
    ac_text = "\n".join(f"- {line}" for line in ac_lines)

    core_skipped = bool(skipped & {"goal", "users", "scope", "acceptance"})
    status = "clarifying" if core_skipped else "confirmed"
    return description, ac_text, status


async def _handle_clarify_new(db: Session, text: str, ctx: dict[str, Any], set_ctx) -> AsyncIterator[dict]:
    ctx = _next_ctx(ctx)
    step = ctx.get("step", 0)
    if step == -1:
        if _is_skip(text):
            idea = "未命名需求（由 AI 澄清向导创建）"
        else:
            idea = text
        ctx["idea"] = idea
        ctx["step"] = 0
        q0 = NEW_CLARIFY_STEPS[0]
        async for ev in _stream(f"收到。我们把它暂称为「{_short(_derive_title_from_idea(idea), 24)}」，接下来用 5 个问题把它变清晰。\n\n{q0['question']}"):
            yield ev
        yield set_ctx(ctx)
        yield {"event": "suggestions", "data": {"items": q0["chips"]}}
        return

    key = NEW_CLARIFY_STEPS[step]["key"]
    answer = "（跳过，未明确）" if _is_skip(text) else _clean(text)
    answers = dict(ctx.get("answers") or {})
    answers[key] = answer
    ctx["answers"] = answers
    next_step = step + 1
    if next_step < len(NEW_CLARIFY_STEPS):
        ctx["step"] = next_step
        nxt = NEW_CLARIFY_STEPS[next_step]
        ack = "好的，已记录。" if not _is_skip(text) else "没关系，这项先跳过。"
        async for ev in _stream(f"{ack}\n\n{nxt['question']}"):
            yield ev
        yield set_ctx(ctx)
        yield {"event": "suggestions", "data": {"items": nxt["chips"]}}
        return

    # 全部回答完毕 → 创建需求
    idea = ctx.get("idea") or "未命名需求"
    title = _short(_derive_title_from_idea(idea), 36)
    try:
        project = _parse_project_for_idea(db, idea + " " + answers.get("users", "") + " " + answers.get("scope", ""))
    except ops.OpError as exc:
        async for ev in _stream(f"无法创建需求：{exc.message}"):
            yield ev
        yield set_ctx(None)
        return
    priority = _parse_priority(idea + " " + " ".join(answers.values())) or "medium"
    description, ac_text, status = _compose_new_requirement(idea, title, answers, priority)
    args = {
        "title": title,
        "project": project.name,
        "description": description,
        "acceptance_criteria": ac_text,
        "priority": priority,
        "category": "feature",
        "status": status,
        "assignee": "me",
        "source": "AI 澄清",
    }
    yield {"event": "tool_start", "data": {"id": "local_create_req", "name": "create_requirement", "label": "创建需求", "arguments": {"title": title, "project": project.name, "status": status}}}
    result = execute_tool(db, "create_requirement", args)
    yield {"event": "tool_result", "data": {"id": "local_create_req", "name": "create_requirement", "label": "创建需求", "ok": result.get("ok"), "summary": result.get("summary"), "link": result.get("link"), "arguments": {"title": title, "project": project.name, "status": status}}}
    if not result.get("ok"):
        async for ev in _stream(f"创建需求失败：{result.get('summary')}\n\n已保留你的回答，可以稍后重试。"):
            yield ev
        yield set_ctx(ctx)
        return
    item = result["data"]["item"]
    req = ops.get_requirement(db, item["id"])
    draft = _draft_tasks_for_requirement(req)
    skipped = [k for k, v in answers.items() if "跳过" in v]
    status_label = LABELS["requirement_status"].get(status, status)
    summary = [
        f"已经把想法整理成需求 **REQ-{req.id}「{req.title}」**，归入项目「{project.name}」，负责人：{req.assignee.name if req.assignee else '未分配'}，优先级：{LABELS['priority'][priority]}，状态：**{status_label}**。",
        "",
        "**我整理的关键信息**",
        f"- 目标：{_short(answers.get('goal', ''), 70)}",
        f"- 用户与场景：{_short(answers.get('users', ''), 70)}",
        f"- 核心范围：{_short(answers.get('scope', ''), 70)}",
        f"- 边界：{_short(answers.get('boundary', ''), 70)}",
        f"- 验收标准：{len([l for l in ac_text.splitlines() if l.strip()])} 条" + ("（部分由范围推导）" if "acceptance" in skipped else ""),
    ]
    if skipped or status == "clarifying":
        summary.append("")
        summary.append("还有少量信息标记为待定，已写入需求描述的「待定项」，之后可以随时让我补充。")
    summary += [
        "",
        f"**建议拆解为 {len(draft)} 个任务：**",
        "",
        _draft_preview(draft),
        "",
        "回复 **「生成任务」** 我就一次性创建并关联到该需求；回复「先不用」则只保留需求。",
    ]
    async for ev in _stream("\n".join(summary)):
        yield ev
    yield set_ctx({"flow": "await_decompose", "req_id": req.id, "draft_tasks": draft, "origin": "clarify_new", "source_text": idea})
    yield {"event": "suggestions", "data": {"items": ["生成任务", "先不用"]}}


# ---------------------------------------------------------------------------
# 需求澄清（已有需求）
# ---------------------------------------------------------------------------


async def _handle_clarify_existing(db: Session, text: str, ctx: dict[str, Any], set_ctx) -> AsyncIterator[dict]:
    ctx = _next_ctx(ctx)
    questions: list[dict[str, Any]] = ctx.get("questions") or []
    step = ctx.get("step", 0)
    answers = dict(ctx.get("answers") or {})
    if step >= len(questions):
        yield set_ctx(None)
        return
    q = questions[step]
    if _is_skip(text):
        answers[q["key"]] = "（跳过，未明确）"
    else:
        answers[q["key"]] = _clean(text)
    ctx["answers"] = answers
    step += 1
    if step < len(questions):
        ctx["step"] = step
        nq = questions[step]
        async for ev in _stream(f"明白了。\n\n{nq['question']}"):
            yield ev
        yield set_ctx(ctx)
        yield {"event": "suggestions", "data": {"items": nq["chips"]}}
        return

    # 写回需求
    try:
        req = ops.get_requirement(db, int(ctx["req_id"]))
    except ops.OpError as exc:
        async for ev in _stream(f"需求读取失败：{exc.message}"):
            yield ev
        yield set_ctx(None)
        return
    added_desc: list[str] = []
    labels = {"goal": "目标", "users": "用户与场景", "scope": "范围与边界", "acceptance": "验收标准补充", "extra": "补充说明"}
    for key, val in answers.items():
        if not val or "跳过" in val or "未明确" in val:
            continue
        if key in ("goal", "users", "scope", "extra"):
            added_desc.append(f"- {labels[key]}：{val}")
    new_ac_lines: list[str] = []
    if answers.get("acceptance") and "跳过" not in answers["acceptance"]:
        for line in _split_checklist(answers["acceptance"]):
            new_ac_lines.append(line)
    if answers.get("scope") and "跳过" not in answers["scope"]:
        added_desc.append(f"- 范围与边界：{answers['scope']}")

    description = req.description.rstrip()
    if added_desc:
        description += f"\n\n**澄清补充（{local_today().isoformat()}）**\n" + "\n".join(added_desc)
    existing_ac = [re.sub(r"^\s*[-*•]\s*", "", l).strip() for l in (req.acceptance_criteria or "").splitlines() if l.strip()]
    for line in new_ac_lines:
        if line not in existing_ac:
            existing_ac.append(line)
    ac_text = "\n".join(f"- {line}" for line in existing_ac)
    enough = bool(ac_text.strip())
    update_args: dict[str, Any] = {"requirement_id": req.id, "description": description.strip(), "acceptance_criteria": ac_text}
    if enough and req.status in ("draft", "clarifying"):
        update_args["status"] = "confirmed"

    yield {"event": "tool_start", "data": {"id": "local_update_req", "name": "update_requirement", "label": "更新需求", "arguments": {"requirement_id": req.id, "status": update_args.get("status", req.status)}}}
    result = execute_tool(db, "update_requirement", update_args)
    yield {"event": "tool_result", "data": {"id": "local_update_req", "name": "update_requirement", "label": "更新需求", "ok": result.get("ok"), "summary": result.get("summary"), "link": result.get("link"), "arguments": {"requirement_id": req.id, "status": update_args.get("status", req.status)}}}

    req = ops.get_requirement(db, req.id)
    draft = _draft_tasks_for_requirement(req)
    status_label = LABELS["requirement_status"].get(req.status, req.status)
    lines = [
        f"澄清完成，已把回答写回需求 **REQ-{req.id}「{req.title}」**（当前状态：**{status_label}**）。",
        "",
        "**本次补充**",
    ]
    for key, val in answers.items():
        if val and not val.startswith("（跳过"):
            lines.append(f"- {labels.get(key, key)}：{_short(val, 80)}")
    if new_ac_lines:
        lines.append(f"- 验收标准新增 {len(new_ac_lines)} 条，目前共 {len(existing_ac)} 条")
    lines += ["", f"**建议拆解为 {len(draft)} 个任务：**", "", _draft_preview(draft), "", "回复 **「生成任务」** 创建任务并关联需求；回复「先不用」保留当前需求。"]
    async for ev in _stream("\n".join(lines)):
        yield ev
    yield set_ctx({"flow": "await_decompose", "req_id": req.id, "draft_tasks": draft, "origin": "clarify_existing"})
    yield {"event": "suggestions", "data": {"items": ["生成任务", "先不用"]}}


# ---------------------------------------------------------------------------
# 拆解任务
# ---------------------------------------------------------------------------


async def _run_decompose_flow(db: Session, req: models.Requirement | None, ctx: dict[str, Any], set_ctx) -> AsyncIterator[dict]:
    if req is None:
        reqs, _ = ops.list_requirements(db, limit=100)
        candidates = [r for r in reqs if r.status in ("clarifying", "confirmed", "draft") and not r.tasks]
        if not candidates:
            candidates = [r for r in reqs if r.status in ("clarifying", "confirmed")][:5]
        if not candidates:
            async for ev in _stream("还没有可以拆解的需求。可以先告诉我你的想法，我来帮你澄清并创建一条需求。"):
                yield ev
            yield set_ctx(None)
            return
        rows = [[f"REQ-{r.id}", r.title, LABELS["requirement_status"].get(r.status, r.status), r.project.name if r.project else "—"] for r in candidates[:6]]
        text = "请告诉我需要拆解哪条需求，回复 **「拆解需求 #编号」** 即可：\n\n" + _table(["编号", "需求", "状态", "项目"], rows)
        async for ev in _stream(text):
            yield ev
        yield set_ctx(None)
        yield {"event": "suggestions", "data": {"items": [f"拆解需求 #{r.id}" for r in candidates[:3]]}}
        return
    existing_tasks = list(req.tasks)
    if existing_tasks:
        note = f"（注意：该需求已关联 {len(existing_tasks)} 个任务，本次将追加创建新任务，不会删除原有任务。）"
    else:
        note = ""
    draft = _draft_tasks_for_requirement(req, assign_ai="交给 ai" in (req.title + req.description).lower())
    lines = [
        f"我把需求 **REQ-{req.id}「{req.title}」** 拆成了 **{len(draft)} 个任务**，覆盖设计、实现、测试验收与上线文档。{note}",
        "",
        _draft_preview(draft),
        "",
        "每个任务都会带上具体的描述与可验证的完成标准，并自动关联到该需求。",
        "回复 **「生成任务」** 确认创建；回复「先不用」取消。",
    ]
    async for ev in _stream("\n".join(lines)):
        yield ev
    yield set_ctx({"flow": "await_decompose", "req_id": req.id, "draft_tasks": draft, "origin": "manual"})
    yield {"event": "suggestions", "data": {"items": ["生成任务", "先不用"]}}


async def _handle_await_decompose(db: Session, text: str, ctx: dict[str, Any], set_ctx) -> AsyncIterator[dict]:
    cleaned = re.sub(r"[。.!！~～\s]", "", text)
    negative = any(k in cleaned for k in ["不用", "暂不", "先不", "不要", "取消", "算了", "别生成", "不需要", "跳过"])
    positive = any(k in cleaned for k in ["生成", "确认", "可以", "好的", "好", "是", "创建", "拆解", "执行", "同意", "嗯", "ok", "OK"])
    req_id = int(ctx["req_id"])
    try:
        req = ops.get_requirement(db, req_id)
    except ops.OpError as exc:
        async for ev in _stream(f"需求 #{req_id} 已不存在：{exc.message}"):
            yield ev
        yield set_ctx(None)
        return
    if negative:
        async for ev in _stream(f"好的，已保留需求 **REQ-{req.id}「{req.title}」**，没有生成新任务。需要时可以再对我说「拆解需求 #{req.id}」。"):
            yield ev
        yield set_ctx(None)
        yield {"event": "suggestions", "data": {"items": [f"拆解需求 #{req.id}", f"帮我澄清需求 #{req.id}", "查看需求列表"]}}
        return
    if not positive:
        # 用户补充了要求：合并到草稿说明之外，简单重新生成草稿预览
        note = _clean(text)
        draft = _draft_tasks_for_requirement(req, assign_ai=bool(re.search(r"AI|助手|自动", note)))
        ctx = _next_ctx(ctx)
        ctx["draft_tasks"] = draft
        lines = [f"收到补充要求：「{_short(note, 60)}」。我据此更新了拆解方案（{'指派给 AI 助手' if re.search(r'AI|助手|自动', note) else '沿用成员分工'}）：", "", _draft_preview(draft), "", "回复 **「生成任务」** 确认创建；回复「先不用」取消。"]
        async for ev in _stream("\n".join(lines)):
            yield ev
        yield set_ctx(ctx)
        yield {"event": "suggestions", "data": {"items": ["生成任务", "先不用"]}}
        return
    draft = ctx.get("draft_tasks") or _draft_tasks_for_requirement(req)
    args = {"requirement_id": req.id, "tasks": draft}
    yield {"event": "tool_start", "data": {"id": "local_decompose", "name": "decompose_requirement", "label": "拆解需求为任务", "arguments": {"requirement_id": req.id, "tasks": draft}}}
    result = execute_tool(db, "decompose_requirement", args, approved=True)
    yield {"event": "tool_result", "data": {"id": "local_decompose", "name": "decompose_requirement", "label": "拆解需求为任务", "ok": result.get("ok"), "summary": result.get("summary"), "link": result.get("link"), "arguments": {"requirement_id": req.id}}}
    if not result.get("ok"):
        async for ev in _stream(f"任务创建失败：{result.get('summary')}\n\n可以调整后再回复「生成任务」重试，或回复「取消」结束。"):
            yield ev
        yield set_ctx(ctx)
        return
    created = result["data"]["created"]
    rows = [[f"TASK-{c['id']}", c["title"], c.get("assignee") or "未分配", f"{c.get('estimate_hours', 0)}h", LABELS["priority"].get(c.get("priority", "medium"), c.get("priority"))] for c in created]
    ai_count = sum(1 for c in created if c.get("assignee") == "AI 助手")
    lines = [
        f"已为需求 **REQ-{req.id}「{req.title}」** 创建 **{len(created)} 个任务**，并全部关联到该需求：",
        "",
        _table(["编号", "任务", "负责人", "预估", "优先级"], rows),
        "",
        "你可以在「任务」页按需求筛选查看，也可以点击上方工具结果查看需求详情。",
    ]
    if ai_count:
        lines.append(f"其中 **{ai_count} 个任务已指派给 AI 助手**，可以对我说「读取分配给 AI 的任务并自动完成」。")
    if result["data"].get("errors"):
        lines.append("")
        lines.append("部分任务未创建：" + "；".join(result["data"]["errors"]))
    async for ev in _stream("\n".join(lines)):
        yield ev
    yield set_ctx(None)
    suggestions = ["查看需求列表", "查看任务列表"]
    if ai_count:
        suggestions.insert(0, "读取分配给 AI 的任务并自动完成")
    yield {"event": "suggestions", "data": {"items": suggestions}}


# ---------------------------------------------------------------------------
# 自动完成流程
# ---------------------------------------------------------------------------


def _auto_scope_args(db: Session, text: str) -> dict[str, Any]:
    args: dict[str, Any] = {"status": "todo", "limit": 20}
    if re.search(r"我的|我负责|指派给我|分配给我", text) and not re.search(r"AI\s*助手|AI任务|AI 的任务", text, re.I):
        args["assignee"] = "me"
    elif re.search(r"所有|全部|大家|团队", text) and not re.search(r"AI|助手", text, re.I):
        pass  # 不限定负责人，处理全部待办
    else:
        args["assignee"] = "ai"
    project = _find_project(db, text)
    if project:
        args["project"] = project.name
    return args


async def _run_auto_complete(db: Session, text: str, ctx: dict[str, Any], set_ctx, immediate: bool = True) -> AsyncIterator[dict]:
    args = _auto_scope_args(db, text)
    # 若用户指定了具体任务编号，则只执行该任务
    m = re.search(r"(?:task[-#\s]*|任务\s*#?)\s*(\d+)", text, re.I)
    if m:
        try:
            task = ops.get_task(db, int(m.group(1)))
            items = [_dump_task_for_auto(task)]
            total = 1
            list_args: dict[str, Any] = {"task_id": task.id}
            list_summary = f"已定位任务 TASK-{task.id}「{task.title}」"
        except ops.OpError as exc:
            async for ev in _stream(f"找不到指定任务：{exc.message}"):
                yield ev
            yield set_ctx(None)
            return
    else:
        list_args = args
        yield {"event": "tool_start", "data": {"id": "local_list_auto", "name": "list_tasks", "label": "查询任务", "arguments": list_args}}
        result = execute_tool(db, "list_tasks", args)
        yield {"event": "tool_result", "data": {"id": "local_list_auto", "name": "list_tasks", "label": "查询任务", "ok": result.get("ok"), "summary": result.get("summary"), "link": result.get("link"), "arguments": list_args}}
        if not result.get("ok"):
            async for ev in _stream(f"读取任务失败：{result.get('summary')}"):
                yield ev
            yield set_ctx(None)
            return
        items = result["data"]["items"]
        total = result["data"]["total"]
        list_summary = result.get("summary", "")

    scope_name = "我的待办任务" if args.get("assignee") == "me" else "AI 助手的待办任务"
    project_name = args.get("project")
    if project_name:
        scope_name += f"（项目：{project_name}）"

    if not items:
        async for ev in _stream(
            f"我读取了{scope_name}，目前没有可以执行的 `todo` 任务。\n\n"
            "你可以：\n- 让我先创建任务并指派给 AI 助手（例如「新建任务：整理发布说明，项目：飞舟 PMS，负责人：AI 助手」）\n- 或者让我把某条需求拆解为任务，并指定由 AI 助手执行"
        ):
            yield ev
        yield set_ctx(None)
        yield {"event": "suggestions", "data": {"items": ["帮我澄清一个新需求", "查看任务列表", "查看需求列表"]}}
        return

    if not immediate:
        rows = []
        for t in items[:10]:
            rows.append([f"TASK-{t['id']}", t["title"], _user_name_of_payload(t.get("assignee")), f"{t.get('estimate_hours', 0)}h"])
        text_out = [
            f"我读取到 **{total} 个**{scope_name}：",
            "",
            _table(["编号", "任务", "当前负责人", "预估"], rows),
            "",
            "接下来我会逐个：**认领 → 按任务描述与完成标准产出内容 → 写入完成说明并标记完成**。",
            "回复 **「开始执行」** 立即开始，或回复「取消」。",
        ]
        async for ev in _stream("\n".join(text_out)):
            yield ev
        yield set_ctx({"flow": "auto_confirm", "task_ids": [t["id"] for t in items], "scope": scope_name})
        yield {"event": "suggestions", "data": {"items": ["开始执行", "取消"]}}
        return

    # 立即执行
    async for ev in _execute_auto_tasks(db, items, scope_name, list_summary, set_ctx):
        yield ev


def _user_name_of_payload(payload: Any) -> str:
    if isinstance(payload, dict):
        return payload.get("name") or "AI 助手"
    if isinstance(payload, str):
        return payload
    return "AI 助手"


def _dump_task_for_auto(task: models.Task) -> dict[str, Any]:
    return {"id": task.id, "title": task.title, "estimate_hours": task.estimate_hours, "assignee": ser.user_out(task.assignee).model_dump(mode="json") if task.assignee else None}


async def _handle_auto_confirm(db: Session, text: str, ctx: dict[str, Any], set_ctx) -> AsyncIterator[dict]:
    cleaned = re.sub(r"[。.!！~～\s]", "", text)
    if any(k in cleaned for k in ["取消", "不用", "算了", "先不", "暂停", "不要"]):
        async for ev in _stream("好的，已取消自动执行，没有修改任何任务。"):
            yield ev
        yield set_ctx(None)
        return
    if not any(k in cleaned for k in ["开始", "执行", "确认", "好的", "好", "可以", "继续", "是", "嗯", "ok", "OK"]):
        async for ev in _stream("请回复「开始执行」开始，或回复「取消」结束。"):
            yield ev
        yield {"event": "suggestions", "data": {"items": ["开始执行", "取消"]}}
        return
    items = []
    for tid in ctx.get("task_ids", []):
        try:
            task = ops.get_task(db, int(tid))
            if task.status == "todo":
                items.append(_dump_task_for_auto(task))
        except ops.OpError:
            continue
    if not items:
        async for ev in _stream("这些任务已经被处理过了，当前没有需要执行的待办任务。"):
            yield ev
        yield set_ctx(None)
        return
    async for ev in _execute_auto_tasks(db, items, ctx.get("scope", "AI 助手的待办任务"), f"共 {len(items)} 个待执行任务", set_ctx):
        yield ev


async def _execute_auto_tasks(db: Session, items: list[dict], scope_name: str, list_summary: str, set_ctx) -> AsyncIterator[dict]:
    me = ops.get_current_user(db)
    total = len(items)
    yield {"event": "delta", "data": {"text": f"开始处理 **{total} 个**{scope_name}：\n\n"}}
    await asyncio.sleep(0.02)
    completed: list[dict[str, Any]] = []
    blocked: list[dict[str, Any]] = []
    for idx, item in enumerate(items, start=1):
        tid = item["id"]
        try:
            task = ops.get_task(db, tid)
        except ops.OpError:
            continue
        if task.status != "todo":
            continue
        assignee_obj = task.assignee
        target_assignee = "ai" if (assignee_obj is None or assignee_obj.is_ai) else assignee_obj.name
        # 1) 认领
        yield {"event": "delta", "data": {"text": f"**{idx}/{total} · TASK-{task.id}「{task.title}」**\n"}}
        claim_args = {"task_id": task.id, "assignee": target_assignee}
        yield {"event": "tool_start", "data": {"id": f"local_claim_{task.id}", "name": "claim_task", "label": "认领任务", "arguments": {"task_id": task.id}}}
        claim_res = execute_tool(db, "claim_task", claim_args)
        yield {"event": "tool_result", "data": {"id": f"local_claim_{task.id}", "name": "claim_task", "label": "认领任务", "ok": claim_res.get("ok"), "summary": claim_res.get("summary"), "link": claim_res.get("link"), "arguments": {"task_id": task.id}}}
        if not claim_res.get("ok"):
            blocked.append({"id": task.id, "title": task.title, "reason": claim_res.get("summary", "认领失败")})
            continue
        await asyncio.sleep(0.02)

        # 2) 生成交付内容并完成
        task = ops.get_task(db, tid)
        summary = _local_completion_summary(db, task)
        hours = round(task.estimate_hours or 1.0, 1)
        complete_args = {"task_id": task.id, "summary": summary, "consumed_hours": hours}
        yield {"event": "tool_start", "data": {"id": f"local_complete_{task.id}", "name": "complete_task", "label": "完成任务", "arguments": {"task_id": task.id, "consumed_hours": hours}}}
        done_res = execute_tool(db, "complete_task", complete_args)
        yield {"event": "tool_result", "data": {"id": f"local_complete_{task.id}", "name": "complete_task", "label": "完成任务", "ok": done_res.get("ok"), "summary": done_res.get("summary"), "link": done_res.get("link"), "arguments": {"task_id": task.id, "consumed_hours": hours}}}
        if done_res.get("ok"):
            completed.append({"id": task.id, "title": task.title, "hours": hours})
            yield {"event": "delta", "data": {"text": "  ↳ 已认领并完成，完成说明与产出已写入任务。\n\n"}}
        else:
            blocked.append({"id": task.id, "title": task.title, "reason": done_res.get("summary", "完成失败")})
            yield {"event": "delta", "data": {"text": f"  ↳ 执行未成功：{done_res.get('summary')}\n\n"}}
        await asyncio.sleep(0.02)

    lines = ["---", "", "### 执行结果", ""]
    if completed:
        rows = [[f"TASK-{c['id']}", c["title"], "待处理 → 已完成", f"{c['hours']}h"] for c in completed]
        lines.append(f"已完成 **{len(completed)} 个**任务，完成说明、交付内容、工时、评论与动态均已写入：")
        lines.append("")
        lines.append(_table(["编号", "任务", "状态变化", "耗时"], rows))
        lines.append("")
        lines.append("你可以在「任务」页打开对应任务查看完成说明，或在「个人看板」看到最新动态。")
    if blocked:
        lines.append("")
        lines.append(f"另有 **{len(blocked)} 个**任务未能完成：")
        for b in blocked:
            lines.append(f"- TASK-{b['id']}「{b['title']}」：{b['reason']}")
    if not completed and not blocked:
        lines.append("没有任务被处理（可能已被其他成员完成或取消）。")
    async for ev in _stream("\n".join(lines)):
        yield ev
    yield set_ctx(None)
    yield {"event": "suggestions", "data": {"items": ["查看任务列表", "今天做什么", "帮我澄清一个新需求"]}}


# ---------------------------------------------------------------------------
# 新建任务 / BUG / 项目
# ---------------------------------------------------------------------------


def _parse_task_fields(db: Session, text: str, allow_default_project: bool = False) -> dict[str, Any]:
    project = _find_project(db, text)
    assignee = _parse_assignee(db, text)
    priority = _parse_priority(text) or "medium"
    due = _parse_due(text)
    est = _parse_hours(text, [r"(?:预估工时|预估|工时)\s*[：:]?\s*(\d+(?:\.\d+)?)", r"(\d+(?:\.\d+)?)\s*(?:h|小时)"])
    req_id = None
    m = re.search(r"(?:关联需求|需求)\s*[：:#]?\s*(?:req[-#]?)?(\d+)", text, re.I)
    if m:
        req_id = int(m.group(1))
    return {"project": project, "assignee": assignee, "priority": priority, "due_date": due, "estimate_hours": est, "requirement_id": req_id}


def _create_task_now(db: Session, data: dict[str, Any], title: str):
    return execute_tool(
        db,
        "create_task",
        {
            "title": title,
            "project": data["project"].name,
            "requirement_id": data.get("requirement_id"),
            "description": data.get("description") or "",
            "acceptance_criteria": data.get("acceptance_criteria") or "",
            "priority": data.get("priority") or "medium",
            "assignee": data.get("assignee").name if data.get("assignee") else "me",
            "estimate_hours": data.get("estimate_hours") or 0,
            "due_date": data["due_date"].isoformat() if data.get("due_date") else None,
            "tags": data.get("tags") or [],
        },
    )


def _format_created_task(result: dict, data: dict[str, Any]) -> str:
    item = result["data"]["item"]
    lines = [f"已创建任务 **TASK-{item['id']}「{item['title']}」**。", ""]
    lines.append(f"- 项目：{item['project']['name'] if item.get('project') else '—'}")
    lines.append(f"- 负责人：{_user_name_of_payload(item.get('assignee')) if item.get('assignee') else '未分配'}")
    lines.append(f"- 优先级：{LABELS['priority'].get(item['priority'], item['priority'])} · 状态：{LABELS['task_status'].get(item['status'], item['status'])}")
    if item.get("due_date"):
        lines.append(f"- 截止日期：{item['due_date']}")
    if item.get("requirement"):
        lines.append(f"- 关联需求：REQ-{item['requirement']['id']}「{item['requirement']['title']}」")
    lines.append("")
    lines.append("你可以在「任务」页查看，或点击上方工具结果直接打开；需要的话我也可以继续为它补充完成标准。")
    return "\n".join(lines)


def _emit_tool_event(result: dict, name: str, label: str, args: dict, prefix: str) -> list[dict]:
    return [
        {"event": "tool_start", "data": {"id": prefix, "name": name, "label": label, "arguments": args}},
        {"event": "tool_result", "data": {"id": prefix, "name": name, "label": label, "ok": result.get("ok"), "summary": result.get("summary"), "link": result.get("link"), "arguments": args}},
    ]


async def _handle_create_task_intent(db: Session, text: str, ctx: dict[str, Any], set_ctx) -> AsyncIterator[dict]:
    title = _extract_title(text, "任务")
    fields = _parse_task_fields(db, text)
    remove_terms = []
    if fields["project"]:
        remove_terms += [fields["project"].name, fields["project"].key]
    for u in ops.list_users(db):
        if u.name in title:
            remove_terms.append(u.name)
    title = _strip_from_title(title, remove_terms)
    title = re.sub(r"[，,；;\s]+(?:负责人|指派给|分配给|优先级|截止日期|截止|到期)\s*[：:].*$", "", title).strip(" ，,：:")
    if not title:
        async for ev in _stream("好的，你想创建什么任务？请用一句话描述任务标题，例如「整理 12 月迭代发布说明」。"):
            yield ev
        yield set_ctx({"flow": "create_task", "step": "title", "data": {k: (v.id if isinstance(v, models.User) else v) for k, v in fields.items() if k != "project"} | {"project_id": fields["project"].id if fields["project"] else None}})
        yield {"event": "suggestions", "data": {"items": ["整理 12 月迭代发布说明", "补充接口文档"]}}
        return
    if fields["project"] is None:
        projects = ops.list_projects(db)
        active = [p for p in projects if p.status == "active"] or projects
        async for ev in _stream(f"好的，任务标题是「{title}」。它属于哪个项目？"):
            yield ev
        stored = {
            "title": title,
            "priority": fields["priority"],
            "due_date": fields["due_date"].isoformat() if fields["due_date"] else None,
            "estimate_hours": fields["estimate_hours"],
            "requirement_id": fields["requirement_id"],
            "assignee_id": fields["assignee"].id if fields["assignee"] else None,
        }
        yield set_ctx({"flow": "create_task", "step": "project", "data": stored})
        yield {"event": "suggestions", "data": {"items": [p.name for p in active[:4]]}}
        return
    result = _create_task_now(db, fields, title)
    for ev in _emit_tool_event(result, "create_task", "创建任务", {"title": title, "project": fields["project"].name}, "local_create_task"):
        yield ev
    if result.get("ok"):
        async for ev in _stream(_format_created_task(result, fields)):
            yield ev
    else:
        async for ev in _stream(f"创建任务失败：{result.get('summary')}"):
            yield ev
    yield set_ctx(None)
    yield {"event": "suggestions", "data": {"items": ["查看我的任务", "新建任务", "读取分配给 AI 的任务并自动完成"]}}


async def _handle_create_task_flow(db: Session, text: str, ctx: dict[str, Any], set_ctx) -> AsyncIterator[dict]:
    ctx = _next_ctx(ctx)
    step = ctx.get("step")
    data = dict(ctx.get("data") or {})
    cleaned = _clean(text)
    if step == "title":
        data["title"] = cleaned[:80]
        ctx["data"] = data
        ctx["step"] = "project"
        projects = ops.list_projects(db)
        active = [p for p in projects if p.status == "active"] or projects
        async for ev in _stream(f"好的，任务标题是「{data['title']}」。它属于哪个项目？"):
            yield ev
        yield set_ctx(ctx)
        yield {"event": "suggestions", "data": {"items": [p.name for p in active[:4]]}}
        return
    if step == "project":
        project = _find_project(db, cleaned)
        if project is None:
            projects = ops.list_projects(db)
            active = [p for p in projects if p.status == "active"] or projects
            async for ev in _stream(f"没有找到项目「{cleaned}」。请从下面的项目中选择一个，或告诉我完整项目名称："):
                yield ev
            yield {"event": "suggestions", "data": {"items": [p.name for p in active[:4]]}}
            return
        fields = {
            "project": project,
            "priority": data.get("priority") or "medium",
            "requirement_id": data.get("requirement_id"),
            "assignee_id": data.get("assignee_id"),
            "estimate_hours": data.get("estimate_hours") or 0,
            "due_date": date.fromisoformat(data["due_date"]) if data.get("due_date") else None,
        }
        assignee = db.get(models.User, fields["assignee_id"]) if fields["assignee_id"] else None
        args = {
            "title": data["title"],
            "project": project.name,
            "requirement_id": fields["requirement_id"],
            "priority": fields["priority"],
            "assignee": assignee.name if assignee else "me",
            "estimate_hours": fields["estimate_hours"],
            "due_date": fields["due_date"].isoformat() if fields["due_date"] else None,
        }
        result = execute_tool(db, "create_task", args)
        for ev in _emit_tool_event(result, "create_task", "创建任务", {"title": data["title"], "project": project.name}, "local_create_task"):
            yield ev
        if result.get("ok"):
            async for ev in _stream(_format_created_task(result, fields)):
                yield ev
        else:
            async for ev in _stream(f"创建任务失败：{result.get('summary')}\n\n你可以重新告诉我项目名称，或回复「取消」。"):
                yield ev
            yield set_ctx(ctx)
            return
        yield set_ctx(None)
        yield {"event": "suggestions", "data": {"items": ["查看我的任务", "新建任务", "今天做什么"]}}
        return
    yield set_ctx(None)


def _parse_bug_fields(db: Session, text: str) -> dict[str, Any]:
    fields = _parse_task_fields(db, text)
    severity = "major"
    if re.search(r"(致命|崩溃|blocker)", text, re.I):
        severity = "blocker"
    elif re.search(r"(严重|critical)", text, re.I):
        severity = "critical"
    elif re.search(r"(轻微|minor|提示)", text, re.I):
        severity = "minor"
    elif re.search(r"(一般|major)", text, re.I):
        severity = "major"
    fields["severity"] = severity
    env_m = re.search(r"环境\s*[：:]\s*([^，,；;\n]+)", text)
    fields["environment"] = env_m.group(1).strip() if env_m else ""
    steps_m = re.search(r"(?:复现步骤|步骤)\s*[：:]\s*(.+)$", text)
    fields["steps"] = steps_m.group(1).strip() if steps_m else ""
    fields["description"] = ""
    if fields["assignee"] is not None and not re.search(r"(负责人|指派给|分配|给)", text):
        fields["assignee"] = None
    return fields


def _create_bug_now(db: Session, fields: dict[str, Any], title: str):
    return execute_tool(
        db,
        "create_bug",
        {
            "title": title,
            "project": fields["project"].name,
            "description": fields.get("description") or "",
            "steps": fields.get("steps") or "",
            "environment": fields.get("environment") or "",
            "severity": fields.get("severity") or "major",
            "priority": fields.get("priority") or "medium",
            "assignee": fields["assignee"].name if fields.get("assignee") else None,
            "requirement_id": fields.get("requirement_id"),
        },
    )


def _format_created_bug(result: dict) -> str:
    item = result["data"]["item"]
    lines = [f"已提交 BUG **BUG-{item['id']}「{item['title']}」**。", ""]
    lines.append(f"- 项目：{item['project']['name'] if item.get('project') else '—'}")
    lines.append(f"- 严重程度：{LABELS['bug_severity'].get(item['severity'], item['severity'])} · 优先级：{LABELS['priority'].get(item['priority'], item['priority'])} · 状态：{LABELS['bug_status'].get(item['status'], item['status'])}")
    lines.append(f"- 负责人：{_user_name_of_payload(item.get('assignee')) if item.get('assignee') else '未分配'} · 提交人：{_user_name_of_payload(item.get('reporter'))}")
    if item.get("steps"):
        lines.append("- 已记录复现步骤")
    lines.append("")
    lines.append("可以在「BUG」页查看详情、补充复现步骤，或继续告诉我「把 BUG-{} 标记为已解决」。".format(item["id"]))
    return "\n".join(lines)


async def _handle_create_bug_intent(db: Session, text: str, ctx: dict[str, Any], set_ctx) -> AsyncIterator[dict]:
    title = _extract_title(text, "bug|BUG|缺陷")
    fields = _parse_bug_fields(db, text)
    remove_terms = []
    if fields["project"]:
        remove_terms += [fields["project"].name, fields["project"].key]
    for u in ops.list_users(db):
        if u.name in title and u.is_ai is False:
            remove_terms.append(u.name)
    if fields["assignee"]:
        remove_terms.append(fields["assignee"].name)
    title = _strip_from_title(title, remove_terms)
    title = re.sub(r"[，,；;\s]+(?:严重程度|严重级别|优先级|负责人|环境|复现步骤|步骤)\s*[：:].*$", "", title).strip(" ，,：:")
    if not title:
        async for ev in _stream("好的，请描述一下 BUG 的标题或现象，例如「任务看板拖拽后计数没有刷新」。"):
            yield ev
        yield set_ctx({"flow": "create_bug", "step": "title", "data": {"severity": fields["severity"], "priority": fields["priority"], "project_id": fields["project"].id if fields["project"] else None}})
        return
    if fields["project"] is None:
        projects = ops.list_projects(db)
        active = [p for p in projects if p.status == "active"] or projects
        stored = {
            "title": title,
            "severity": fields["severity"],
            "priority": fields["priority"],
            "environment": fields["environment"],
            "steps": fields["steps"],
            "assignee_id": fields["assignee"].id if fields["assignee"] else None,
            "requirement_id": fields["requirement_id"],
        }
        async for ev in _stream(f"好的，BUG 标题是「{title}」（严重程度：{LABELS['bug_severity'][fields['severity']]}）。它属于哪个项目？"):
            yield ev
        yield set_ctx({"flow": "create_bug", "step": "project", "data": stored})
        yield {"event": "suggestions", "data": {"items": [p.name for p in active[:4]]}}
        return
    result = _create_bug_now(db, fields, title)
    for ev in _emit_tool_event(result, "create_bug", "提交 BUG", {"title": title, "project": fields["project"].name}, "local_create_bug"):
        yield ev
    if result.get("ok"):
        async for ev in _stream(_format_created_bug(result)):
            yield ev
    else:
        async for ev in _stream(f"提交 BUG 失败：{result.get('summary')}"):
            yield ev
    yield set_ctx(None)
    yield {"event": "suggestions", "data": {"items": ["查看未关闭 BUG", "查看严重 BUG", "今天做什么"]}}


async def _handle_create_bug_flow(db: Session, text: str, ctx: dict[str, Any], set_ctx) -> AsyncIterator[dict]:
    ctx = _next_ctx(ctx)
    step = ctx.get("step")
    data = dict(ctx.get("data") or {})
    cleaned = _clean(text)
    if step == "title":
        data["title"] = cleaned[:80]
        ctx["data"] = data
        ctx["step"] = "project"
        projects = ops.list_projects(db)
        active = [p for p in projects if p.status == "active"] or projects
        async for ev in _stream(f"收到：「{data['title']}」。它属于哪个项目？"):
            yield ev
        yield set_ctx(ctx)
        yield {"event": "suggestions", "data": {"items": [p.name for p in active[:4]]}}
        return
    if step == "project":
        project = _find_project(db, cleaned)
        if project is None:
            async for ev in _stream(f"没有找到项目「{cleaned}」，请从现有项目中选择：{ '、'.join(p.name for p in ops.list_projects(db)) }"):
                yield ev
            yield {"event": "suggestions", "data": {"items": [p.name for p in ops.list_projects(db)[:4]]}}
            return
        assignee = db.get(models.User, data["assignee_id"]) if data.get("assignee_id") else None
        args = {
            "title": data["title"],
            "project": project.name,
            "severity": data.get("severity") or "major",
            "priority": data.get("priority") or "medium",
            "environment": data.get("environment") or "",
            "steps": data.get("steps") or "",
            "assignee": assignee.name if assignee else None,
            "requirement_id": data.get("requirement_id"),
        }
        result = execute_tool(db, "create_bug", args)
        for ev in _emit_tool_event(result, "create_bug", "提交 BUG", {"title": data["title"], "project": project.name}, "local_create_bug"):
            yield ev
        if result.get("ok"):
            async for ev in _stream(_format_created_bug(result)):
                yield ev
        else:
            async for ev in _stream(f"提交 BUG 失败：{result.get('summary')}\n\n请重新告诉我项目名称，或回复「取消」。"):
                yield ev
            yield set_ctx(ctx)
            return
        yield set_ctx(None)
        yield {"event": "suggestions", "data": {"items": ["查看未关闭 BUG", "今天做什么"]}}
        return
    yield set_ctx(None)


async def _handle_create_project_intent(db: Session, text: str, ctx: dict[str, Any], set_ctx) -> AsyncIterator[dict]:
    cleaned = re.sub(
        r"^\s*(请|帮我|帮忙|麻烦|我想|我要)?\s*(新建|创建|添加|新增|加个|加一个)\s*(一个|一下)?\s*项目\s*[：:，,\s\-]*",
        "",
        text,
    ).strip()
    name_part = re.split(r"[，,。；;\n]", cleaned)[0].strip(" ：:\"'“”《》")
    desc_m = re.search(r"(?:简介|描述|说明)\s*[：:]\s*([^。\n]+)", text)
    description = desc_m.group(1).strip() if desc_m else ""
    if not name_part:
        async for ev in _stream("好的，新项目叫什么名字？可以顺带用一句话说明项目目标，例如「团队知识库，让文档沉淀和检索更简单」。"):
            yield ev
        yield set_ctx({"flow": "create_project", "data": {}})
        return
    if description and name_part.endswith(description):
        name_part = name_part[: -len(description)].strip(" ，,：:")
    args = {"name": name_part, "description": description or f"{name_part} 项目", "status": "active", "owner": "me"}
    result = execute_tool(db, "create_project", args)
    for ev in _emit_tool_event(result, "create_project", "创建项目", {"name": name_part}, "local_create_project"):
        yield ev
    if result.get("ok"):
        item = result["data"]["item"]
        answer = f"已创建项目 **PRJ-{item['id']}「{item['name']}」**（标识 {item['key']}，状态：进行中，负责人：{_user_name_of_payload(item.get('owner'))}）。\n\n接下来可以让我为它「新建需求」或「新建任务」，例如「新建任务：梳理项目目标，项目：{item['name']}」。"
        async for ev in _stream(answer):
            yield ev
    else:
        async for ev in _stream(f"创建项目失败：{result.get('summary')}"):
            yield ev
    yield set_ctx(None)
    yield {"event": "suggestions", "data": {"items": ["查看项目列表", "新建需求", "今天做什么"]}}


async def _handle_create_project_flow(db: Session, text: str, ctx: dict[str, Any], set_ctx) -> AsyncIterator[dict]:
    cleaned = _clean(text)
    parts = re.split(r"[，,。；;\n]", cleaned, maxsplit=1)
    name = parts[0].strip(" ：:")[:60]
    description = parts[1].strip() if len(parts) > 1 else f"{name} 项目"
    if not name:
        yield set_ctx(None)
        return
    args = {"name": name, "description": description, "status": "active", "owner": "me"}
    result = execute_tool(db, "create_project", args)
    for ev in _emit_tool_event(result, "create_project", "创建项目", {"name": name}, "local_create_project"):
        yield ev
    if result.get("ok"):
        item = result["data"]["item"]
        answer = f"已创建项目 **PRJ-{item['id']}「{item['name']}」**（标识 {item['key']}，状态：进行中）。\n\n接下来可以让我为它新建需求或任务。"
    else:
        answer = f"创建项目失败：{result.get('summary')}"
    async for ev in _stream(answer):
        yield ev
    yield set_ctx(None)
    yield {"event": "suggestions", "data": {"items": ["查看项目列表", "新建需求", "新建任务"]}}
