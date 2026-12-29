"""面向外部 AI / 自动化脚本的 Agent API（X-API-Key 鉴权）与接入指南。"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import PlainTextResponse
from fastapi.security import APIKeyHeader
from sqlalchemy.orm import Session

from .. import models, schemas
from ..constants import BUG_SEVERITIES, BUG_STATUSES, LABELS, PRIORITIES, PROJECT_STATUSES, REQUIREMENT_STATUSES, TASK_STATUSES
from ..database import get_db
from ..services import ops, serializers as ser
from ..services.ai_tools import TOOL_LABELS, TOOLS, requires_approval

router = APIRouter(prefix="/api/agent", tags=["Agent API（外部 AI 接入）"])

agent_api_key_scheme = APIKeyHeader(
    name="X-API-Key",
    auto_error=False,
    scheme_name="AgentApiKey",
    description="在站点「AI 助手 → API 接入」生成的 Agent 令牌（qzp_ 开头），只显示一次。",
)


def require_agent_token(
    request: Request,
    api_key: str | None = Depends(agent_api_key_scheme),
    db: Session = Depends(get_db),
) -> models.APIToken:
    raw = (api_key or request.headers.get("x-api-key") or "").strip()
    if not raw:
        authorization = request.headers.get("authorization") or ""
        if authorization.lower().startswith("bearer "):
            raw = authorization[7:].strip()
    token = ops.verify_api_token(db, raw)
    if token is None:
        raise HTTPException(
            status_code=401,
            detail="无效或已撤销的 API 令牌。请在请求头 X-API-Key 中提供有效令牌（在 AI 助手 → API 接入 创建）。",
            headers={"WWW-Authenticate": "ApiKey"},
        )
    return token


def _base_url(request: Request) -> str:
    return str(request.base_url).rstrip("/")


def _resolve_status_filter(status: str) -> tuple[str | None, list[str] | None]:
    cleaned = (status or "todo").strip().lower()
    if cleaned in {"todo", "doing", "done", "cancelled"}:
        return cleaned, None
    if cleaned == "active":
        return None, ["todo", "doing"]
    if cleaned in {"all", "*", "全部"}:
        return None, None
    raise ops.OpError("status 仅支持 todo / doing / done / active / all")


def _guide_text(base_url: str) -> str:
    return f"""# 飞舟 PMS · Agent 接入指南

让外部 AI（如 Claude Code、Cursor、自建 Agent）读取任务列表、认领任务、提交完成说明并推进状态。

- Base URL：`{base_url}`
- OpenAPI 文档：`{base_url}/docs` · `{base_url}/openapi.json`
- 机器可读清单：`{base_url}/api/agent/manifest`

## 1. 认证

先在站点「AI 助手 → API 接入」创建令牌（形如 `qzp_...`，只显示一次），随后在所有 Agent 请求中携带：

```
X-API-Key: <你的令牌>
```

也可以使用 `Authorization: Bearer <你的令牌>`。令牌被撤销后立即失效（返回 401）。

## 2. 推荐工作流

1. **读取待办**：`GET /api/agent/tasks?assignee=ai&status=todo`
2. **认领任务**：`POST /api/agent/tasks/{{id}}/claim` → 状态变为 `doing`，负责人更新为「AI 助手」
3. **真正完成任务**：阅读 `description`、`acceptance_criteria` 与 `requirement_description`
4. **提交结果**：`POST /api/agent/tasks/{{id}}/complete`，在 `summary` 中写清做了什么、产出是什么、如何验证
5. **遇到阻碍**：`POST /api/agent/tasks/{{id}}/complete` 传 `status: "doing"` 并说明阻塞，或先调用评论接口记录问题；不要把未完成的任务标记为完成

## 3. 接口说明

### GET /api/agent/tasks

查询参数：

| 参数 | 默认值 | 说明 |
| --- | --- | --- |
| assignee | `ai` | `ai`=AI 助手，`me`=令牌创建者，`any`=不限，也可传成员姓名、手机号或 ID |
| status | `todo` | `todo` / `doing` / `done` / `active`（待处理+进行中）/ `all` |
| project_id | 空 | 限定某个项目 |
| limit | 20 | 最多返回 50 条 |

