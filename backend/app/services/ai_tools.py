"""AI 工具定义与执行器。UI 内的 AI 助手与本地模式共用这一层；所有工具都落到真实业务操作。"""

from __future__ import annotations

import json
from datetime import date
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import models
from ..constants import (
    BUG_SEVERITIES,
    BUG_STATUSES,
    ENTITY_LABELS,
    LABELS,
    PRIORITIES,
    PROJECT_STATUSES,
    REQUIREMENT_CATEGORIES,
    REQUIREMENT_STATUSES,
    TASK_STATUSES,
)
from ..utils import local_today
from . import ops, tx
from . import serializers as ser
from .tx import ReadOnlyViolation, read_only, transaction

READ_TOOLS = frozenset(
    {
        "get_overview",
        "list_members",
        "list_projects",
        "list_requirements",
        "get_requirement",
        "list_tasks",
        "get_task",
        "list_bugs",
        "get_bug",
    }
)

APPROVAL_REQUIRED_TOOLS = frozenset(
    {
        "delete_project",
        "delete_requirement",
        "delete_task",
        "delete_bug",
        "decompose_requirement",
    }
)


def requires_approval(name: str) -> bool:
    return name in APPROVAL_REQUIRED_TOOLS


def _nullable(value: Any) -> Any:
    if isinstance(value, str):
        text = value.strip()
        if text.lower() in {"", "null", "none", "nil", "未分配", "无", "不指定", "不关联"}:
            return None
        return text
    return value


def _parse_date(value: Any, field: str = "日期") -> date | None:
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    try:
        if isinstance(value, date):
            return value
        return date.fromisoformat(str(value).strip()[:10])
    except ValueError as exc:
        raise ops.OpError(f"{field}格式应为 YYYY-MM-DD，收到：{value}") from exc


def _project_ref(db: Session, ref: Any) -> models.Project:
    if ref is None or (isinstance(ref, str) and not ref.strip()):
        raise ops.OpError("缺少项目信息，请先指定项目（名称、标识或 ID）")
    if isinstance(ref, (int, float)) and not isinstance(ref, bool):
        return ops.get_project(db, int(ref))
    text = str(ref).strip().lstrip("#")
    if text.isdigit():
        project = db.get(models.Project, int(text))
        if project is not None:
            return project
    projects = ops.list_projects(db)
    for p in projects:
        if p.name == text or p.key.lower() == text.lower():
            return p
    matches = [p for p in projects if text.lower() in p.name.lower() or text.lower() in p.key.lower()]
    if len(matches) == 1:
        return matches[0]
    if len(matches) > 1:
        raise ops.OpError(f"项目「{text}」匹配到多个结果：{'、'.join(p.name for p in matches)}，请使用完整名称或 ID")
    raise ops.OpError(f"找不到项目「{text}」。现有项目：{'；'.join(f'#{p.id} {p.name}（{p.key}）' for p in projects)}")


def _user_ref(db: Session, ref: Any) -> models.User | None:
    cleaned = _nullable(ref)
    if cleaned is None:
        return None
    return ops.resolve_user(db, cleaned)


def _clean_filter(value: Any) -> str | None:
    cleaned = _nullable(value)
    if cleaned is None:
        return None
    text = str(cleaned).strip()
    if text.lower() in {"all", "全部", "any", "anyone", "所有人"}:
        return None
    return text


def _ok(summary: str, data: Any = None, link: str | None = None) -> dict:
    return {"ok": True, "summary": summary, "data": data, "link": link}


def _err(message: str) -> dict:
    return {"ok": False, "summary": f"执行失败：{message}", "error": message}


def _dump(model) -> dict:
    return model.model_dump(mode="json")


def _overview_data(db: Session) -> dict:
    me = ops.get_current_user(db)
    ai = ops.get_ai_user(db)
    today = local_today()
    tasks, _ = ops.list_tasks(db, limit=200, order_by="due")
    active = [t for t in tasks if t.status not in ("done", "cancelled")]
    my_active = [t for t in active if t.assignee_id == me.id]
    ai_todo = [t for t in active if t.assignee_id == ai.id and t.status == "todo"]
    overdue = [t for t in my_active if t.status in ("todo", "doing") and t.due_date and t.due_date < today]
    due_today = [t for t in my_active if t.status in ("todo", "doing") and t.due_date == today]
    reqs, _ = ops.list_requirements(db, limit=200)
    bugs, _ = ops.list_bugs(db, limit=200)
    projects = ops.list_projects(db)
    project_stats = ops.project_stats_map(db, [p.id for p in projects])
    return {
        "today": today.isoformat(),
        "current_user": ser.user_out(me).model_dump(mode="json"),
        "stats": {
            "active_projects": len([p for p in projects if p.status == "active"]),
            "my_todo": len([t for t in my_active if t.status == "todo"]),
            "my_doing": len([t for t in my_active if t.status == "doing"]),
            "overdue_tasks": len(overdue),
            "due_today_tasks": len(due_today),
            "open_requirements": len([r for r in reqs if r.status not in ("done", "closed")]),
            "clarifying_requirements": len([r for r in reqs if r.status == "clarifying"]),
            "open_bugs": len([b for b in bugs if b.status in ("open", "confirmed")]),
            "critical_bugs": len([b for b in bugs if b.status in ("open", "confirmed") and b.severity in ("blocker", "critical")]),
            "ai_todo_tasks": len(ai_todo),
        },
        "projects": [
            {
                "id": p.id,
                "name": p.name,
                "key": p.key,
                "status": p.status,
                "progress": project_stats[p.id].progress if p.id in project_stats else 0,
            }
            for p in projects
        ],
        "my_tasks": [
            {
                "id": t.id,
                "title": t.title,
                "status": t.status,
                "priority": t.priority,
                "due_date": t.due_date.isoformat() if t.due_date else None,
                "project": t.project.key if t.project else None,
                "overdue": bool(t.due_date and t.due_date < today and t.status in ("todo", "doing")),
            }
            for t in sorted(my_active, key=lambda x: ({"urgent": 0, "high": 1, "medium": 2, "low": 3}.get(x.priority, 9), x.due_date or date.max))[:12]
        ],
        "ai_todo_tasks": [
            {"id": t.id, "title": t.title, "project": t.project.name if t.project else None, "estimate_hours": t.estimate_hours}
            for t in ai_todo
        ],
    }


