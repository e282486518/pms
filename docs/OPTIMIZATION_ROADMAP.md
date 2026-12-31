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

### 5. `verify_api_token` 每次 Agent 请求都写库
- **现状**：`backend/app/services/ops.py` 中 `verify_api_token` 每次更新 `last_used_at` 并 commit。
- **风险**：高频 Agent 轮询造成写放大（SQLite 下尤为明显）。
- **建议**：按时间窗口节流（如距上次更新超过 5 分钟才写库），或异步批量更新。

## 二、性能与可扩展性

### 6. 项目 / 看板统计把全量子表加载进内存
- **现状**：`backend/app/services/ops.py` 的 `PROJECT_LOADS` 为每个项目加载全部 requirements / tasks / bugs，仅用于 `services/serializers.py` 的 `project_stats` 计数；`get_dashboard` 一次拉取 200 条任务 + 100 条需求 + 全部项目后在 Python 内过滤排序。
- **风险**：项目下拉框等任意调用 `GET /api/projects` 的页面都会付出全量加载成本。
- **建议**：用 SQL `GROUP BY` / 聚合子查询统计；`/api/projects` 增加分页；看板改为条件查询 + 数据库排序。

### 7. AI 会话列表全量加载消息只为统计条数
- **现状**：`backend/app/routers/ai.py` 的 `list_sessions` 用 `selectinload(AISession.messages)` 加载全部消息；`approvals.find_trace_message` 全量遍历消息。
- **建议**：用 `func.count` 聚合 `message_count`；`tool_trace` 独立查询或按会话过滤。

### 8. 关键词搜索全表 `LIKE '%kw%'`
- **现状**：`ops.search_all` 以及需求 / 任务 / BUG 列表的 `q` 筛选都对大文本列使用前后模糊匹配。
- **建议**：SQLite 启用 FTS5、MySQL 使用 FULLTEXT 或引入独立搜索；至少限制搜索列范围。

### 9. 前端单包体积偏大（约 2.5MB 主 JS + 大量图标碎 chunk）
- **现状**：`frontend/src/App.tsx` 全量同步导入所有页面，未使用 `React.lazy` / Suspense；`@openuidev/react-ui` 相关图标被拆成数百个小 chunk；`rehype-katex` 约 260KB；`vite.config.ts` 把 `chunkSizeWarningLimit` 调到 1600。
- **建议**：路由级懒加载 + `manualChunks` 分包；收敛图标 / 组件导入；评估 katex 是否必需。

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

### 16. 部署形态可继续完善
- **现状**：已补充 `Dockerfile` / `.dockerignore` / `docker-compose.yml`（单进程 uvicorn）；`start.sh` / `start.bat` 仍为单进程；`/api/health` 只返回 `{ok: true}` 不探活数据库；未配置反向代理 / HTTPS 示例。
- **建议**：生产使用多 worker 或 gunicorn + uvicorn worker；`/api/health` 增加数据库探测；补充 HTTPS / Nginx 反向代理说明与日志采集（如挂载 `LOG_FILE` 到集中日志）。

## 四、功能层可继续演进

- 任务拖拽变更状态无并发冲突保护（多人同时操作会静默覆盖），可加 `updated_at` 乐观锁。
- 通知能力（站内 / 飞书 / 邮件）、附件（当前仅图片 + OSS）、评论 @ 提及、需求父子拆分、迭代与里程碑、工时报表。
- SSE 对话断线重连 / 取消记录；长任务后台执行队列（当前单轮最多 50 步请求内同步跑完）。
- AI 操作日志可按会话或工具维度进一步筛选、导出。
- MCP Server 封装，复用现有工具定义让本地编程助手零配置接入。
- 基于 OpenUI Lang 的生成式报表 / 仪表盘。

## 本轮已完成（供对照）

| 编号 | 内容 | 主要改动 |
| --- | --- | --- |
| 4 | 认证中间件单次会话与用户复用、日志与异常记录 | `backend/app/auth.py`：令牌解析合并为单次联表查询；用户对象写入 `request.state` 供 `require_user` 复用；增加请求日志、异常堆栈、`X-Request-ID` 响应头；新增 `logging_setup.py` 与 `LOG_LEVEL` / `LOG_FILE` 配置 |
| 新增 | 管理员操作审计日志 | 新增 `audit_logs` 表与 `services/audit.py`；业务操作经 `ops.log_activity` 自动写入，登录 / 成员 / 模型设置 / 令牌 / 上传 / AI 会话显式写入，中间件对未覆盖的写请求兜底记录；新增管理员专属 `GET /api/audit-logs` 与前端「管理 → 操作日志」页面 `/audit-logs` |
| 10 | 项目详情页服务端分页 | 需求 / 任务 / BUG 标签页改用 `useServerPagedList` 按需分页加载，概览只拉前 6 条需求预览；分布与计数改由 `ProjectStats` 提供 |
| 11 | BUG 统计由后端聚合 | 新增 `BugStats` 与 `ops.bug_stats`，`GET /api/bugs` 随筛选条件返回 `stats`，前端指标卡不再基于当前页数据计算 |
| 14 | 消除重复代码 | 后端抽取 `routers/common.py` 的 `register_comment_routes` 供四类资源复用；前端抽取 `useServerPagedList`、`useProjectOptions`、`useEnumOptions`、`useAssigneeOptions` 与 `NoAccessCard`，重构需求 / 任务 / BUG / 成员 / 项目详情页面 |
| 17 | 文档同步 | README 测试数量、模块结构、数据模型与 Docker 部署说明同步更新 |
| Docker | 容器化部署 | 新增多阶段 `Dockerfile`（Node 构建前端 + Python 运行后端）、`.dockerignore`、`docker-compose.yml` |
