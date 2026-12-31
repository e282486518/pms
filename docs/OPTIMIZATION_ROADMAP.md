# 飞舟 PMS 优化路线图（后续待办）

> 本文档记录全项目代码审查中发现、但本轮暂未处理的优化项，供后续按需排期修复。
> 已在本轮完成的项目见文末「本轮已完成」。

## 一、安全与稳定性（建议优先）

### 1. 密码明文存储 + 登录无限流
- **现状**：`users.password` 明文入库（`backend/app/models.py`、`backend/app/routers/auth.py`）；登录接口没有失败次数限制/验证码/延迟，暴力尝试无成本。
- **风险**：数据库泄露即明文密码泄露；对外暴露后可被暴力破解。
- **建议**：引入 bcrypt / argon2 哈希，登录时对旧明文做一次平滑迁移；按手机号 + IP 做滑动窗口限流，失败次数过多临时锁定；README 与前端提示同步调整。

### 2. 默认 CORS 为 `*`，登录 Token 存 localStorage
- **现状**：`backend/app/config.py` 默认 `CORS_ORIGINS=*`；`frontend/src/lib/store.tsx` 把 Token 存在 `localStorage`。
- **风险**：XSS 可直接读取 Token；跨域配置过宽。
- **建议**：生产默认收紧为实际域名；前端评估改用 HttpOnly Cookie + CSRF 防护，或至少补充 CSP 响应头。

### 3. async 路由内做同步阻塞操作
- **现状**：`backend/app/routers/uploads.py` 在 `async def` 中调用同步 `httpx.put`（`services/oss.py`）；SSE `/api/ai/chat` 在异步生成器里使用同步 SQLAlchemy 会话读写库、同步执行 AI 工具（`routers/ai.py`、`services/llm_agent.py`）。
- **风险**：并发上传或多人同时对话时阻塞事件循环，接口整体变慢。
- **建议**：OSS 改 `httpx.AsyncClient`；流式会话中的 DB/工具调用放到 `run_in_threadpool` 或独立线程 worker 执行。

## 二、性能与可扩展性

### 8. 关键词搜索全表 `LIKE '%kw%'`
- **现状**：`ops.search_all` 以及需求 / 任务 / BUG 列表的 `q` 筛选都对大文本列使用前后模糊匹配。
- **建议**：SQLite 启用 FTS5、MySQL 使用 FULLTEXT 或引入独立搜索；至少限制搜索列范围。

## 三、工程化与可维护性

### 12. 缺少版本化数据库迁移
- **现状**：`backend/app/database.py` 的 `init_db` 使用 `create_all` + 手写 `ALTER TABLE` 补列。
- **建议**：引入 Alembic，将现有逻辑收为基线迁移，后续新增字段统一走迁移脚本。

### 13. 超大模块、职责混杂
- **现状**：`services/local_agent.py`（约 1900 行）、`services/ops.py`（约 1500 行）、`services/ai_tools.py`（约 1050 行）；前端 `components/drawers.tsx`（约 900 行）、`pages/AIPage.tsx`、`pages/ProjectDetailPage.tsx`。
- **建议**：按领域/意图处理器拆分（`ops/` 分包、local_agent 按 clarify / decompose / auto 拆分、抽屉按实体拆分），配合公共组件收敛。

### 15. 测试与工具链薄弱
- **现状**：后端以端到端接口测试为主（5 个测试文件、24 项），`local_agent` 各意图分支与 `ai_tools` 边界缺少单元测试；前端零测试，无 ESLint / Prettier 配置，`package.json` 仅有 dev / build / preview。
- **建议**：前端引入 vitest + eslint + prettier，为关键 Hook / 表单补测试；后端补 local_agent / ai_tools 单测；接入 CI（pytest + tsc + build）。

### 16. 部署形态可继续完善（剩余：多进程与代理层增强）
- **现状**：已补充 `Dockerfile` / `.dockerignore` / `docker-compose.yml`、健康检查数据库探测、HTTPS / Nginx 反向代理与集中日志采集说明（见 `docs/DEPLOYMENT.md`）；但 uvicorn 仍为单进程，`start.sh` / `start.bat` 为单进程，尚未提供 gunicorn / 多 worker 启动示例与 Kubernetes 清单。
- **建议**：生产按并发规模使用多 worker 或 gunicorn + uvicorn worker；补充 K8s / 蓝绿发布示例；Nginx 侧按需增加主动健康检查与访问日志字段。

## 四、功能层可继续演进

- 任务拖拽变更状态无并发冲突保护（多人同时操作会静默覆盖），可加 `updated_at` 乐观锁。
- 站内通知与评论 @ 提及已支持；后续可扩展外部通知渠道（飞书 / 邮件 / Webhook）、通知偏好设置。
- 需求父子拆分、迭代与里程碑、工时报表。
- 长任务后台执行队列（当前单轮最多 50 步仍在单次后台任务内顺序执行，尚未支持多任务队列 / 持久化）；AI 运行事件缓冲在进程内存中，多 worker 或进程重启后无法回放未完成的运行。
- AI 操作日志可按会话或工具维度进一步筛选、导出。
- MCP Server 封装，复用现有工具定义让本地编程助手零配置接入。
- 基于 OpenUI Lang 的生成式报表 / 仪表盘。