def describe_action(db: Session, name: str, args: dict[str, Any]) -> str:
    """生成高风险操作的影响预览，用于审批卡片展示。解析失败时回退为参数摘要。"""
    try:
        if name == "delete_project":
            project = _project_ref(db, args.get("project_id"))
            return (
                f"将删除项目 PRJ-{project.id}「{project.name}」，并级联删除其下 "
                f"{len(project.requirements)} 条需求、{len(project.tasks)} 个任务、{len(project.bugs)} 个 BUG，且不可恢复。"
            )
        if name == "delete_requirement":
            req = ops.get_requirement(db, int(args.get("requirement_id")))
            return f"将删除需求 REQ-{req.id}「{req.title}」，{len(req.tasks)} 个关联任务将保留但解除关联。"
        if name == "delete_task":
            task = ops.get_task(db, int(args.get("task_id")))
            return f"将删除任务 TASK-{task.id}「{task.title}」，且不可恢复。"
        if name == "delete_bug":
            bug = ops.get_bug(db, int(args.get("bug_id")))
            return f"将删除 BUG BUG-{bug.id}「{bug.title}」，且不可恢复。"
        if name == "decompose_requirement":
            req = ops.get_requirement(db, int(args.get("requirement_id")))
            raw_tasks = args.get("tasks") or []
            titles = [str(item.get("title") or "").strip() for item in raw_tasks if isinstance(item, dict)]
            titles = [t for t in titles if t]
            preview = "、".join(titles[:6]) + (" 等" if len(titles) > 6 else "")
            return f"将为需求 REQ-{req.id}「{req.title}」一次性创建 {len(raw_tasks)} 个任务" + (f"：{preview}" if preview else "")
    except Exception:
        pass
    raw = json.dumps(args or {}, ensure_ascii=False)
    return f"将执行「{tool_label(name)}」，参数：{raw[:200]}"


class _Rollback(Exception):
    """内部哨兵：业务失败时让外层单工具事务回滚。"""

    def __init__(self, result: dict[str, Any]):
        super().__init__("rollback")
        self.result = result


def execute_tool(db: Session, name: str, args: dict[str, Any] | None = None, *, approved: bool = False) -> dict:
    """AI 工具统一入口：读工具走只读会话，写工具走单工具事务，高风险工具需人工审批。"""
    args = args or {}
    if name not in TOOL_MAP:
        return _err(f"未知工具：{name}")
    if name in APPROVAL_REQUIRED_TOOLS and not approved:
        return {
            "ok": False,
            "summary": f"「{tool_label(name)}」需要用户确认后才会执行",
            "error": "approval_required",
            "requires_approval": True,
            "link": None,
        }
    try:
        if name in READ_TOOLS:
            with read_only(db):
                return _dispatch(db, name, args)
        try:
            with transaction(db):
                result = _dispatch(db, name, args)
                if not result.get("ok"):
                    raise _Rollback(result)
                return result
        except _Rollback as rb:
            return rb.result
    except ops.OpError as exc:
        return _err(exc.message)
    except ReadOnlyViolation as exc:
        return _err(f"只读事务拒绝写入：{exc}")
    except (ValueError, TypeError) as exc:
        return _err(f"参数格式错误：{exc}")
    except Exception as exc:  # pragma: no cover - 防御性兜底
        return _err(f"工具执行异常：{exc}")