返回的每个任务包含：`title`、`description`、`acceptance_criteria`（完成标准）、`requirement` 与 `requirement_description` / `requirement_acceptance_criteria`（需求背景）、`estimate_hours`、`due_date`、`tags`、`assignee`、`claim_url`、`complete_url`。

```bash
curl -s "{base_url}/api/agent/tasks?assignee=ai&status=todo" \\
  -H "X-API-Key: $PMS_TOKEN"
```

### GET /api/agent/tasks/{{task_id}}

读取单个任务的完整可执行信息（包含需求背景与完成标准）。

### POST /api/agent/tasks/{{task_id}}/claim

```bash
curl -s -X POST "{base_url}/api/agent/tasks/12/claim" \\
  -H "X-API-Key: $PMS_TOKEN" \\
  -H "Content-Type: application/json" \\
  -d '{{"agent_name": "Claude Code"}}'
```

请求体可省略；`agent_name` 仅用于说明。认领后任务状态变为 `doing`，负责人设为 AI 助手，并写入一条动态。

### POST /api/agent/tasks/{{task_id}}/complete

请求体：

```json
{{
  "summary": "做了什么 / 产出是什么 / 如何验证（必填，建议包含可直接交付的内容）",
  "consumed_hours": 1.5,
  "status": "done"
}}
```

- `status` 默认 `done`；若执行受阻，可传 `doing` 或 `todo`，任务不会被标记完成。
- 完成时会自动写入：`completion_note`、任务评论（完成说明）、已耗工时、完成时间与动态。
- `summary` 不能为空或敷衍；对需要内容产出的任务（文档、用例、发布说明、示例），请把交付内容直接写进 `summary`。

```bash
curl -s -X POST "{base_url}/api/agent/tasks/12/complete" \\
  -H "X-API-Key: $PMS_TOKEN" \\
  -H "Content-Type: application/json" \\
  -d '{{"summary": "已完成…\\n验证：…", "consumed_hours": 1.5}}'
```

### POST /api/agent/tasks/{{task_id}}/comment

```json
{{"content": "评论或阻塞说明"}}
```

## 4. 给 AI 编程助手的一段提示词

```
你正在连接飞舟 PMS 的任务 API。
Base URL: {base_url}
认证方式：请求头 X-API-Key: <在 API 接入页生成的令牌>
请按以下步骤工作：
1. GET /api/agent/tasks?assignee=ai&status=todo 读取待办任务；
2. 对每个任务先 POST /api/agent/tasks/{{id}}/claim 认领；
3. 阅读任务描述、acceptance_criteria 与需求背景，实际完成工作；
4. POST /api/agent/tasks/{{id}}/complete，summary 中写清产出内容与验证方式，consumed_hours 填实际耗时；
5. 若任务无法完成，用 status=doing 提交阻塞原因并 POST comment，不要谎报完成。
完成后输出任务编号、状态变化与产出摘要。
```

## 5. 站点 REST API

除 Agent API 外，站点还开放完整的 REST API（OpenAPI 可在 `/docs` 交互）。站点 REST API 需要成员登录：先调用 `POST /api/auth/login`（请求体 `{{"phone": "13800000001", "password": "..."}}`），再在请求头携带 `Authorization: Bearer <登录 token>`。Agent API（`/api/agent/*`）则使用上面的 `X-API-Key`，两者互不混用。管理员专属接口：`/api/users*` 与 `/api/ai/settings*`。

- 登录与账号：`POST /api/auth/login`、`POST /api/auth/logout`、`GET/PATCH /api/auth/me`
- 成员管理（仅管理员）：`GET/POST /api/users`、`PATCH/DELETE /api/users/{{id}}`（分页 `limit=20/50/100`、`offset`）
- 项目：`GET/POST /api/projects`，`GET/PATCH/DELETE /api/projects/{{id}}`
- 需求：`GET/POST /api/requirements`，`GET/PATCH/DELETE /api/requirements/{{id}}`
- 任务：`GET/POST /api/tasks`，`GET/PATCH/DELETE /api/tasks/{{id}}`
- BUG：`GET/POST /api/bugs`，`GET/PATCH/DELETE /api/bugs/{{id}}`
- 评论：`POST /api/{{entity}}/{{id}}/comments`
- 看板：`GET /api/dashboard` · 搜索：`GET /api/search?q=` · 元数据：`GET /api/meta`