## 本轮已完成（供对照）

| 编号 | 内容 | 主要改动 |
| --- | --- | --- |
| 4 | 认证中间件单次会话与用户复用、日志与异常记录 | `backend/app/auth.py`：令牌解析合并为单次联表查询；用户对象写入 `request.state` 供 `require_user` 复用；增加请求日志、异常堆栈、`X-Request-ID` 响应头；新增 `logging_setup.py` 与 `LOG_LEVEL` / `LOG_FILE` 配置 |
| 5 | Agent 令牌 `last_used_at` 写库节流 | `ops.verify_api_token` 仅在首次使用或距上次记录超过 5 分钟（`AGENT_TOKEN_TOUCH_INTERVAL_SECONDS = 300`，与登录会话 `last_seen_at` 窗口一致）时更新 `last_used_at` 并提交；窗口内请求只读不写，消除外部 Agent 高频轮询导致的写放大与锁竞争；新增节流行为测试 |
| 新增 | 管理员操作审计日志 | 新增 `audit_logs` 表与 `services/audit.py`；业务操作经 `ops.log_activity` 自动写入，登录 / 成员 / 模型设置 / 令牌 / 上传 / AI 会话显式写入，中间件对未覆盖的写请求兜底记录；新增管理员专属 `GET /api/audit-logs` 与前端「管理 → 操作日志」页面 `/audit-logs` |
| 6 | 项目 / 看板统计 SQL 聚合与项目分页 | `PROJECT_LOADS` 不再加载需求 / 任务 / BUG 子表；新增 `ops.project_stats_map`（SQL GROUP BY 批量统计）与 `ops.count_projects`；`GET /api/projects` 支持 `limit/offset`；新增轻量 `GET /api/projects/options`（仅 ID / 名称 / 标识 / 颜色 / 状态，不统计进度 / 工时），需求、任务、BUG 页面筛选与表单选择改用该接口；`get_dashboard` 改为数据库侧计数、排序与截断（仅取所需前几条），AI 工具与本地向导同步复用聚合结果 |
| 7 | AI 会话与消息按需加载 | 会话列表改为 SQL 聚合消息条数（不加载消息正文）；`_get_session` 默认不预加载消息，仅会话详情按需加载；对话上下文只查询最近 40 条消息；审批 `update_trace` 只查消息 ID + tool_trace 定位，不加载正文 / 思考内容；`AISession.messages` 增加 `passive_deletes=True` 由数据库级联删除 |
| 9 | 前端拆包与体积优化 | OpenUI 组件改为子路径按需导入（避免引入 920KB 聚合入口及其全量图标动态映射）；页面路由 `React.lazy` + Suspense 懒加载；详情抽屉 / 表单弹层在打开时才加载；Markdown 渲染拆为独立模块；`vite.config.ts` 增加 `manualChunks`（react / ui / markdown）；主入口 JS 从约 2.5MB 降至约 73KB，产物从 1599 个文件降至 25 个 |
| 10 | 项目详情页服务端分页 | 需求 / 任务 / BUG 标签页改用 `useServerPagedList` 按需分页加载，概览只拉前 6 条需求预览；分布与计数改由 `ProjectStats` 提供 |
| 11 | BUG 统计由后端聚合 | 新增 `BugStats` 与 `ops.bug_stats`，`GET /api/bugs` 随筛选条件返回 `stats`，前端指标卡不再基于当前页数据计算 |
| 16 | 部署增强（健康检查与文档） | `/api/health` 增加数据库 `SELECT 1` 探测（失败返回 503）；新增 `docs/DEPLOYMENT.md`（Nginx HTTPS 反向代理、SSE 配置、日志采集 / 集中日志示例）；`Dockerfile` 支持代理头解析真实客户端 IP；`docker-compose.yml` 增加日志卷与轮转 |
| 14 | 消除重复代码 | 后端抽取 `routers/common.py` 的 `register_comment_routes` 供四类资源复用；前端抽取 `useServerPagedList`、`useProjectOptions`、`useEnumOptions`、`useAssigneeOptions` 与 `NoAccessCard`，重构需求 / 任务 / BUG / 成员 / 项目详情页面 |
| 17 | 文档同步 | README 测试数量、模块结构、数据模型与 Docker 部署说明同步更新 |
| AI 容错 | SSE 断线重连与取消记录 | 对话生成改为后台任务 + 事件缓冲（`services/ai_runs.py`），SSE 事件带 `id` 序号与 `run_id`；新增运行状态 / 重连事件流 / 取消接口；`ai_messages.status` 支持 `cancelled` 并保留部分回复与工具轨迹；取消写入操作审计日志；前端断线自动续传、刷新后恢复进行中的回复、停止生成改为调用取消接口 |
| Docker | 容器化部署 | 新增多阶段 `Dockerfile`（Node 构建前端 + Python 运行后端）、`.dockerignore`、`docker-compose.yml` |