def _dispatch(db: Session, name: str, args: dict[str, Any]) -> dict:
    args = args or {}
    try:
        ai_user = ops.get_ai_user(db)
        current = ops.get_current_user(db)
        ai_id = ai_user.id

        if name == "get_overview":
            data = _overview_data(db)
            s = data["stats"]
            return _ok(
                f"概况：{s['active_projects']} 个进行中项目，我的待办 {s['my_todo']} / 进行中 {s['my_doing']}，今日到期 {s['due_today_tasks']}，逾期 {s['overdue_tasks']}，未关闭 BUG {s['open_bugs']}，AI 待办 {s['ai_todo_tasks']}",
                data,
                "/",
            )

        if name == "list_members":
            users = ops.list_users(db)
            return _ok(
                f"共 {len(users)} 位成员：{'、'.join(u.name for u in users)}",
                {"items": [ser.user_out(u).model_dump(mode="json") for u in users]},
            )

        # ---------------- 项目 ----------------
        if name == "list_projects":
            status = _clean_filter(args.get("status"))
            projects = ops.list_projects(db, status=status, q=_nullable(args.get("keyword")))
            stats_map = ops.project_stats_map(db, [p.id for p in projects])
            items = []
            for p in projects:
                out = _dump(ser.project_out(p, stats_map.get(p.id)))
                items.append(out)
            summary = f"共 {len(items)} 个项目：" + "；".join(
                f"PRJ-{i['id']} {i['name']}（{LABELS['project_status'].get(i['status'], i['status'])}，进度 {i['stats']['progress']}%）" for i in items
            ) if items else "没有匹配的项目"
            return _ok(summary, {"items": items, "total": len(items)})

        if name == "create_project":
            data = {
                "name": args.get("name"),
                "description": args.get("description") or "",
                "key": _nullable(args.get("key")),
                "status": args.get("status") or "active",
                "owner_id": current.id,
                "start_date": _parse_date(args.get("start_date"), "开始日期"),
                "due_date": _parse_date(args.get("due_date"), "截止日期"),
                "color": args.get("color") or "#3E5C8A",
            }
            project = ops.create_project(db, data, actor_id=current.id)
            stats = ops.project_stats_map(db, [project.id])
            out = _dump(ser.project_out(project, stats.get(project.id)))
            return _ok(f"已创建项目 PRJ-{project.id}「{project.name}」（标识 {project.key}）", {"item": out}, f"/projects/{project.id}")

        if name == "update_project":
            pid = int(args.get("project_id"))
            ref = _project_ref(db, pid)
            data: dict[str, Any] = {}
            for field in ("name", "description", "key", "status", "color"):
                if field in args and args[field] is not None:
                    data[field] = args[field]
            for field in ("start_date", "due_date"):
                if field in args:
                    data[field] = _parse_date(args[field], field)
            if "owner" in args and args["owner"] is not None:
                owner = _user_ref(db, args["owner"])
                data["owner_id"] = owner.id if owner else None
            project = ops.update_project(db, ref.id, data, actor_id=ai_id)
            stats = ops.project_stats_map(db, [project.id])
            out = _dump(ser.project_out(project, stats.get(project.id)))
            return _ok(f"已更新项目 PRJ-{project.id}「{project.name}」", {"item": out}, f"/projects/{project.id}")

        if name == "delete_project":
            ref = _project_ref(db, args.get("project_id"))
            title = ref.name
            pid = ref.id
            ops.delete_project(db, pid, actor_id=ai_id)
            return _ok(f"已删除项目 PRJ-{pid}「{title}」及其需求、任务与 BUG", {"deleted_id": pid}, "/projects")

        # ---------------- 需求 ----------------
        if name == "list_requirements":
            project_id = None
            if _clean_filter(args.get("project")):
                project_id = _project_ref(db, args.get("project")).id
            assignee = None
            if _clean_filter(args.get("assignee")):
                user = _user_ref(db, args.get("assignee"))
                assignee = user.id if user else None
            items, total = ops.list_requirements(
                db,
                project_id=project_id,
                status=_clean_filter(args.get("status")),
                priority=_clean_filter(args.get("priority")),
                assignee_id=assignee,
                q=_nullable(args.get("keyword")),
                limit=min(int(args.get("limit") or 20), 50),
            )
            outs = []
            for r in items:
                o = _dump(ser.requirement_out(r))
                o["description"] = o["description"][:300]
                outs.append(o)
            summary = f"找到 {total} 条需求" + (
                "：" + "；".join(f"REQ-{r['id']}「{r['title']}」[{LABELS['requirement_status'].get(r['status'], r['status'])}]" for r in outs[:8]) + (" 等" if total > 8 else "")
                if outs
                else ""
            )
            return _ok(summary, {"items": outs, "total": total}, "/requirements")

        if name == "get_requirement":
            req = ops.get_requirement(db, int(args.get("requirement_id")))
            out = _dump(ser.requirement_detail(db, req))
            return _ok(
                f"REQ-{req.id}「{req.title}」· {LABELS['requirement_status'].get(req.status, req.status)} · 优先级 {LABELS['priority'].get(req.priority, req.priority)} · 关联任务 {len(req.tasks)} 个",
                {"item": out},
                f"/requirements?open={req.id}",
            )

        if name == "create_requirement":
            project = _project_ref(db, args.get("project") or args.get("project_id"))
            assignee = _user_ref(db, args.get("assignee"))
            data = {
                "title": args.get("title"),
                "project_id": project.id,
                "description": args.get("description") or "",
                "acceptance_criteria": args.get("acceptance_criteria") or "",
                "priority": args.get("priority") or "medium",
                "category": args.get("category") or "feature",
                "status": args.get("status") or "clarifying",
                "source": args.get("source") or "AI 澄清",
                "assignee_id": assignee.id if assignee else None,
                "creator_id": ai_id,
            }
            req = ops.create_requirement(db, data, actor_id=ai_id)
            out = _dump(ser.requirement_detail(db, req))
            return _ok(
                f"已创建需求 REQ-{req.id}「{req.title}」，状态：{LABELS['requirement_status'].get(req.status, req.status)}，所属项目「{project.name}」",
                {"item": out},
                f"/requirements?open={req.id}",
            )

        if name == "update_requirement":
            rid = int(args.get("requirement_id"))
            data: dict[str, Any] = {}
            for field in ("title", "description", "acceptance_criteria", "priority", "category", "status", "source"):
                if field in args and args[field] is not None:
                    data[field] = args[field]
            if "project" in args and _clean_filter(args.get("project")):
                data["project_id"] = _project_ref(db, args.get("project")).id
            if "assignee" in args:
                user = _user_ref(db, args.get("assignee"))
                data["assignee_id"] = user.id if user else None
            req = ops.update_requirement(db, rid, data, actor_id=ai_id)
            out = _dump(ser.requirement_detail(db, req))
            return _ok(f"已更新需求 REQ-{req.id}「{req.title}」", {"item": out}, f"/requirements?open={req.id}")

        if name == "delete_requirement":
            req = ops.get_requirement(db, int(args.get("requirement_id")))
            title, rid = req.title, req.id
            ops.delete_requirement(db, rid, actor_id=ai_id)
            return _ok(f"已删除需求 REQ-{rid}「{title}」，关联任务已解除关联", {"deleted_id": rid}, "/requirements")

        if name == "decompose_requirement":
            req = ops.get_requirement(db, int(args.get("requirement_id")))
            raw_tasks = args.get("tasks") or []
            if not isinstance(raw_tasks, list) or not raw_tasks:
                raise ops.OpError("tasks 不能为空，请提供要创建的任务列表")
            if len(raw_tasks) > 20:
                raise ops.OpError("一次最多拆解 20 个任务")
            created: list[dict] = []
            errors: list[str] = []
            default_assignee = req.assignee.name if req.assignee else None
            for idx, item in enumerate(raw_tasks, start=1):
                if not isinstance(item, dict) or not str(item.get("title") or "").strip():
                    errors.append(f"第 {idx} 项缺少标题")
                    continue
                assignee_ref = item.get("assignee") or args.get("default_assignee")
                if not assignee_ref and default_assignee:
                    assignee_ref = default_assignee
                try:
                    with db.begin_nested():
                        assignee = _user_ref(db, assignee_ref)
                        data = {
                            "title": item.get("title"),
                            "project_id": req.project_id,
                            "requirement_id": req.id,
                            "description": item.get("description") or f"支撑需求 REQ-{req.id}「{req.title}」：{str(item.get('title')).strip()}。",
                            "acceptance_criteria": item.get("acceptance_criteria") or "",
                            "priority": item.get("priority") or req.priority or "medium",
                            "status": "todo",
                            "assignee_id": assignee.id if assignee else None,
                            "estimate_hours": float(item.get("estimate_hours") or 0),
                            "due_date": _parse_date(item.get("due_date"), "截止日期"),
                            "tags": item.get("tags") or [],
                            "creator_id": ai_id,
                        }
                        task = ops.create_task(db, data, actor_id=ai_id)
                        created.append({"id": task.id, "title": task.title, "assignee": task.assignee.name if task.assignee else None, "estimate_hours": task.estimate_hours, "priority": task.priority})
                except Exception as exc:  # 单个任务失败不阻断其余任务
                    errors.append(f"第 {idx} 项「{item.get('title')}」：{exc}")
            if created:
                ops.log_activity(
                    db,
                    entity_type="requirement",
                    entity_id=req.id,
                    project_id=req.project_id,
                    actor_id=ai_id,
                    action="拆解了需求",
                    detail=f"「{req.title}」· 生成 {len(created)} 个任务：" + "、".join(f"TASK-{t['id']}" for t in created[:6]),
                )
                tx.commit(db)
            if not created:
                return _err("未能创建任何任务：" + "；".join(errors))
            summary = f"已将需求 REQ-{req.id}「{req.title}」拆解为 {len(created)} 个任务：" + "；".join(f"TASK-{t['id']}「{t['title']}」" for t in created)
            if errors:
                summary += f"（{len(errors)} 项失败：{'；'.join(errors)}）"
            return _ok(summary, {"requirement_id": req.id, "created": created, "errors": errors}, f"/requirements?open={req.id}")

        # ---------------- 任务 ----------------
        if name == "list_tasks":
            project_id = None
            if _clean_filter(args.get("project")):
                project_id = _project_ref(db, args.get("project")).id
            assignee_id = None
            if _clean_filter(args.get("assignee")):
                user = _user_ref(db, args.get("assignee"))
                assignee_id = user.id if user else None
            due = _clean_filter(args.get("due"))
            if due in {"今天", "今日"}:
                due = "today"
            elif due in {"逾期", "已逾期"}:
                due = "overdue"
            elif due in {"本周", "一周内"}:
                due = "week"
            items, total = ops.list_tasks(
                db,
                project_id=project_id,
                requirement_id=int(args["requirement_id"]) if args.get("requirement_id") else None,
                status=_clean_filter(args.get("status")),
                priority=_clean_filter(args.get("priority")),
                assignee_id=assignee_id,
                q=_nullable(args.get("keyword")),
                due=due,
                limit=min(int(args.get("limit") or 20), 50),
                order_by="due",
            )
            outs = [_dump(ser.task_out(t)) for t in items]
            summary = f"找到 {total} 个任务" + (
                "：" + "；".join(f"TASK-{t['id']}「{t['title']}」[{LABELS['task_status'].get(t['status'], t['status'])}]" for t in outs[:8]) + (" 等" if total > 8 else "")
                if outs
                else ""
            )
            return _ok(summary, {"items": outs, "total": total}, "/tasks")

        if name == "get_task":
            task = ops.get_task(db, int(args.get("task_id")))
            out = _dump(ser.task_detail(db, task))
            return _ok(f"TASK-{task.id}「{task.title}」· {LABELS['task_status'].get(task.status, task.status)}", {"item": out}, f"/tasks?open={task.id}")

        if name == "create_task":
            project = _project_ref(db, args.get("project") or args.get("project_id"))
            requirement_id = args.get("requirement_id")
            if requirement_id is None and args.get("requirement"):
                req_list, _ = ops.list_requirements(db, project_id=project.id, q=str(args.get("requirement")), limit=1)
                if req_list:
                    requirement_id = req_list[0].id
            assignee = _user_ref(db, args.get("assignee"))
            data = {
                "title": args.get("title"),
                "project_id": project.id,
                "requirement_id": int(requirement_id) if requirement_id else None,
                "description": args.get("description") or "",
                "acceptance_criteria": args.get("acceptance_criteria") or "",
                "priority": args.get("priority") or "medium",
                "status": args.get("status") or "todo",
                "assignee_id": assignee.id if assignee else None,
                "estimate_hours": float(args.get("estimate_hours") or 0),
                "due_date": _parse_date(args.get("due_date"), "截止日期"),
                "tags": args.get("tags") or [],
                "creator_id": ai_id,
            }
            task = ops.create_task(db, data, actor_id=ai_id)
            out = _dump(ser.task_detail(db, task))
            return _ok(
                f"已创建任务 TASK-{task.id}「{task.title}」" + (f"，指派给 {task.assignee.name}" if task.assignee else ""),
                {"item": out},
                f"/tasks?open={task.id}",
            )

        if name == "update_task":
            tid = int(args.get("task_id"))
            data: dict[str, Any] = {}
            for field in ("title", "description", "acceptance_criteria", "priority", "status", "completion_note"):
                if field in args and args[field] is not None:
                    data[field] = args[field]
            for field in ("estimate_hours", "consumed_hours"):
                if field in args and args[field] is not None:
                    data[field] = float(args[field])
            if "due_date" in args:
                data["due_date"] = _parse_date(args["due_date"], "截止日期")
            if "start_date" in args:
                data["start_date"] = _parse_date(args["start_date"], "开始日期")
            if "tags" in args and args["tags"] is not None:
                data["tags"] = args["tags"]
            if "assignee" in args:
                user = _user_ref(db, args.get("assignee"))
                data["assignee_id"] = user.id if user else None
            if "requirement_id" in args:
                data["requirement_id"] = int(args["requirement_id"]) if args["requirement_id"] else None
            task = ops.update_task(db, tid, data, actor_id=ai_id)
            out = _dump(ser.task_detail(db, task))
            return _ok(f"已更新任务 TASK-{task.id}「{task.title}」", {"item": out}, f"/tasks?open={task.id}")

        if name == "claim_task":
            tid = int(args.get("task_id"))
            if args.get("assignee"):
                target = _user_ref(db, args.get("assignee"))
                target_id = target.id if target else ai_id
            else:
                target_id = ai_id
            task = ops.claim_task(db, tid, actor_id=ai_id, assignee_id=target_id)
            out = _dump(ser.task_out(task))
            return _ok(f"已认领任务 TASK-{task.id}「{task.title}」，负责人：{task.assignee.name if task.assignee else '未分配'}，状态：进行中", {"item": out}, f"/tasks?open={task.id}")

        if name == "complete_task":
            tid = int(args.get("task_id"))
            summary = str(args.get("summary") or "").strip()
            if not summary:
                raise ops.OpError("completion summary 不能为空，请写明做了什么、产出与验证方式")
            status = args.get("status") or "done"
            if status not in ("done", "todo", "doing"):
                raise ops.OpError("status 仅支持 done / doing / todo")
            hours = args.get("consumed_hours")
            task = ops.complete_task(
                db,
                tid,
                summary=summary,
                consumed_hours=float(hours) if hours is not None else None,
                status=status,
                actor_id=ai_id,
            )
            out = _dump(ser.task_detail(db, task))
            if status == "done":
                msg = f"已完成任务 TASK-{task.id}「{task.title}」· 记录 {task.consumed_hours}h · 完成说明已写入"
            else:
                msg = f"已更新任务 TASK-{task.id}「{task.title}」为「{LABELS['task_status'][status]}」，并记录执行说明"
            return _ok(msg, {"item": out}, f"/tasks?open={task.id}")

        if name == "delete_task":
            task = ops.get_task(db, int(args.get("task_id")))
            title, tid = task.title, task.id
            ops.delete_task(db, tid, actor_id=ai_id)
            return _ok(f"已删除任务 TASK-{tid}「{title}」", {"deleted_id": tid}, "/tasks")

        # ---------------- BUG ----------------
        if name == "list_bugs":
            project_id = None
            if _clean_filter(args.get("project")):
                project_id = _project_ref(db, args.get("project")).id
            assignee_id = None
            if _clean_filter(args.get("assignee")):
                user = _user_ref(db, args.get("assignee"))
                assignee_id = user.id if user else None
            items, total = ops.list_bugs(
                db,
                project_id=project_id,
                status=_clean_filter(args.get("status")),
                severity=_clean_filter(args.get("severity")),
                assignee_id=assignee_id,
                q=_nullable(args.get("keyword")),
                limit=min(int(args.get("limit") or 20), 50),
            )
            outs = []
            for b in items:
                o = _dump(ser.bug_out(b))
                o["description"] = o["description"][:200]
                outs.append(o)
            summary = f"找到 {total} 个 BUG" + (
                "：" + "；".join(f"BUG-{b['id']}「{b['title']}」[{LABELS['bug_status'].get(b['status'], b['status'])}]" for b in outs[:8]) + (" 等" if total > 8 else "")
                if outs
                else ""
            )
            return _ok(summary, {"items": outs, "total": total}, "/bugs")

        if name == "get_bug":
            bug = ops.get_bug(db, int(args.get("bug_id")))
            out = _dump(ser.bug_detail(db, bug))
            return _ok(f"BUG-{bug.id}「{bug.title}」· {LABELS['bug_status'].get(bug.status, bug.status)}", {"item": out}, f"/bugs?open={bug.id}")

        if name == "create_bug":
            project = _project_ref(db, args.get("project") or args.get("project_id"))
            assignee = _user_ref(db, args.get("assignee"))
            data = {
                "title": args.get("title"),
                "project_id": project.id,
                "requirement_id": int(args["requirement_id"]) if args.get("requirement_id") else None,
                "description": args.get("description") or "",
                "steps": args.get("steps") or "",
                "environment": args.get("environment") or "",
                "severity": args.get("severity") or "major",
                "priority": args.get("priority") or "medium",
                "status": args.get("status") or "open",
                "assignee_id": assignee.id if assignee else None,
                "reporter_id": current.id,
                "resolution": args.get("resolution") or "",
            }
            bug = ops.create_bug(db, data, actor_id=ai_id)
            out = _dump(ser.bug_detail(db, bug))
            return _ok(f"已提交 BUG BUG-{bug.id}「{bug.title}」· 严重程度：{LABELS['bug_severity'].get(bug.severity, bug.severity)}", {"item": out}, f"/bugs?open={bug.id}")

        if name == "update_bug":
            bid = int(args.get("bug_id"))
            data: dict[str, Any] = {}
            for field in ("title", "description", "steps", "environment", "severity", "priority", "status", "resolution"):
                if field in args and args[field] is not None:
                    data[field] = args[field]
            if "assignee" in args:
                user = _user_ref(db, args.get("assignee"))
                data["assignee_id"] = user.id if user else None
            bug = ops.update_bug(db, bid, data, actor_id=ai_id)
            out = _dump(ser.bug_detail(db, bug))
            return _ok(f"已更新 BUG BUG-{bug.id}「{bug.title}」· 状态：{LABELS['bug_status'].get(bug.status, bug.status)}", {"item": out}, f"/bugs?open={bug.id}")

        if name == "delete_bug":
            bug = ops.get_bug(db, int(args.get("bug_id")))
            title, bid = bug.title, bug.id
            ops.delete_bug(db, bid, actor_id=ai_id)
            return _ok(f"已删除 BUG BUG-{bid}「{title}」", {"deleted_id": bid}, "/bugs")

        # ---------------- 评论 ----------------
        if name == "add_comment":
            entity_type = str(args.get("entity_type") or "").strip()
            entity_id = int(args.get("entity_id"))
            comment = ops.add_comment(db, entity_type, entity_id, args.get("content") or "", user_id=ai_id)
            return _ok(
                f"已在{ENTITY_LABELS.get(entity_type, entity_type)} #{entity_id} 下发表评论",
                {"comment_id": comment.id, "entity_type": entity_type, "entity_id": entity_id},
            )

        return _err(f"未知工具：{name}")
    except ops.OpError as exc:
        return _err(exc.message)
    except (ValueError, TypeError) as exc:
        return _err(f"参数格式错误：{exc}")
    except Exception as exc:  # pragma: no cover - 防御性兜底
        return _err(f"工具执行异常：{exc}")


