# AI 工具审批与只读/事务安全层实现计划

## 1. 概述

为 AI 工具执行层补充两项安全机制：

1. **工具审批（Tool Approval）**：`delete_project`、`delete_requirement`、`delete_task`、`delete_bug` 四个删除工具，以及高影响批量工具 `decompose_requirement`，在执行前暂停并等待人工确认；前端在消息内渲染审批卡片，用户点击「确认执行 / 取消」后由后端执行或作废。**不新增数据库表**，待审批动作持久化在现有 `ai_sessions.context` JSON 中。
2. **只读守卫 + 可回滚事务**：AI 读工具在只读会话中执行（ORM 层拦截写入）；AI 写工具统一包在单工具事务中，异常或业务失败自动回滚，避免半成品写入。

## 2. 现状分析

- 所有 AI 写操作最终进入 [`ai_tools.py`](file:///d:/work/pms/backend/app/services/ai_tools.py) 的 `execute_tool`，直接调用 `ops.py` 中的业务函数并立即生效；没有审批、没有事务边界。
- `ops.py` 的每个写函数内部各自 `db.commit()`（19 处），导致外部无法用一个事务包住整个工具调用（`commit()` 会提前结束事务）。
- [`llm_agent.py`](file:///d:/work/pms/backend/app/services/llm_agent.py) 在流式循环中收到工具调用后直接 `execute_tool`，随后把结果作为 `tool` 消息继续请求模型；[`routers/ai.py`](file:///d:/work/pms/backend/app/routers/ai.py) 将 `tool_start / tool_result` 事件写入 `ai_messages.tool_trace` 并通过 SSE 推给前端。
- [`local_agent.py`](file:///d:/work/pms/backend/app/services/local_agent.py) 的拆解流程已有「预览草稿 → 用户回复生成任务」的人工确认；本地模式没有删除意图路由。
- 前端 [`AIPage.tsx`](file:///d:/work/pms/frontend/src/pages/AIPage.tsx) 按 `tool_trace.status`（`running / success / error`）渲染时间线；[`api.ts`](file:///d:/work/pms/frontend/src/lib/api.ts) 的 SSE 事件类型固定为 `session / delta / tool_start / tool_result / suggestions / error / done`。
- `ai_sessions.context` 是 JSON 列，当前用于本地向导状态；模型模式下 `routers/ai.py` 每次对话会整体清空 `session.context`。

## 3. 决策与假设（已与用户确认）

- **审批范围**：四个 `delete_*` + `decompose_requirement`；`create/update/claim/complete/add_comment` 直接执行。
- **事务隔离层级**：应用层守卫 + 单工具事务，不新增只读数据库账号/连接配置，SQLite 与 MySQL 零额外配置。
- **审批交互**：对话内审批卡片，点击「确认执行 / 取消」按钮触发接口；不新建审批表，不要求用户手动输入确认文本。
- **审批状态存储**：写入 `ai_sessions.context["pending_approvals"]`（JSON），键为随机 `approval_id`，值为 `{tool, args, preview, created_at}`，有效期 30 分钟；服务端持有真实参数，前端只回传 `approval_id + session_id`，防止篡改参数。
- **本地模式**：保留现有「预览 → 回复生成任务」确认流程，调用 `decompose_requirement` 时传 `approved=True`（视为已完成人工确认）；本地模式无删除路由，本次不新增删除意图。
- **单工具事务**：一次 `execute_tool` 调用为一个事务单元；失败（抛异常或返回 `ok=False`）整体回滚。`decompose_requirement` 内部单项失败用 SAVEPOINT 隔离，其余成功项仍提交。

## 4. 详细改动

### 4.1 新增 `backend/app/services/tx.py`

实现事务与只读守卫基础设施：

- `class ReadOnlyViolation(RuntimeError)`：只读会话中发生写操作时抛出。
- 注册 SQLAlchemy `Session` 类级事件监听 `before_flush`：当 `session.info.get("read_only")` 为真且 `session.new / session.dirty / session.deleted` 非空时抛出 `ReadOnlyViolation`。
- `@contextmanager read_only(db: Session)`：
  - 进入时设置 `db.info["read_only"] = True`；
  - `finally` 中重置该标记；正常退出时 `db.rollback()` 丢弃任何未提交状态（读操作不应产生写入），异常时也回滚后抛出。
- `@contextmanager transaction(db: Session)`：
  - 使用 `db.info["_tx_depth"]` 计数支持嵌套；最外层进入时设置 `db.info["defer_commit"] = True`；
  - 正常退出（最外层）执行 `db.commit()`；异常时执行 `db.rollback()` 并重新抛出；
  - `finally` 清理 `defer_commit` 与深度计数。
- `def commit(db: Session)`：若 `db.info.get("defer_commit")` 为真则 `db.flush()`，否则 `db.commit()`。

### 4.2 修改 `backend/app/services/ops.py`

- 引入 `from .tx import commit as _commit`，将 19 处写函数末尾的 `db.commit()` 替换为 `_commit(db)`（`create/update/delete_*`、`complete_task`、`claim_task`、`add_comment`、AI 设置/令牌相关写入等）。
- 不改变任何业务校验与返回值；事务外直接调用（REST 路由）行为完全不变（`defer_commit` 未设置时仍是 `commit`）。

### 4.3 修改 `backend/app/services/ai_tools.py`

- 定义工具策略集合：
  - `READ_TOOLS = {"get_overview", "list_members", "list_projects", "list_requirements", "get_requirement", "list_tasks", "get_task", "list_bugs", "get_bug"}`
  - `APPROVAL_REQUIRED_TOOLS = {"delete_project", "delete_requirement", "delete_task", "delete_bug", "decompose_requirement"}`
  - `def requires_approval(name: str) -> bool`
- 新增 `def describe_action(db: Session, name: str, args: dict) -> str`：生成人类可读的影响预览（审批卡片展示用）：
  - `delete_project`：解析项目后返回「将删除项目 PRJ-x「名称」，并级联删除其下 N 条需求、N 个任务、N 个 BUG，且不可恢复。」
  - `delete_requirement`：「将删除需求 REQ-x「标题」，N 个关联任务将保留但解除关联。」
  - `delete_task` / `delete_bug`：「将删除任务/ BUG TASK-x「标题」。」
  - `decompose_requirement`：「将为需求 REQ-x「标题」一次性创建 N 个任务：…（列出前 6 个标题）」。
  - 解析失败（如 ID 不存在）时回退为「将执行「工具中文名」，参数：{JSON 截断}」，不阻断审批卡片展示；真正执行时再返回可读错误。
- 重构 `execute_tool(db, name, args=None, *, approved: bool = False)`：
  - 保留原参数解析与各工具分支为内部 `_dispatch(db, name, args)`。
  - 若 `name not in TOOL_MAP` → 直接返回 `_err("未知工具：...")`。
  - 若 `name in APPROVAL_REQUIRED_TOOLS and not approved` → 返回
    `{"ok": False, "summary": f"「{tool_label(name)}」需要用户确认后才会执行", "error": "approval_required", "requires_approval": True, "link": None}`，不执行任何写入。
  - 读工具：在 `with read_only(db):` 中执行 `_dispatch`。
  - 写工具：在 `with transaction(db):` 中执行 `_dispatch`；若返回 `ok=False`，抛出内部哨兵异常 `_Rollback(result)` 使事务回滚，外层捕获后原样返回该结果；异常统一在 `transaction` 内回滚后转为 `_err(...)`（保留现有 `OpError` / 参数错误 / 兜底异常的中文提示）。
  - `decompose_requirement` 分支：每个任务创建包在 `with db.begin_nested():` 中，单项异常仅回滚该 SAVEPOINT 并记入 `errors`；原第 356 行 `db.commit()` 改为 `ops._commit(db)`（或调用 `tx.commit(db)`）。
- 更新工具描述文案：`delete_*` 与 `decompose_requirement` 的 `description` 补充「调用后会进入人工审批，用户确认后才真正执行」。
- `TOOL_LABELS` 不变。

### 4.4 新增 `backend/app/services/approvals.py`

无新表的待审批动作管理（基于 `AISession.context`）：

- 常量 `APPROVAL_TTL_SECONDS = 1800`、`CONTEXT_KEY = "pending_approvals"`。
- `def register_pending(db, session, tool, args, preview) -> str`：
  - 生成 `approval_id = "apr_" + secrets.token_urlsafe(12)`；
  - 清理已过期条目，写入 `session.context[CONTEXT_KEY][approval_id] = {"tool": tool, "args": args, "preview": preview, "created_at": utcnow().isoformat()}`；
  - 重新赋值 `session.context`（触发 JSON 变更检测）并 `db.commit()`；返回 `approval_id`。
- `def pop_pending(db, session, approval_id) -> dict | None`：取出并移除条目（过期视为无效并清理），重新赋值 context 并 `db.commit()`；不存在/过期返回 `None`。
- `def preserve_pending(context: dict | None) -> dict`：返回仅保留 `pending_approvals` 的新 dict，供切换模型模式/本地向导重置时使用。
- `def merge_flow_context(session, data: dict | None) -> None`：用 `data` 替换向导字段，同时保留 `pending_approvals`。
- `def find_trace_message(session, approval_id)`：在 `session.messages` 中查找 `tool_trace` 含该 `approval_id` 的 `AIMessage`。
- `def update_trace(db, session, approval_id, *, status, summary, link=None)`：复制并更新对应 trace 条目（`status / summary / link`），重新赋值 `message.tool_trace` 并 `db.commit()`；找不到消息时静默跳过（仅影响历史展示）。

### 4.5 修改 `backend/app/services/llm_agent.py`

- `run_llm_agent` 签名增加 `session: models.AISession | None = None` 参数。
- 在 `for i, c in enumerate(calls)` 循环中，参数解析成功后、`execute_tool` 之前判断：
  - 若 `requires_approval(name)`：
    - `preview = describe_action(db, name, args)`；
    - 若 `session is None`：`result = {"ok": False, "summary": "缺少会话上下文，无法发起人工审批", "link": None}`，走原 `tool_result` 流程；
    - 否则 `approval_id = approvals.register_pending(db, session, name, args, preview)`，产出 `tool_start` 事件后产出
      `{"event": "approval_required", "data": {"id": call_id, "approval_id": approval_id, "name": name, "label": label, "arguments": args, "preview": preview}}`；
    - 产出 `delta` 文本：`\n\n该操作需要你确认后才会执行：{preview}\n\n请在上方卡片中点击「确认执行」或「取消」。`，置 `emitted_text = True`；
    - 结束本轮：不执行工具、不追加 `tool` 消息、跳出 calls 循环并跳出 steps 循环（不继续请求模型）。
- 其余工具保持直接 `execute_tool(db, name, args)`（写工具自动进入单工具事务，读工具自动进入只读会话）。
- 系统提示词总原则第 5 条更新：删除、批量拆解等高风险工具会先暂停等待用户在审批卡片中确认；调用后不要声称已执行，应提示用户确认。

### 4.6 修改 `backend/app/services/local_agent.py`

- `_handle_await_decompose` 中 `execute_tool(db, "decompose_requirement", args, approved=True)`（用户已通过预览 + 回复「生成任务」完成确认）。
- 其他调用保持默认 `approved=False`（本地模式不调用删除工具）。
- 无其他逻辑改动。

### 4.7 修改 `backend/app/routers/ai.py`

- 模型模式切换清理上下文时，改为 `session.context = approvals.preserve_pending(session.context)`，保留尚未处理的审批。
- `_context` 事件处理：`approvals.merge_flow_context(current_session, data)` 后立即 `stream_db.commit()`，避免后续读工具的只读回滚丢失向导状态。
- `run_llm_agent` 调用增加 `current_session` 参数。
- `event_stream` 事件处理增加 `approval_required`：
  - 找到 `id` 对应的 trace（或新建），写入 `status="pending"`、`summary=preview`、`approval_id=approval_id`、`arguments`；保留到 `tool_trace` 并在 `done` 消息中持久化。
- 新增两个接口（均要求登录，校验会话归属当前用户）：
  - `POST /api/ai/approvals/{approval_id}/approve`，请求体 `ApprovalDecisionRequest(session_id: int)`：
    1. `session = _get_session(db, payload.session_id, ops.get_current_user(db).id)`；
    2. `pending = approvals.pop_pending(db, session, approval_id)`；为空返回 `OpError("审批不存在或已过期，请重新发起操作", 404)`；
    3. `result = execute_tool(db, pending["tool"], pending["args"], approved=True)`；
    4. `approvals.update_trace(db, session, approval_id, status="success" if result["ok"] else "error", summary=result.get("summary", ""), link=result.get("link"))`；
    5. 返回 `ApprovalResult(ok=bool(result["ok"]), status=..., summary=..., link=...)`。
  - `POST /api/ai/approvals/{approval_id}/reject`，请求体同上：
    1. 校验会话归属并 `pop_pending`（不存在/过期同样返回 404）；
    2. `approvals.update_trace(..., status="cancelled", summary="已取消，未执行任何操作")`；
    3. 返回 `ApprovalResult(ok=True, status="cancelled", summary="已取消，未执行任何操作")`。

### 4.8 修改 `backend/app/schemas.py`

- 新增 `ApprovalDecisionRequest(BaseModel)`：`session_id: int`。
- 新增 `ApprovalResult(BaseModel)`：`ok: bool`、`status: Literal["success", "error", "cancelled"]`、`summary: str = ""`、`link: str | None = None`。

### 4.9 修改前端

- [`frontend/src/lib/types.ts`](file:///d:/work/pms/frontend/src/lib/types.ts)：
  - `ToolTrace.status` 扩展为 `"running" | "success" | "error" | "pending" | "cancelled"`；
  - 增加可选字段 `approval_id?: string`。
- [`frontend/src/lib/api.ts`](file:///d:/work/pms/frontend/src/lib/api.ts)：
  - `StreamEventName` 增加 `"approval_required"`；
  - `api.ai` 增加 `approveApproval(sessionId: number, approvalId: string)` → `POST /api/ai/approvals/{id}/approve`、`rejectApproval(sessionId, approvalId)` → `POST .../reject`，返回 `{ok, status, summary, link}` 类型。
- [`frontend/src/pages/AIPage.tsx`](file:///d:/work/pms/frontend/src/pages/AIPage.tsx)：
  - `sendMessage` 的事件回调增加 `approval_required`：按 `data.id` 找到 trace（或追加），更新为 `status: "pending"`、`summary: preview`、`approval_id`、`arguments`；
  - `ToolTraceBlock` 增加 `onApproval(messageId, traceId, approvalId, decision)` 回调（由 `AIPage` 传入，`MessageItem` 透传）：调用 `api.ai.approveApproval/rejectApproval`（`sessionId` 取 `activeSessionRef.current`），成功后将对应 trace 更新为 `success / error / cancelled` 与返回的 `summary / link`，`toast` 提示并 `invalidate()` 刷新站点数据；失败时 `toast(errorMessage(err), "error")`；
  - 渲染：`status === "pending"` 的 trace 条目展示审批提示（`summary` 预览文本）与「确认执行」「取消」两个按钮，点击中禁用防重复；`cancelled` 展示为已取消（灰色/叉号）；头部统计文案与状态图标兼容新状态。
  - 底部提示文案更新为「删除与批量拆解等高风险操作会先弹出审批卡片，确认后才会执行」。
- [`frontend/src/styles/ai.css`](file:///d:/work/pms/frontend/src/styles/ai.css)：新增审批卡片按钮行样式（如 `.trace-approval`、`.trace-approval-btn`、`.trace-approval-btn.danger`、`pending` 状态色），沿用现有 CSS 变量与紧凑风格。

### 4.10 文档与元数据

- [`README.md`](file:///d:/work/pms/README.md)：
  - 「AI 助手设计」补充「工具审批与事务安全」：审批范围、审批卡片流程、只读守卫与单工具事务、失败回滚；
  - 「对话协议（SSE）」表格增加 `approval_required` 事件说明；
  - 「设计取舍与后续路线」更新原取舍描述，注明已补充审批与事务包装。
- [`backend/app/routers/agent.py`](file:///d:/work/pms/backend/app/routers/agent.py) 的 `manifest.agent_tools` 每项增加 `"requires_approval": requires_approval(name)`，便于外部 AI 感知审批工具。

### 4.11 测试

新增 `backend/tests/test_ai_safety.py`（使用现有 `client` fixture 与 `SessionLocal`）：

1. `test_tool_requires_approval_and_readonly_guard`：
   - 直接通过 `SessionLocal` 调用 `execute_tool(db, "delete_task", {...})` → `ok=False`、`requires_approval=True`，任务仍存在；传 `approved=True` 后删除成功。
   - `execute_tool(db, "decompose_requirement", {...})` 未审批时不创建任务并返回 `requires_approval`。
   - 在 `with read_only(db):` 中 `db.add(models.Project(...)); db.flush()` 抛出 `ReadOnlyViolation`。
2. `test_transaction_rolls_back_on_error`：
   - `with pytest.raises(RuntimeError): with transaction(db): db.add(models.Project(...)); db.flush(); raise RuntimeError()`；随后查询确认项目未入库。
3. `test_approval_approve_and_reject_endpoints`：
   - 创建任务与 AI 会话，通过 `approvals.register_pending` + 一条含 pending trace 的 `AIMessage` 模拟待审批状态；
   - `POST /api/ai/approvals/{id}/approve` 传 `{"session_id": sid}` → 200、`ok=True`、任务已删除、会话详情中该 trace 变为 `success`；
   - 对另一个项目创建 pending 审批后调用 `/reject` → 200、`status="cancelled"`、项目仍存在、trace 为 `cancelled`；
   - 重复审批同一 `approval_id` → 404（已消费）；不存在的 id → 404。

验证命令：

```bash
cd backend
python -m pytest -q

cd ../frontend
npx tsc --noEmit
npm run build
```

## 5. 验证步骤

1. 运行后端全量测试，确认原有 14 项与新增安全测试全部通过。
2. 前端类型检查与构建通过。
3. 手工/接口验证（本地模式与模型模式）：
   - 模型模式下让 AI 删除任务/项目：流式响应出现 `tool_start` + `approval_required`，数据库无变更；点击「确认执行」后任务/项目才被删除，trace 持久化为成功；点击「取消」则无变更并显示已取消。
   - 模型模式下拆解需求：先出现审批卡片，确认后才批量创建任务。
   - 本地模式「拆解需求 → 生成任务」原有流程保持可用。
   - 审批卡片刷新页面后仍可继续操作（pending 状态来自持久化 trace 与 `session.context`），30 分钟后操作返回「审批不存在或已过期」。
4. 确认只读工具不会产生写入，写工具在人为制造异常时数据完整回滚。

## 6. 风险与边界

- 审批状态存放在 `ai_sessions.context`，无新表、无需迁移；30 分钟 TTL 过期后自动失效。
- 应用层只读守卫依赖 ORM `before_flush`，当前项目无原生 SQL 写入，满足需求；如需更强隔离可后续扩展数据库只读账号（本次不引入）。
- 单工具事务不改变 REST 接口的直接调用语义；只有 AI 工具执行层使用延迟提交。
- 审批卡片依赖现有会话归属校验，前端只传 `approval_id` 与 `session_id`，参数由服务端保存，避免越权或篡改。