状态取值：任务 `{"/".join(TASK_STATUSES)}`；需求 `{"/".join(REQUIREMENT_STATUSES)}`；BUG `{"/".join(BUG_STATUSES)}`；优先级 `{"/".join(PRIORITIES)}`；项目 `{"/".join(PROJECT_STATUSES)}`。

## 6. 状态中文对照

- 任务：{", ".join(f"{k}={v}" for k, v in LABELS["task_status"].items())}
- 需求：{", ".join(f"{k}={v}" for k, v in LABELS["requirement_status"].items())}
- BUG：{", ".join(f"{k}={v}" for k, v in LABELS["bug_status"].items())}
- 严重程度：{", ".join(f"{k}={v}" for k, v in LABELS["bug_severity"].items())}
- 优先级：{", ".join(f"{k}={v}" for k, v in LABELS["priority"].items())}
"""


@router.get("/guide", response_class=PlainTextResponse, summary="Agent 接入指南（Markdown）", description="公开可读，无需令牌。可直接交给外部 AI 编程助手作为接入说明。")
def agent_guide(request: Request):
    return PlainTextResponse(_guide_text(_base_url(request)), media_type="text/markdown; charset=utf-8")


@router.get("/manifest", summary="Agent 能力清单（JSON）", description="机器可读的接口、工具与枚举说明，便于外部 AI 发现可用能力。")
def agent_manifest(request: Request):
    base = _base_url(request)
    return {
        "name": "飞舟 PMS Agent API",
        "version": "1.0",
        "description": "读取任务、认领任务、提交完成说明与评论；与站点 REST API、AI 助手共用同一套业务操作。",
        "base_url": base,
        "auth": {"header": "X-API-Key", "alternative": "Authorization: Bearer <token>", "token_create": "POST /api/ai/tokens"},
        "guide_url": f"{base}/api/agent/guide",
        "openapi_url": f"{base}/openapi.json",
        "workflow": ["GET /api/agent/tasks?assignee=ai&status=todo", "GET /api/agent/tasks/{id}", "POST /api/agent/tasks/{id}/claim", "完成实际工作", "POST /api/agent/tasks/{id}/complete", "POST /api/agent/tasks/{id}/comment（可选）"],
        "endpoints": [
            {"method": "GET", "path": "/api/agent/tasks", "summary": "读取可执行任务（含需求背景、完成标准与操作链接）"},
            {"method": "GET", "path": "/api/agent/tasks/{task_id}", "summary": "读取单个任务"},
            {"method": "POST", "path": "/api/agent/tasks/{task_id}/claim", "summary": "认领任务：状态改为 doing，负责人设为 AI 助手"},
            {"method": "POST", "path": "/api/agent/tasks/{task_id}/complete", "summary": "提交完成说明；status=done 时标记完成并写入评论与动态"},
            {"method": "POST", "path": "/api/agent/tasks/{task_id}/comment", "summary": "追加评论或阻塞说明"},
        ],
        "agent_tools": [
            {
                "name": t["function"]["name"],
                "label": TOOL_LABELS.get(t["function"]["name"], t["function"]["name"]),
                "description": t["function"]["description"],
                "requires_approval": requires_approval(t["function"]["name"]),
            }
            for t in TOOLS
        ],
        "enums": {
            "task_status": TASK_STATUSES,
            "requirement_status": REQUIREMENT_STATUSES,
            "bug_status": BUG_STATUSES,
            "bug_severity": BUG_SEVERITIES,
            "priority": PRIORITIES,
            "project_status": PROJECT_STATUSES,
        },
        "labels": LABELS,
    }


@router.get("/tasks", response_model=schemas.AgentTaskList, summary="读取可执行任务", description="默认返回指派给 AI 助手的 todo 任务，包含任务描述、完成标准、需求背景与 claim/complete 链接。")
def agent_tasks(
    request: Request,
    assignee: str = Query("ai", description="ai / me / any / 成员姓名或 ID"),
    status: str = Query("todo", description="todo / doing / done / active / all"),
    project_id: int | None = Query(None, description="限定项目 ID"),
    limit: int = Query(20, ge=1, le=50),
    _token=Depends(require_agent_token),
    db: Session = Depends(get_db),
):
    assignee_cleaned = (assignee or "ai").strip().lower()
    assignee_id: int | None
    if assignee_cleaned in {"any", "all", "全部", "*", ""}:
        assignee_id = None
    elif assignee_cleaned in {"me", "我", "current"}:
        # 对 Agent 令牌而言，me 指令牌的创建者（若创建者已被删除则回退到首位管理员）
        creator = db.get(models.User, _token.created_by_id) if getattr(_token, "created_by_id", None) else None
        assignee_id = creator.id if creator is not None and not creator.is_ai else ops.get_current_user(db).id
    else:
        user = ops.resolve_user(db, assignee)
        assignee_id = user.id if user else None
    db_status, status_in = _resolve_status_filter(status)
    items, total = ops.list_tasks(db, project_id=project_id, assignee_id=assignee_id, status=db_status, limit=200, order_by="due")
    if status_in is not None:
        items = [t for t in items if t.status in status_in]
    total = len(items)
    items = items[:limit]
    base = _base_url(request)
    return schemas.AgentTaskList(items=[ops.agent_task_out(t, base) for t in items], total=total)


@router.get("/tasks/{task_id}", response_model=schemas.AgentTaskOut, summary="读取单个任务的可执行信息")
def agent_task(task_id: int, request: Request, _token=Depends(require_agent_token), db: Session = Depends(get_db)):
    task = ops.get_task(db, task_id)
    return ops.agent_task_out(task, _base_url(request))


@router.post("/tasks/{task_id}/claim", response_model=schemas.AgentActionResult, summary="认领任务")
def agent_claim(
    task_id: int,
    request: Request,
    payload: schemas.AgentClaimRequest | None = None,
    _token=Depends(require_agent_token),
    db: Session = Depends(get_db),
):
    task = ops.get_task(db, task_id)
    if task.status == "done":
        raise ops.OpError("任务已完成，无需认领")
    if task.status == "cancelled":
        raise ops.OpError("任务已取消，无法认领")
    ai_user = ops.get_ai_user(db)
    task = ops.claim_task(db, task_id, actor_id=ai_user.id, assignee_id=ai_user.id)
    agent_name = (payload.agent_name if payload else "") or "外部 Agent"
    message = f"已认领任务 TASK-{task.id}「{task.title}」；执行方：{agent_name}（负责人：{ai_user.name}），状态：进行中。"
    return schemas.AgentActionResult(ok=True, message=message, task=ser.task_out(task))


@router.post("/tasks/{task_id}/complete", response_model=schemas.AgentActionResult, summary="提交完成说明", description="写入完成说明、评论、工时与动态；status=done（默认）时任务完成，若受阻可传 doing/todo。")
def agent_complete(
    task_id: int,
    payload: schemas.AgentCompleteRequest,
    _token=Depends(require_agent_token),
    db: Session = Depends(get_db),
):
    task = ops.get_task(db, task_id)
    if task.status == "cancelled":
        raise ops.OpError("任务已取消，无法提交完成说明")
    if not payload.summary.strip():
        raise ops.OpError("summary 不能为空，请写清做了什么、产出与验证方式")
    ai_user = ops.get_ai_user(db)
    task = ops.complete_task(
        db,
        task_id,
        summary=payload.summary.strip(),
        consumed_hours=payload.consumed_hours,
        status=payload.status,
        actor_id=ai_user.id,
    )
    if payload.status == "done":
        message = f"任务 TASK-{task.id}「{task.title}」已完成，完成说明、评论与工时（{task.consumed_hours}h）已写入。"
    else:
        message = f"任务 TASK-{task.id}「{task.title}」已记录执行说明，状态保持为「{LABELS['task_status'].get(task.status, task.status)}」。"
    return schemas.AgentActionResult(ok=True, message=message, task=ser.task_out(task))


@router.post("/tasks/{task_id}/comment", response_model=schemas.CommentOut, status_code=201, summary="追加任务评论")
def agent_comment(
    task_id: int,
    payload: schemas.AgentCommentRequest,
    _token=Depends(require_agent_token),
    db: Session = Depends(get_db),
):
    ops.get_task(db, task_id)
    ai_user = ops.get_ai_user(db)
    comment = ops.add_comment(db, "task", task_id, payload.content, user_id=ai_user.id)
    return ser.comment_out(comment)