def _schema(properties: dict | None = None, required: list[str] | None = None) -> dict:
    return {"type": "object", "properties": properties or {}, "required": required or [], "additionalProperties": True}


_DATE_NOTE = "YYYY-MM-DD，可留空"
_ASSIGNEE_NOTE = "负责人：姓名、'me'（我）或 'ai'（AI 助手）"

TOOLS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "get_overview",
            "description": "获取站点工作概览：进行中项目、当前用户任务统计、今日到期与逾期、AI 待办任务、需求与 BUG 统计。适合回答“今天做什么”“工作简报”“概况”。",
            "parameters": _schema(),
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_members",
            "description": "列出全部成员（含 AI 助手），用于把姓名解析为负责人。",
            "parameters": _schema(),
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_projects",
            "description": "查询项目列表及进度统计。",
            "parameters": _schema({"status": {"type": "string", "enum": PROJECT_STATUSES, "description": "项目状态"}, "keyword": {"type": "string", "description": "名称/标识关键词"}}),
        },
    },
    {
        "type": "function",
        "function": {
            "name": "create_project",
            "description": "创建项目。用户未指定状态时默认 active；负责人默认为当前用户。",
            "parameters": _schema(
                {
                    "name": {"type": "string", "description": "项目名称"},
                    "description": {"type": "string", "description": "项目简介"},
                    "key": {"type": "string", "description": "2-8 位大写字母/数字标识，可留空自动生成"},
                    "status": {"type": "string", "enum": PROJECT_STATUSES, "description": "项目状态"},
                    "start_date": {"type": "string", "description": _DATE_NOTE},
                    "due_date": {"type": "string", "description": _DATE_NOTE},
                },
                ["name"],
            ),
        },
    },
    {
        "type": "function",
        "function": {
            "name": "update_project",
            "description": "更新项目的名称、简介、状态、负责人、日期等。",
            "parameters": _schema(
                {
                    "project_id": {"type": "integer", "description": "项目 ID"},
                    "name": {"type": "string"},
                    "description": {"type": "string"},
                    "key": {"type": "string"},
                    "status": {"type": "string", "enum": PROJECT_STATUSES},
                    "owner": {"type": "string", "description": _ASSIGNEE_NOTE},
                    "start_date": {"type": "string", "description": _DATE_NOTE},
                    "due_date": {"type": "string", "description": _DATE_NOTE},
                },
                ["project_id"],
            ),
        },
    },
    {
        "type": "function",
        "function": {
            "name": "delete_project",
            "description": "删除项目，并级联删除其下所有需求、任务、BUG。仅在用户明确要求删除项目时调用。调用后会进入人工审批，需用户在审批卡片中确认后才真正执行。",
            "parameters": _schema({"project_id": {"type": "integer", "description": "项目 ID"}}, ["project_id"]),
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_requirements",
            "description": "查询需求列表，可按项目、状态、优先级、负责人、关键词过滤。",
            "parameters": _schema(
                {
                    "project": {"type": "string", "description": "项目名称、标识或 ID"},
                    "status": {"type": "string", "enum": REQUIREMENT_STATUSES},
                    "priority": {"type": "string", "enum": PRIORITIES},
                    "assignee": {"type": "string", "description": _ASSIGNEE_NOTE},
                    "keyword": {"type": "string", "description": "标题/描述关键词"},
                    "limit": {"type": "integer", "description": "最多返回条数，默认 20"},
                }
            ),
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_requirement",
            "description": "读取单条需求的完整信息：描述、验收标准、状态、负责人、关联任务与评论。澄清或拆解前必须先读取。",
            "parameters": _schema({"requirement_id": {"type": "integer", "description": "需求 ID"}}, ["requirement_id"]),
        },
    },
    {
        "type": "function",
        "function": {
            "name": "create_requirement",
            "description": "创建需求。project 必填；描述建议使用结构化 Markdown；acceptance_criteria 每行一条可验证标准。",
            "parameters": _schema(
                {
                    "title": {"type": "string", "description": "需求标题"},
                    "project": {"type": "string", "description": "所属项目：名称、标识或 ID（必填）"},
                    "description": {"type": "string", "description": "结构化需求描述：背景与问题、目标、用户场景、范围、不做的事、待定项"},
                    "acceptance_criteria": {"type": "string", "description": "验收标准，每行一条，以 '- ' 开头"},
                    "priority": {"type": "string", "enum": PRIORITIES, "description": "优先级"},
                    "category": {"type": "string", "enum": REQUIREMENT_CATEGORIES, "description": "需求类型"},
                    "status": {"type": "string", "enum": REQUIREMENT_STATUSES, "description": "状态：澄清完成可用 confirmed，仍有待定项用 clarifying，草稿用 draft"},
                    "assignee": {"type": "string", "description": _ASSIGNEE_NOTE},
                    "source": {"type": "string", "description": "需求来源，如 AI 澄清 / 用户访谈"},
                },
                ["title", "project"],
            ),
        },
    },
    {
        "type": "function",
        "function": {
            "name": "update_requirement",
            "description": "更新需求（澄清结果写回、状态流转、调整负责人等）。只需传要修改的字段。",
            "parameters": _schema(
                {
                    "requirement_id": {"type": "integer", "description": "需求 ID"},
                    "title": {"type": "string"},
                    "project": {"type": "string", "description": "新的所属项目名称/标识/ID"},
                    "description": {"type": "string"},
                    "acceptance_criteria": {"type": "string"},
                    "priority": {"type": "string", "enum": PRIORITIES},
                    "category": {"type": "string", "enum": REQUIREMENT_CATEGORIES},
                    "status": {"type": "string", "enum": REQUIREMENT_STATUSES},
                    "assignee": {"type": "string", "description": _ASSIGNEE_NOTE + "；传空字符串表示取消分配"},
                    "source": {"type": "string"},
                },
                ["requirement_id"],
            ),
        },
    },
    {
        "type": "function",
        "function": {
            "name": "delete_requirement",
            "description": "删除需求；关联任务与 BUG 会保留并解除关联。仅在用户明确要求时调用。调用后会进入人工审批，需用户在审批卡片中确认后才真正执行。",
            "parameters": _schema({"requirement_id": {"type": "integer"}}, ["requirement_id"]),
        },
    },
    {
        "type": "function",
        "function": {
            "name": "decompose_requirement",
            "description": "把需求拆解为一组任务并一次性创建，自动关联项目与需求。适合拆成 4-8 个可独立执行、可验收的任务。调用后会进入人工审批，需用户在审批卡片中确认后才真正执行。",
            "parameters": _schema(
                {
                    "requirement_id": {"type": "integer", "description": "要拆解的需求 ID"},
                    "default_assignee": {"type": "string", "description": "未单独指定负责人时的默认负责人；需要 AI 自动执行时传 'ai'"},
                    "tasks": {
                        "type": "array",
                        "description": "任务列表（4-8 个），每个任务需要动作明确的标题与可验证的完成标准",
                        "items": {
                            "type": "object",
                            "properties": {
                                "title": {"type": "string", "description": "任务标题，以动词开头"},
                                "description": {"type": "string", "description": "具体要做什么、涉及哪些模块"},
                                "acceptance_criteria": {"type": "string", "description": "完成标准，每行一条"},
                                "priority": {"type": "string", "enum": PRIORITIES},
                                "estimate_hours": {"type": "number", "description": "预估工时（小时）"},
                                "assignee": {"type": "string", "description": _ASSIGNEE_NOTE},
                                "due_date": {"type": "string", "description": _DATE_NOTE},
                                "tags": {"type": "array", "items": {"type": "string"}},
                            },
                            "required": ["title"],
                        },
                    },
                },
                ["requirement_id", "tasks"],
            ),
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_tasks",
            "description": "查询任务列表，可按项目、需求、状态、优先级、负责人、截止时间、关键词过滤。支持按 due（截止日期）排序。",
            "parameters": _schema(
                {
                    "project": {"type": "string", "description": "项目名称、标识或 ID"},
                    "requirement_id": {"type": "integer", "description": "关联需求 ID"},
                    "status": {"type": "string", "enum": TASK_STATUSES},
                    "priority": {"type": "string", "enum": PRIORITIES},
                    "assignee": {"type": "string", "description": _ASSIGNEE_NOTE},
                    "due": {"type": "string", "description": "截止过滤：today / overdue / week"},
                    "keyword": {"type": "string", "description": "标题/描述/完成标准关键词"},
                    "limit": {"type": "integer", "description": "最多返回条数，默认 20"},
                }
            ),
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_task",
            "description": "读取单个任务的完整信息：描述、完成标准、完成说明、关联需求与评论。",
            "parameters": _schema({"task_id": {"type": "integer"}}, ["task_id"]),
        },
    },
    {
        "type": "function",
        "function": {
            "name": "create_task",
            "description": "创建任务。project 必填；acceptance_criteria 是 AI 执行任务的关键依据，应尽量写清。",
            "parameters": _schema(
                {
                    "title": {"type": "string"},
                    "project": {"type": "string", "description": "所属项目：名称、标识或 ID（必填）"},
                    "requirement_id": {"type": "integer", "description": "关联需求 ID"},
                    "description": {"type": "string"},
                    "acceptance_criteria": {"type": "string", "description": "完成标准，每行一条"},
                    "priority": {"type": "string", "enum": PRIORITIES},
                    "status": {"type": "string", "enum": TASK_STATUSES},
                    "assignee": {"type": "string", "description": _ASSIGNEE_NOTE},
                    "estimate_hours": {"type": "number", "description": "预估工时（小时）"},
                    "due_date": {"type": "string", "description": _DATE_NOTE},
                    "tags": {"type": "array", "items": {"type": "string"}},
                },
                ["title", "project"],
            ),
        },
    },
    {
        "type": "function",
        "function": {
            "name": "update_task",
            "description": "更新任务的状态、负责人、优先级、工时、截止日期等。只需传要修改的字段。",
            "parameters": _schema(
                {
                    "task_id": {"type": "integer"},
                    "title": {"type": "string"},
                    "description": {"type": "string"},
                    "acceptance_criteria": {"type": "string"},
                    "status": {"type": "string", "enum": TASK_STATUSES},
                    "priority": {"type": "string", "enum": PRIORITIES},
                    "assignee": {"type": "string", "description": _ASSIGNEE_NOTE + "；传空字符串表示取消分配"},
                    "estimate_hours": {"type": "number"},
                    "consumed_hours": {"type": "number"},
                    "due_date": {"type": "string", "description": _DATE_NOTE},
                    "tags": {"type": "array", "items": {"type": "string"}},
                    "requirement_id": {"type": "integer", "description": "关联需求 ID；传 0 或 null 表示解除关联"},
                    "completion_note": {"type": "string", "description": "完成说明"},
                },
                ["task_id"],
            ),
        },
    },
    {
        "type": "function",
        "function": {
            "name": "claim_task",
            "description": "认领任务：把任务标记为进行中并设置负责人。不指定 assignee 时默认由 AI 助手认领，用于自动执行流程。",
            "parameters": _schema(
                {
                    "task_id": {"type": "integer"},
                    "assignee": {"type": "string", "description": "认领人，默认 AI 助手"},
                },
                ["task_id"],
            ),
        },
    },
    {
        "type": "function",
        "function": {
            "name": "complete_task",
            "description": "完成任务：Done 时写入完成说明、工时、评论与动态。summary 必须包含实际产出与验证方式，不能只写“已完成”。自动执行任务时按 认领 → complete_task 的顺序调用。",
            "parameters": _schema(
                {
                    "task_id": {"type": "integer"},
                    "summary": {"type": "string", "description": "完成说明：做了什么、产出/结果是什么、如何验证；可直接交付的内容（清单/用例/说明）也写在这里"},
                    "consumed_hours": {"type": "number", "description": "本次耗时（小时），可省略，省略时采用预估工时"},
                    "status": {"type": "string", "enum": ["done", "todo", "doing"], "description": "通常为 done；若任务受阻无法完成，传 doing 并说明阻塞原因"},
                },
                ["task_id", "summary"],
            ),
        },
    },
    {
        "type": "function",
        "function": {
            "name": "delete_task",
            "description": "删除任务。仅在用户明确要求时调用。调用后会进入人工审批，需用户在审批卡片中确认后才真正执行。",
            "parameters": _schema({"task_id": {"type": "integer"}}, ["task_id"]),
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_bugs",
            "description": "查询 BUG 列表，可按项目、状态、严重程度、负责人、关键词过滤。",
            "parameters": _schema(
                {
                    "project": {"type": "string", "description": "项目名称、标识或 ID"},
                    "status": {"type": "string", "enum": BUG_STATUSES},
                    "severity": {"type": "string", "enum": BUG_SEVERITIES},
                    "assignee": {"type": "string", "description": _ASSIGNEE_NOTE},
                    "keyword": {"type": "string"},
                    "limit": {"type": "integer", "description": "最多返回条数，默认 20"},
                }
            ),
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_bug",
            "description": "读取单个 BUG 的完整信息：复现步骤、环境、解决方案、评论。",
            "parameters": _schema({"bug_id": {"type": "integer"}}, ["bug_id"]),
        },
    },
    {
        "type": "function",
        "function": {
            "name": "create_bug",
            "description": "提交 BUG。project 必填；应尽量提供复现步骤与环境。",
            "parameters": _schema(
                {
                    "title": {"type": "string"},
                    "project": {"type": "string", "description": "所属项目：名称、标识或 ID（必填）"},
                    "description": {"type": "string"},
                    "steps": {"type": "string", "description": "复现步骤，按行编号"},
                    "environment": {"type": "string", "description": "环境 / 版本 / 设备"},
                    "severity": {"type": "string", "enum": BUG_SEVERITIES},
                    "priority": {"type": "string", "enum": PRIORITIES},
                    "assignee": {"type": "string", "description": _ASSIGNEE_NOTE},
                    "requirement_id": {"type": "integer", "description": "关联需求 ID"},
                },
                ["title", "project"],
            ),
        },
    },
    {
        "type": "function",
        "function": {
            "name": "update_bug",
            "description": "更新 BUG 的状态、严重程度、负责人、解决方案等。",
            "parameters": _schema(
                {
                    "bug_id": {"type": "integer"},
                    "title": {"type": "string"},
                    "description": {"type": "string"},
                    "steps": {"type": "string"},
                    "environment": {"type": "string"},
                    "severity": {"type": "string", "enum": BUG_SEVERITIES},
                    "priority": {"type": "string", "enum": PRIORITIES},
                    "status": {"type": "string", "enum": BUG_STATUSES},
                    "assignee": {"type": "string", "description": _ASSIGNEE_NOTE + "；传空字符串表示取消分配"},
                    "resolution": {"type": "string", "description": "解决方案 / 修复说明"},
                },
                ["bug_id"],
            ),
        },
    },
    {
        "type": "function",
        "function": {
            "name": "delete_bug",
            "description": "删除 BUG。仅在用户明确要求时调用。调用后会进入人工审批，需用户在审批卡片中确认后才真正执行。",
            "parameters": _schema({"bug_id": {"type": "integer"}}, ["bug_id"]),
        },
    },
    {
        "type": "function",
        "function": {
            "name": "add_comment",
            "description": "在项目、需求、任务或 BUG 下发表评论。",
            "parameters": _schema(
                {
                    "entity_type": {"type": "string", "enum": ["project", "requirement", "task", "bug"]},
                    "entity_id": {"type": "integer"},
                    "content": {"type": "string", "description": "评论内容"},
                },
                ["entity_type", "entity_id", "content"],
            ),
        },
    },
]

TOOL_MAP = {t["function"]["name"]: t["function"] for t in TOOLS}

TOOL_LABELS: dict[str, str] = {
    "get_overview": "读取工作概览",
    "list_members": "读取成员列表",
    "list_projects": "查询项目",
    "create_project": "创建项目",
    "update_project": "更新项目",
    "delete_project": "删除项目",
    "list_requirements": "查询需求",
    "get_requirement": "读取需求详情",
    "create_requirement": "创建需求",
    "update_requirement": "更新需求",
    "delete_requirement": "删除需求",
    "decompose_requirement": "拆解需求为任务",
    "list_tasks": "查询任务",
    "get_task": "读取任务详情",
    "create_task": "创建任务",
    "update_task": "更新任务",
    "claim_task": "认领任务",
    "complete_task": "完成任务",
    "delete_task": "删除任务",
    "list_bugs": "查询 BUG",
    "get_bug": "读取 BUG 详情",
    "create_bug": "提交 BUG",
    "update_bug": "更新 BUG",
    "delete_bug": "删除 BUG",
    "add_comment": "发表评论",
}


def tool_label(name: str) -> str:
    return TOOL_LABELS.get(name, name)
