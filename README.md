# 飞舟 PMS

> 参考禅道、为小团队做减法的项目管理系统：只保留 **个人看板 · 项目 · 需求 · 任务 · BUG · AI** 六个模块，并把「AI 能直接读写数据、自动完成任务」作为一等公民。

前后端分离但单进程交付：后端 **FastAPI + SQLAlchemy 2 + SQLite（可切换 MySQL）**，前端 **React 19 + TypeScript + Vite + OpenUI**。支持 **多成员手机号 + 密码登录**、管理员 / 普通成员两级权限、列表分页（默认每页 20 条，可选 20/50/100）、需求 / 任务 / BUG 默认只看当前登录负责人；模型配置由管理员统一维护，保存后所有成员共用同一个模型。AI 助手既支持 DeepSeek / OpenAI 兼容模型，也内置了**无需 API Key 即可完整演示的本地模式**。

![个人看板](docs/screenshots/dashboard.png)

## 目录

- [功能一览](#功能一览)
- [界面预览](#界面预览)
- [快速开始](#快速开始)
- [5 分钟体验路径](#5-分钟体验路径)
- [AI 助手设计](#ai-助手设计)
- [对 AI 友好：Agent 接入](#对-ai-友好agent-接入)
- [架构与代码结构](#架构与代码结构)
- [数据模型](#数据模型)
- [数据库与 MySQL 升级](#数据库与-mysql-升级)
- [开发与测试](#开发与测试)
- [设计取舍与后续路线](#设计取舍与后续路线)

## 功能一览

| 模块 | 能力 |
| --- | --- |
| **登录与账号** | 手机号 + 密码登录、退出登录、修改个人资料（姓名 / 手机号 / 密码）；**不开放自助注册**；登录态使用随机 Bearer Token（服务端保存哈希，30 天有效），多成员可同时登录 |
| **成员与权限** | 管理员在「成员管理」中维护账号：添加成员、编辑资料、设置管理员 / 普通成员、重置密码、删除成员；两级权限——管理员可使用全部操作，普通成员看不到成员管理、操作日志与模型配置；界面入口与后端接口双重校验 |
| **个人看板** | 今日问候与工作摘要、四个核心指标（待处理 / 进行中 / 今日到期 / 相关未关闭 BUG）、我的任务三列看板（支持拖拽改状态）、每日简报、我的 BUG、最近动态、项目进展（全部按当前登录成员计算） |
| **项目** | 项目卡片与状态筛选、搜索、进度与「需求 / 任务 / BUG」统计；项目详情含概览 / 需求 / 任务 / BUG / 动态五个标签页、状态分布图、编辑与删除 |
| **需求** | 默认只看**当前登录成员负责**的需求（可切换负责人查看全部）、列表分页（20 / 50 / 100）；项目 / 状态 / 优先级 / 负责人筛选 + 搜索、新建 / 编辑 / 删除、Markdown 描述、验收标准清单、关联任务进度、评论；一键触发 **AI 澄清** 与 **拆解为任务** |
| **任务** | 默认只看当前登录成员负责的任务；看板（拖拽改状态）与列表双视图、每页 20 条分页（20 / 50 / 100）、多条件筛选、任务详情抽屉（描述、完成标准、完成说明、工时、标签、评论）、快捷状态流转、**让 AI 完成** |
| **BUG** | 默认只看当前登录成员负责的 BUG；严重程度 / 状态 / 优先级 / 负责人筛选与搜索、每页 20 条分页、提交与编辑、复现步骤、环境、解决方案、评论、确认 → 解决 → 关闭 → 重新激活 |
| **AI 助手** | 一个对话框完成全部站点操作：需求挖掘澄清（5 问向导）、任务分解、读取任务并自动完成、查询 / 新建 / 更新项目、需求、任务、BUG；支持模型模式与本地模式；**会话按成员隔离**；工具调用时间线可视化；支持停止生成（保留已生成内容并标记「已取消」）、SSE 断线自动重连与刷新后恢复进行中的回复 |
| **模型配置（仅管理员）** | 管理员在「AI 助手 → 模型设置」配置 DeepSeek / OpenAI / 通义千问 / 自定义 OpenAI 兼容服务，测试连接、清除 Key；**全局生效，所有成员默认共用该模型**；Key 仅保存在服务端且永不回显明文；普通成员只看到当前模型名称 |
| **API 接入** | 为外部 AI 编程助手生成 API 令牌，提供「读取任务 → 认领 → 提交完成说明」的 Agent API、接入指南、能力清单与可复制的提示词 / curl 示例 |
| **操作日志（仅管理员）** | 登录、项目 / 需求 / 任务 / BUG / 评论变更、成员管理、模型设置、API 令牌、上传、附件与外部 Agent 操作全部写入审计日志；支持分类筛选、关键词搜索与分页，仅管理员可见（侧栏「管理 → 操作日志」） |
| **附件** | 项目 / 需求 / 任务 / BUG 支持上传多个附件（阿里云 OSS，单文件最大 50MB，白名单校验）；详情页 / 项目概览可查看、下载（后端代理并强制 `Content-Disposition: attachment`，保留原始文件名）与删除；附件操作写入协作动态与操作日志，删除实体时级联清理附件记录 |
| **站内通知与 @ 提及** | 评论支持 `@姓名` 提及成员（评论输入区提供成员选择）；被提及成员与实体负责人会收到站内通知（去重、不通知自己与内置 AI）；顶栏铃铛显示未读角标并每 30 秒轮询，面板支持点击跳转并标记已读、全部已读；标记已读不计入操作审计 |
| **全局体验** | `Ctrl/⌘ + K` 全局搜索与「问小舟」、顶栏快速新建、Toast 提示、确认弹窗、响应式布局（1180px 以下侧栏收起为图标栏） |

## 界面预览

| 登录（手机号 + 密码，不开放注册） | 成员管理（仅管理员） |
| --- | --- |
| ![登录](docs/screenshots/login.png) | ![成员管理](docs/screenshots/users.png) |

| 任务看板（默认只看我负责的，分页 20/50/100） | AI 工具调用时间线 |
| --- | --- |
| ![任务看板](docs/screenshots/tasks.png) | ![AI 工具调用](docs/screenshots/ai-auto.png) |

> 截图使用项目内置演示数据（4 位可登录成员 + 1 位 AI 执行成员；5 个项目、14 条需求、37 个任务、10 个 BUG）。

### 演示账号

| 角色 | 姓名 | 手机号 | 密码 | 说明 |
| --- | --- | --- | --- | --- |
| **管理员** | 林墨 | `13800000001` | `123456` | 全部功能 + 成员管理 + 模型配置 |
| 普通成员 | 苏辰 | `13800000002` | `123456` | 除成员管理与模型配置外的全部功能 |
| 普通成员 | 陈屿 | `13800000003` | `123456` | 后端工程师 |
| 普通成员 | 唐可 | `13800000004` | `123456` | 测试与体验 |

> 密码按需求约定以明文保存在内部数据库（`users.password`），小团队不做加密；接口响应永不返回密码字段。登录页提供演示账号一键填入，管理员登录后可在「成员管理」中修改资料、密码与权限。

## 快速开始

### 环境要求

- Python 3.11+（推荐 3.12）
- Node.js 20+（仅重新构建前端时需要；仓库已包含构建好的 `frontend/dist`）

### 启动（SQLite，零配置）

```bash
# 1. 后端依赖
python -m venv .venv
# Windows: .venv\Scripts\activate     macOS/Linux: source .venv/bin/activate
pip install -r backend/requirements.txt

# 2. 启动（首次启动会自动建表并写入演示数据）
cd backend
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

打开 <http://127.0.0.1:8000> 会进入登录页：使用管理员 `13800000001 / 123456`（林墨）或普通成员 `13800000002 / 123456`（苏辰）登录。FastAPI 文档在 <http://127.0.0.1:8000/docs>（右上角 Authorize 可填入登录返回的 Token 直接调试）。

也可以直接使用启动脚本：

```bash
# Windows
start.bat
# macOS / Linux
./start.sh
```

> 启动脚本会优先使用 `.venv` 或 `backend/.venv` 中的 Python；若缺少依赖会给出安装提示；若 `frontend/dist` 不存在会自动安装并构建前端。

### Docker 部署

仓库提供多阶段 `Dockerfile`（Node 阶段构建前端，Python 阶段运行后端）、`.dockerignore` 与 `docker-compose.yml`：

```bash
# 可选：先准备配置文件（不配置也能以 SQLite + 本地 AI 模式运行）
cp backend/.env.example backend/.env

# 方式一：docker compose（推荐）
docker compose up -d --build

# 方式二：直接构建与运行
docker build -t feizhou-pms .
docker run -d --name feizhou-pms -p 8000:8000 \
  -v pms-data:/app/backend/data \
  -e APP_TZ=Asia/Shanghai \
  feizhou-pms
```

启动后访问 <http://127.0.0.1:8000>。说明：

- 默认使用容器内 SQLite（数据卷 `pms-data` 挂载到 `/app/backend/data` 持久化）；生产建议通过 `DATABASE_URL` 指向 MySQL。
- 通过 `-e` 或 `docker-compose.yml` 注入 `LLM_API_KEY`、`OSS_*`、`LOG_LEVEL`、`LOG_FILE` 等环境变量；`backend/.env` 不会被烘焙进镜像。
- 镜像内置 `HEALTHCHECK`（探测 `/api/health`，该接口会执行数据库 `SELECT 1` 探测，异常返回 503）。
- `docker-compose.yml` 默认把日志写入命名卷 `pms-logs`（`/app/backend/logs/pms.log`）并限制容器日志轮转；生产 HTTPS / Nginx 反向代理与集中日志采集（Promtail / Fluent Bit / Filebeat）示例见 [`docs/DEPLOYMENT.md`](docs/DEPLOYMENT.md)。

### 可选：前端开发模式

后端运行在 `8000` 端口时：

```bash
cd frontend
npm install
npm run dev        # http://127.0.0.1:5173 ，自动代理 /api 到 8000
npm run build      # 产物输出到 frontend/dist，由后端直接托管
```

### 重置演示数据

```bash
cd backend
python -m app.seed --reset
```

> **从旧版升级**：本次用户系统升级把 `users` 表从 `email / is_current` 改为 `phone / password / is_admin`，并新增 `user_sessions` 表与 `ai_sessions.user_id`。旧版 `backend/data/pms.db` 不能直接复用，启动时会给出明确提示；执行上面的 `--reset` 重建演示库即可（会清空旧数据）。`migrate_to_mysql.py` 已同步支持新表结构。

### 环境变量

复制 `backend/.env.example` 为 `backend/.env` 按需修改；不配置也能直接运行。

| 变量 | 默认值 | 说明 |
| --- | --- | --- |
| `DATABASE_URL` | `sqlite:///backend/data/pms.db` | 数据库连接；MySQL 示例见下文 |
| `LLM_API_KEY` | 空 | 模型 Key（全局生效）；留空则使用本地模式（也可由管理员在页面「模型设置」中保存） |
| `LLM_BASE_URL` | `https://api.deepseek.com` | OpenAI 兼容接口地址 |
| `LLM_MODEL` | `deepseek-chat` | 模型名称 |
| `APP_TZ` | `Asia/Shanghai` | 业务时区，用于「今天 / 逾期」等日期计算 |
| `CORS_ORIGINS` | `*` | 允许的跨域来源，逗号分隔 |
| `LOG_LEVEL` | `INFO` | 运行日志级别（控制台始终输出） |
| `LOG_FILE` | 空 | 设置后同时写入日志文件（相对路径基于 `backend/`） |

## 5 分钟体验路径

1. **登录与个人看板**：用管理员 `13800000001 / 123456` 登录成功后进入个人看板（可按演示账号一键填入）。查看今日简报与四个指标；把「待处理」里的任务拖到「进行中」，列计数、指标与动态同步更新。
2. **默认负责人 + 分页**：打开「需求 / 任务 / BUG」页面，负责人筛选默认就是当前登录成员（林墨）；切换为「全部负责人」可查看全部。任务页底部（看板与列表视图一致）默认每页 20 条，可切换 20 / 50 / 100，并可用页码或上一页 / 下一页翻页；切回「林墨」后任务为 13 条、每页 20 条时显示第 1 / 1 页。
3. **管理员成员管理**：侧栏「管理 → 成员管理」→「添加成员」，创建新成员（普通成员或管理员）；编辑成员可修改资料、权限或重置密码。成员管理仅管理员可见，普通成员直接访问 `/users` 会看到「仅管理员可访问」。
4. **普通成员视角**：退出登录后使用新成员或苏辰（`13800000002 / 123456`）登录：侧栏看不到「成员管理」，AI 助手中看不到「模型设置」，模型状态只显示当前全局模型且不可修改；需求 / 任务 / BUG 默认只展示自己负责的条目。
5. **个人资料与退出**：点击侧栏底部自己的头像，打开「个人资料」可修改姓名、手机号、密码；「退出登录」会立即使当前 Token 失效。
6. **AI 需求澄清**：进入「AI 助手」，点击「澄清一个需求」，连续回答 5 个问题，得到结构化需求与验收标准；回复「生成任务」一次性生成并关联任务。会话历史按成员隔离，其他成员（包括管理员）看不到你的会话。
7. **AI 自动完成任务**：新开对话，点击「读取并自动完成任务」。小舟以当前登录成员身份读取 AI 助手的待办任务、逐条认领、按完成标准产出内容，并把完成说明、工时、评论与动态写入任务。
8. **模型统一配置**：管理员进入「AI 助手 → 模型设置」保存 DeepSeek / OpenAI 兼容 Key 后，所有成员立即共用该模型（普通成员只能看到模型名，不能读取或修改配置）；清除 Key 后全体回退本地模式。
9. **API 接入**：进入「AI 助手 → API 接入」，生成令牌，复制提示词给外部 AI 编程助手（或使用页面里的 curl 示例），在终端里完成「读取 → 认领 → 完成」。

> 演示数据中的 3 个 AI 助手待办任务（发布说明、验收用例清单、Agent API 调用示例）专门为「读取并自动完成」准备，本地模式即可产出完整交付内容。

## AI 助手设计

### 两种模式

| 模式 | 触发条件 | 能力 |
| --- | --- | --- |
| **模型模式** | 配置了 API Key（页面设置或 `LLM_API_KEY` 环境变量） | OpenAI 兼容模型的流式工具调用：开放式对话、按上下文追问澄清、按需求内容智能拆解任务、生成更丰富的交付说明。默认提供 DeepSeek / OpenAI / 通义千问预设，可填任意兼容地址（Kimi、本地 vLLM / Ollama 等） |
| **本地模式** | 未配置 Key（默认） | 确定性的意图路由 + 多轮向导：查询与工作简报、新建 / 更新项目 / 需求 / 任务 / BUG、5 问需求澄清（新建与已有需求）、任务拆解、读取 AI 任务并自动完成。无需任何外部服务即可完整演示 |

- **模型配置为全局设置**：只有管理员能看到并操作「AI 助手 → 模型设置」（后端 `GET/PUT /api/ai/settings`、`POST /api/ai/settings/test` 同样仅管理员可用，普通成员访问返回 403）。管理员保存 Key 与模型后，**所有成员默认共用这个模型**：普通成员在 AI 页面只看到当前模型名与「由管理员统一配置」提示，调用时直接走同一份 `ai_settings` / 环境变量配置。
- 切到模型模式不会改动站点数据。模型请求失败时，消息区会显示可读错误（鉴权、网络、超时、模型 404 等），不会静默失败。
- API Key 只保存在服务端 `ai_settings` 表（或环境变量），任何接口都只返回掩码；前端不接触明文 Key。
- **会话按成员隔离**：`ai_sessions.user_id` 记录归属，每个成员只看到自己的会话与消息，管理员也不能读取其他成员的会话（返回 404）。
- **以当前登录成员身份执行**：AI 助手读取「我的任务 / 我的看板」，新建项目 / 任务时的默认负责人、创建人、提交人都是当前登录成员；`assignee=me` 在工具与本地向导里解析为当前登录成员。模型调用与本地模式最终都落到同一套工具执行器 `backend/app/services/ai_tools.py`。

### 工具清单

| 分组 | 工具 |
| --- | --- |
| 概览与成员 | `get_overview`、`list_members` |
| 项目 | `list_projects`、`create_project`、`update_project`、`delete_project` |
| 需求 | `list_requirements`、`get_requirement`、`create_requirement`、`update_requirement`、`delete_requirement`、`decompose_requirement` |
| 任务 | `list_tasks`、`get_task`、`create_task`、`update_task`、`claim_task`、`complete_task`、`delete_task` |
| BUG | `list_bugs`、`get_bug`、`create_bug`、`update_bug`、`delete_bug` |
| 评论 | `add_comment` |

工具执行器会解析项目名 / 标识 / ID、负责人姓名 / `me` / `ai`、中文日期等自然引用，并在参数不合法时返回可读错误。`complete_task` 与 `decompose_requirement` 等关键工具会一次写入完成说明、工时、评论与动态。

### 工具审批与事务安全

- **人工审批**：`delete_project`、`delete_requirement`、`delete_task`、`delete_bug` 与 `decompose_requirement` 属于高风险操作。模型模式调用时不会立即执行，而是发出 `approval_required` SSE 事件并在消息内渲染审批卡片；用户点击「确认执行」后由 `POST /api/ai/approvals/{approval_id}/approve` 执行，点击「取消」则调用 `.../reject` 作废。待审批动作（含服务端保存的真实参数，30 分钟过期）存放在 `ai_sessions.context.pending_approvals`，不新增数据表；前端只回传 `approval_id` 与 `session_id`。本地模式保留「预览草稿 → 回复生成任务」的确认流程。
- **只读守卫**：AI 读工具（`get_overview`、`list_*`、`get_*`）在只读会话中执行，SQLAlchemy `before_flush` 会拦截任何写入并抛出 `ReadOnlyViolation`。
- **单工具事务**：AI 写工具通过 `defer_commit` 把 `ops` 层的多次提交合并为一次事务，工具异常或返回 `ok=false` 时整体回滚；`decompose_requirement` 的单项失败用 SAVEPOINT 隔离，其余成功项仍提交。

### 典型对话（本地模式同样可用）

```text
你：我想做一个团队知识库，支持文档沉淀和 AI 问答
小舟：1/5 · 目标：这个需求最想解决什么问题、达成什么目标？
...（回答 5 个问题，或随时说「跳过」）
小舟：已经把想法整理成需求 REQ-15「团队知识库」…建议拆解为 6 个任务…回复「生成任务」…
你：生成任务
小舟：已为需求 REQ-15 创建 6 个任务，并全部关联到该需求…

你：读取分配给 AI 的任务并自动完成
小舟：开始处理 3 个 AI 助手的待办任务…
      [工具时间线：查询任务 → 认领任务 → 完成任务 × 3]
      执行结果表格 + 提示在任务页查看完成说明
```

其他可直接使用的指令：

- 查询：「今天做什么」「查看我的任务」「列出进行中的需求」「查看未关闭 BUG」「查看逾期任务」
- 新建：「新建任务：整理项目周报，项目：飞舟 PMS，负责人：AI 助手，优先级：高，截止：2026-12-31」「提交 BUG：…」「新建项目：团队知识库，简介：…」
- 拆解与澄清：「把需求 #3 拆解为任务」「帮我澄清需求 #3」；在需求详情抽屉点击「AI 澄清」「拆解为任务」会自动带入需求编号
- 更新：「把 TASK-12 标记为已完成」「把 BUG-5 标记为已解决，修复说明：…」「把需求 #3 状态改为已确认」
- 自动执行：在任务详情抽屉点击「让 AI 完成」，或直接说「读取任务 TASK-8 并自动完成」

### 对话协议（SSE）

`POST /api/ai/chat` 请求体：`{ "session_id": 1, "message": "…", "context": { "entity_type": "requirement", "entity_id": 3 } }`，以 Server-Sent Events 返回：

| 事件 | 说明 |
| --- | --- |
| `session` | 会话 ID、标题与当前模式 |
| `delta` | 助手文本增量（Markdown） |
| `tool_start` / `tool_result` | 工具调用开始与结束（名称、中文标签、参数、是否成功、摘要、跳转链接） |
| `approval_required` | 高风险工具需要人工确认（`approval_id`、工具名、参数与影响预览），前端渲染「确认执行 / 取消」审批卡片 |
| `suggestions` | 快捷回复建议（如「生成任务」「开始执行」） |
| `error` | 可读错误信息（鉴权 / 连接 / 超时 / 模型返回错误等） |
| `cancelled` | 用户停止生成：已持久化的部分回复（`status=cancelled`，工具轨迹中运行中的步骤标记为 cancelled）与会话信息 |
| `done` | 已持久化的最终消息（含工具时间线）与会话信息 |

**断线重连与取消记录：**

- 每条 SSE 事件都带 `id: <序号>`；`session` 事件额外返回 `run_id`。生成在服务端后台任务中执行，客户端断开不会中止生成，完成后仍会持久化消息。
- `GET /api/ai/runs/{run_id}` 查询运行状态（`running / done / cancelled / error`）与最大序号；`GET /api/ai/runs/{run_id}/stream?after=<序号>`（或 `Last-Event-ID` 请求头）从断点回放 / 续订事件流。
- 前端在连接异常中断时自动用 `run_id + lastSeq` 重连续传（最多 3 次）；页面刷新后若存在未完成运行，会先查询运行状态并重连事件流恢复进行中的回复。
- `POST /api/ai/runs/{run_id}/cancel` 取消后台生成：已生成文本与工具轨迹保存为 `status=cancelled` 的助手消息，并写入操作审计日志「取消 AI 对话」；会话详情展示「已取消」标记。
- 运行事件缓冲保存在进程内存中（保留约 10 分钟，适用于单进程部署）；服务重启或多 worker 下未完成运行无法回放，前端会回退为加载已持久化的会话详情。

会话与消息持久化在 `ai_sessions` / `ai_messages`（按 `user_id` 归属当前登录成员），页面刷新或从左侧会话列表进入均可回看完整的工具调用记录。`/api/ai/chat` 与其他业务接口一样需要登录 `Authorization: Bearer <token>`。

## 对 AI 友好：Agent 接入

站点首先是一套 API，界面只是它的一个客户端。外部 AI 与脚本可以从以下入口了解全部能力：

| 入口 | 说明 |
| --- | --- |
| `GET /llms.txt` | 面向 LLM 的站点摘要与入口索引 |
| `GET /openapi.json` / `/docs` | 完整 OpenAPI 规范与可交互 Swagger UI（含中文摘要、参数说明与枚举） |
| `GET /api/agent/guide` | 面向外部 AI 编程助手的 Markdown 接入指南（可直接投喂） |
| `GET /api/agent/manifest` | 机器可读的 JSON 能力清单：端点、工作流、工具列表、枚举与中文标签 |

### 让外部 AI 自动完成任务的推荐流程

1. 在「AI 助手 → API 接入」生成令牌（形如 `qzp_…`，**只显示一次**，服务端仅保存 SHA-256 哈希）。
2. 外部 AI 在请求头携带 `X-API-Key: <token>`（也支持 `Authorization: Bearer <token>`）。
3. 按以下流程调用：

```bash
# 1) 读取指派给 AI 的待办任务（含需求背景、完成标准、claim/complete 链接）
curl -s "$BASE/api/agent/tasks?assignee=ai&status=todo" \
  -H "X-API-Key: $PMS_TOKEN"

# 2) 认领任务（状态 → doing，负责人 → AI 助手，写入动态）
curl -s -X POST "$BASE/api/agent/tasks/12/claim" \
  -H "X-API-Key: $PMS_TOKEN" -H "Content-Type: application/json" \
  -d '{"agent_name": "Claude Code"}'

# 3) 提交完成说明（写入 completion_note、评论、工时、完成时间与动态）
curl -s -X POST "$BASE/api/agent/tasks/12/complete" \
  -H "X-API-Key: $PMS_TOKEN" -H "Content-Type: application/json" \
  -d '{"summary": "已完成…（做了什么、产出、验证方式）", "consumed_hours": 1.5}'
```

- Agent API 使用独立令牌（`X-API-Key`），**不需要也不接受站点登录 Token**；请勿把两者混用。
- `GET /api/agent/tasks` 支持 `assignee=ai|me|any|<姓名、手机号或ID>`（`me` 指令牌创建者）、`status=todo|doing|done|active|all`、`project_id`、`limit`。
- `POST /complete` 的 `status` 默认为 `done`；执行受阻时传 `doing` 或 `todo` 并写明原因，不会把任务误标为完成，同时可用 `POST /api/agent/tasks/{id}/comment` 记录阻塞。
- 令牌撤销立即生效：旧令牌再次请求返回 `401`（`X-API-Key` 与 `Bearer` 均失效）。
- 页面「API 接入」会自动生成包含当前 Base URL 与最新令牌的提示词，可直接复制给 Claude Code、Cursor 等编程助手。

### 站点登录与权限

除 `/api/health`、`/api/auth/login`、Agent API（`/api/agent/*`，使用 `X-API-Key`）与文档外，所有站点 REST API 都需要请求头 `Authorization: Bearer <登录 token>`。登录：

```bash
curl -s -X POST "$BASE/api/auth/login" -H "Content-Type: application/json" \
  -d '{"phone": "13800000001", "password": "123456"}'
# → { "token": "…", "user": { "id": 1, "name": "林墨", "phone": "13800000001", "is_admin": true, … } }
```

| 能力 | 说明 |
| --- | --- |
| 账号字段 | 成员有 `name`、`phone`（唯一登录账号）、`password`（明文存储，响应永不返回）、`role`（职位说明）、`color`、`is_admin`（0/1）、`is_ai`；不再有邮箱字段 |
| 登录会话 | 登录签发随机 Token，服务端 `user_sessions` 只保存 SHA-256 哈希，30 天有效；退出登录删除会话，旧 Token 立即 401 |
| 个人资料 | `GET/PATCH /api/auth/me`：查看自己、修改姓名 / 手机号 / 密码 |
| 禁止注册 | 没有注册接口；成员只能由管理员通过 `POST /api/users` 添加 |
| 权限规则 | 管理员（`is_admin=1`）：全部操作 + 成员管理 + 模型配置；普通成员（`is_admin=0`）：除 `/api/users*` 与 `/api/ai/settings*` 外的全部功能（越权返回 403） |
| 管理员保护 | 内置 AI 成员不可编辑 / 删除；管理员不能删除自己；至少保留一位管理员；管理员重置成员密码或修改手机号后该成员其他会话失效 |

### 核心 REST API

| 资源 | 端点 |
| --- | --- |
| 登录与账号 | `POST /api/auth/login`、`POST /api/auth/logout`、`GET/PATCH /api/auth/me` |
| 成员管理（仅管理员） | `GET/POST /api/users`、`PATCH/DELETE /api/users/{id}`（列表默认每页 20 个，支持 `limit=20/50/100` 与 `offset`、`q` 搜索） |
| 站点 | `GET /api/meta`（当前登录成员、全部成员、枚举与中文标签）、`GET /api/dashboard`、`GET /api/search?q=` |
| 项目 | `GET/POST /api/projects`、`GET/PATCH/DELETE /api/projects/{id}`、`GET /api/projects/{id}/activities` |
| 需求 | `GET/POST /api/requirements`、`GET/PATCH/DELETE /api/requirements/{id}`、`GET/POST /api/requirements/{id}/comments` |
| 任务 | `GET/POST /api/tasks`、`GET/PATCH/DELETE /api/tasks/{id}`、`GET/POST /api/tasks/{id}/comments`（列表 `status=active` 表示未取消，供看板分页） |
| BUG | `GET/POST /api/bugs`、`GET/PATCH/DELETE /api/bugs/{id}`、`GET/POST /api/bugs/{id}/comments` |
| AI | `POST /api/ai/chat`（SSE）、`GET/POST /api/ai/sessions`、`GET/PATCH/DELETE /api/ai/sessions/{id}`、`GET /api/ai/runs/{run_id}`、`GET /api/ai/runs/{run_id}/stream`（断线重连）、`POST /api/ai/runs/{run_id}/cancel`（取消并保留部分回复）、`GET /api/ai/status`（全部成员）；`GET/PUT /api/ai/settings`、`POST /api/ai/settings/test`（**仅管理员**） |
| 令牌 | `GET/POST /api/ai/tokens`、`DELETE /api/ai/tokens/{id}` |
| Agent | `GET /api/agent/tasks`、`GET /api/agent/tasks/{id}`、`POST /api/agent/tasks/{id}/claim|complete|comment`（`X-API-Key`） |

约定：

- 列表统一返回 `{ "items": [...], "total": n }`，支持组合筛选与 `limit` / `offset`；需求与 BUG 列表同样支持分页。前端主要列表默认每页 20 条，可选 20 / 50 / 100。
- 错误统一为 `{ "detail": "中文可读说明" }`，并使用正确的 HTTP 状态码（400 参数 / 401 未登录或令牌失效 / 403 无权限 / 404 不存在）。
- 列表筛选中的 `assignee` 直接接受 `me`（当前登录成员）、`ai`、成员姓名、手机号或 ID；前端需求 / 任务 / BUG 页面默认把负责人筛选设为当前登录成员。
- 枚举值与中文标签以 `GET /api/meta` 为准；例如任务状态 `todo/doing/done/cancelled`、需求状态 `draft/clarifying/confirmed/in_progress/done/closed`、BUG 状态 `open/confirmed/resolved/closed`。

## 架构与代码结构

```text
┌──────────────────────────────────────────────────────────────────────┐
│ 浏览器：React 19 + Vite + TypeScript + OpenUI（@openuidev/react-ui）   │
│ 个人看板 / 项目 / 需求 / 任务 / BUG / AI 控制台 / 全局搜索 / 详情抽屉      │
└───────────────┬──────────────────────────────────────────────────────┘
                │ REST（JSON） + SSE（/api/ai/chat）
┌───────────────▼──────────────────────────────────────────────────────┐
│ 认证与权限      auth.py（Bearer 登录会话 · AuthContextMiddleware ·      │
│                 require_user / require_admin）                        │
├──────────────────────────────────────────────────────────────────────┤
│ FastAPI 路由层  routers/（auth, users, core, projects, requirements,  │
│                          tasks, bugs, ai, agent）                     │
├──────────────────────────────────────────────────────────────────────┤
│ 业务操作层      services/ops.py + accounts.py —— 所有写入的唯一入口      │
│   UI / REST / AI 工具 / 外部 Agent 共用同一套校验、状态流转与动态记录       │
├───────────────────────────────┬──────────────────────────────────────┤
│ AI 服务                        │ 数据访问                              │
│  ai_tools.py   工具定义与执行器  │  SQLAlchemy 2 + models.py            │
│  llm_agent.py  模型流式工具调用  │  SQLite（默认） / MySQL（DATABASE_URL）│
│  local_agent.py 本地向导引擎     │                                      │
├───────────────────────────────┴──────────────────────────────────────┤
│ 外部 AI 编程助手 ── X-API-Key ──▶ /api/agent/*（读取任务 / 认领 / 完成）  │
└──────────────────────────────────────────────────────────────────────┘
```

```text
pms/
├── backend/
│   ├── app/
│   │   ├── main.py            # FastAPI 应用、CORS、Auth 中间件、OpenAPI 元数据、SPA 托管、/llms.txt
│   │   ├── auth.py            # 登录会话（user_sessions）、AuthContextMiddleware（请求日志/异常日志）、require_user / require_admin
│   │   ├── logging_setup.py   # 日志格式与输出配置（控制台 + 可选 LOG_FILE）
│   │   ├── config.py          # pydantic-settings 配置（.env / 环境变量）
│   │   ├── database.py        # 引擎与会话（SQLite WAL / MySQL 连接池）、旧库结构检查
│   │   ├── models.py          # SQLAlchemy 2 模型（15 张表，含 audit_logs、attachments、notifications）
│   │   ├── schemas.py         # Pydantic 请求/响应模型与 OpenAPI 说明
│   │   ├── constants.py       # 枚举与中文标签
│   │   ├── seed.py            # 演示数据（含演示账号）；python -m app.seed --reset
│   │   ├── services/
│   │   │   ├── ops.py         # 业务操作层（CRUD、状态流转、动态、看板、搜索、令牌）
│   │   │   ├── accounts.py    # 成员账号管理（添加 / 编辑 / 权限保护 / 个人资料）
│   │   │   ├── audit.py       # 管理员操作审计日志（写入、兜底记录、查询）
│   │   │   ├── serializers.py # ORM → 响应模型
│   │   │   ├── ai_tools.py    # 25 个 AI 工具定义与执行器
│   │   │   ├── llm_agent.py   # OpenAI 兼容模型：系统提示词、流式工具调用、错误映射
│   │   │   └── local_agent.py # 本地模式：意图路由、澄清向导、拆解、自动完成
│   │   └── routers/           # auth / users / audit / core / projects / requirements / tasks / bugs / ai / attachments / notifications / agent / common（共享评论路由）
│   ├── tests/                 # pytest 端到端测试（9 个文件、37 项）
│   ├── requirements.txt
│   └── .env.example
├── frontend/
│   ├── src/
│   │   ├── lib/               # api.ts（Token 注入、401 处理、REST + SSE 解析）、types.ts、format.ts、store.tsx、hooks.ts
│   │   ├── components/        # Layout、ui（含 Pager）、forms、drawers、overlays、AiPanels、TaskCard、Brand
│   │   ├── pages/             # Login / Dashboard / Projects / ProjectDetail / Requirements / Tasks / Bugs / AIPage / Users / AuditLog
│   │   └── styles/            # tokens / base / openui / layout / components / pages / ai / auth
│   ├── dist/                  # 已构建产物（由 FastAPI 直接托管）
│   └── package.json
├── scripts/
│   └── migrate_to_mysql.py    # SQLite → MySQL 数据迁移脚本（保留 ID、校验行数）
├── start.bat / start.sh
├── Dockerfile / .dockerignore / docker-compose.yml  # 容器化部署
├── docs/
│   ├── DEPLOYMENT.md          # HTTPS / Nginx 反向代理与日志采集指南
│   └── OPTIMIZATION_ROADMAP.md # 后续优化清单
└── README.md
```

### 前端与 OpenUI

- 前端使用 **OpenUI**（`@openuidev/react-ui`）提供的 `Button`、`Input`、`TextArea`、`Select`、`MarkDownRenderer` 等组件与主题变量；`MarkDownRenderer` 通过 `remark-gfm` 支持表格与任务列表。
- 在其上叠加了自研的紧凑设计系统（`src/styles/`）：暖灰底 + 松柏绿主色 + 深色侧栏、12–13px 高密度排版、Manrope 数字字体、统一的圆角/阴影/状态色与动效。
- AI 消息区、工具调用时间线、详情抽屉、表单弹层均为针对业务定制的组件，以保证工具调用可见、结果可追溯、数据操作后全局即时刷新。

### 后端关键设计

- **请求级登录上下文**：`AuthContextMiddleware` 解析 `Authorization: Bearer` 令牌并把当前成员 ID 写入 `request.state` 与 ContextVar。`ops.get_current_user()` 因此在 REST、SSE 流式 AI、本地向导和工具调用中都自动指向当前登录成员——「我的任务」、默认负责人、创建人 / 提交人天然正确，普通成员与管理员看到的数据也各自按身份计算；AI 会话按 `user_id` 隔离。
- **权限双层校验**：后端通过路由依赖执行 `require_user`（登录）与 `require_admin`（仅管理员：`/api/users*`、`/api/ai/settings*`、`/api/audit-logs*`），前端同时隐藏入口（普通成员无「成员管理」「操作日志」导航、无「模型设置」按钮与切换入口，直接访问 `/users` 或 `/audit-logs` 显示无权限页）。
- **操作审计与运行日志**：登录、业务操作（经 `ops.log_activity` 自动记录）、成员管理、模型设置、令牌、上传、AI 会话与外部 Agent 操作写入 `audit_logs`；未被显式覆盖的写请求由中间件兜底记录。管理员可在「操作日志」页按分类 / 关键词筛选查询；同时服务端输出结构化请求日志、异常堆栈与 `X-Request-ID` 响应头，支持 `LOG_LEVEL` 与 `LOG_FILE` 配置。
- **单一业务入口**：所有写入都经过 `services/ops.py`。AI 工具、外部 Agent API、REST 路由与界面共用同一套校验、状态流转、完成时间、评论与动态逻辑，不会出现「API 改了但看板没更新」的问题。
- **AI 工具即业务能力**：`ai_tools.py` 的工具不是提示词里的假动作，而是直接调用 `ops` 的真实操作；每个工具返回统一的 `{ok, summary, data, link}`，前端据此渲染时间线并在写操作后刷新页面数据。
- **完成说明是一等字段**：任务有 `acceptance_criteria`（完成标准）与 `completion_note`（完成说明）；AI 与外部 Agent 完成任务时必须写入说明，自动进入任务评论与动态，便于人工复核。
- **流式协议简单可靠**：后端统一产出 `session / delta / tool_start / tool_result / suggestions / error / done` 事件；模型模式与本地模式对前端完全同构。
- **API Key 与令牌安全**：模型 Key 仅服务端保存且只返回掩码；Agent 令牌只保存哈希、只显示一次、撤销立即生效。

## 数据模型

| 表 | 关键字段 | 说明 |
| --- | --- | --- |
| `users` | name, phone(唯一，可空仅 AI), password(明文，接口不返回), role, color, is_ai, is_admin(0/1) | 成员与 AI 执行成员；已移除 email / is_current；`is_admin` 以 0/1 存储（SQLite INTEGER / MySQL TINYINT(1)） |
| `user_sessions` | user_id, token_hash(唯一), created_at, last_seen_at, expires_at | 登录会话；只保存 Token 的 SHA-256 哈希，退出登录即删除，30 天过期 |
| `projects` | name, key(唯一), description, color, status, owner_id, start_date, due_date | 项目 |
| `requirements` | project_id, title, description, acceptance_criteria, status, priority, category, source, creator_id, assignee_id | 需求 |
| `tasks` | project_id, requirement_id, title, description, acceptance_criteria, status, priority, assignee_id, estimate_hours, consumed_hours, start_date, due_date, tags(JSON), completion_note, completed_at | 任务；`acceptance_criteria` + `completion_note` 支撑 AI 执行闭环 |
| `bugs` | project_id, requirement_id, task_id, title, description, steps, environment, severity, priority, status, reporter_id, assignee_id, resolution, resolved_at | 缺陷 |
| `comments` | entity_type + entity_id, user_id, content | 需求 / 任务 / BUG / 项目评论（多态） |
| `activities` | entity_type + entity_id, project_id, actor_id, action, detail | 协作动态 |
| `ai_sessions` / `ai_messages` | user_id, title, context(JSON) / role, content, reasoning_content, tool_trace(JSON), status(completed/cancelled/error) | AI 会话按成员隔离；`context` 保存该成员本地向导状态；`status=cancelled` 表示用户取消并保留部分回复 |
| `ai_settings` | base_url, api_key, model | 全局模型配置（单行）；仅管理员可读写，保存后所有成员共用 |
| `api_tokens` | created_by_id, name, prefix, token_hash(唯一), last_used_at, revoked_at | 外部 Agent 令牌（SHA-256 哈希）；`me` 解析为令牌创建者 |
| `audit_logs` | created_at, user_id, user_name, category, action, detail, entity_type/id, method, path, status_code, ip, request_id | 操作审计日志；记录登录、业务操作、管理员操作与兜底写请求，仅管理员可查询 |
| `attachments` | entity_type, entity_id, name, url, object_key, size, content_type, uploader_id, created_at | 项目 / 需求 / 任务 / BUG 附件；文件存储于阿里云 OSS，下载由后端代理并强制以附件形式返回 |
| `notifications` | user_id, actor_id, type(mention/comment), entity_type/id, title, content, link, is_read, created_at | 站内通知；评论 @ 提及与实体负责人评论提醒，按成员隔离，支持未读数与标记已读 |

所有日期时间以「无时区 UTC」入库、序列化为带 `Z` 的 ISO 时间，业务日期（截止 / 今天 / 逾期）按 `APP_TZ`（默认东八区）计算，兼容 SQLite 与 MySQL。

## 数据库与 MySQL 升级

默认使用 SQLite，文件位于 `backend/data/pms.db`（WAL 模式，首次启动自动建表并写入演示数据）。

升级到 MySQL 时：

1. 创建数据库（要求 `utf8mb4`）：

   ```sql
   CREATE DATABASE pms CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
   CREATE USER 'pms'@'%' IDENTIFIED BY 'your_password';
   GRANT ALL PRIVILEGES ON pms.* TO 'pms'@'%';
   FLUSH PRIVILEGES;
   ```

2. 迁移数据（保留原始 ID；脚本会先在目标库建表、按外键顺序复制、重置 `AUTO_INCREMENT` 并回读校验行数）：

   ```bash
   pip install -r backend/requirements.txt          # 已包含 pymysql 与 cryptography
   python scripts/migrate_to_mysql.py \
     --target "mysql+pymysql://pms:your_password@127.0.0.1:3306/pms?charset=utf8mb4"
   ```

   目标库已有数据时脚本会中止；确认覆盖可加 `--force`。脚本也支持指向另一套 SQLite 文件做迁移演练。

3. 在 `backend/.env` 中配置并重启：

   ```env
   DATABASE_URL=mysql+pymysql://pms:your_password@127.0.0.1:3306/pms?charset=utf8mb4
   ```

说明：

- 模型定义全部使用跨库类型（`String(n)` / `Text` / `Date` / `DateTime` / `Float` / `Boolean` / `JSON`），没有 SQLite 专属字段；SQLite 的 `PRAGMA` 仅在 SQLite 引擎上设置。`is_admin` 在 SQLite 中为 INTEGER 0/1，在 MySQL 中为 TINYINT(1) 0/1，语义一致。
- 迁移清单已包含新表 `user_sessions` 与新增字段（`users.phone/password/is_admin`、`ai_sessions.user_id`、`api_tokens.created_by_id`）；从旧版（email 结构）升级时请先重置 SQLite 演示库，再迁移到 MySQL。
- 空库启动时 `Base.metadata.create_all` 会自动建表；生产环境若需要版本化迁移，可在现有模型基础上接入 Alembic。
- 从 MySQL 切回 SQLite 只需移除 `DATABASE_URL` 或改回 `sqlite:///…`。
- 密码按需求约定以明文保存在 `users.password`（仅内部小团队使用）；如未来对外部署，建议改为 bcrypt/argon2 哈希并强制 HTTPS。

## 开发与测试

```bash
# 后端测试（使用独立的临时 SQLite 库，不污染演示数据；默认以管理员登录）
cd backend
python -m pytest -q
# 37 passed（9 个测试文件）：站点与筛选 / 校验错误 / CRUD 与状态流转 / Agent API 全流程与撤销 /
#            本地模式澄清-拆解-自动完成 / 指令与已有需求澄清 / 模型设置掩码与清除 /
#            未登录 401 与登录失败 / 个人资料与退出登录 / 普通成员与管理员权限 /
#            成员管理（添加、编辑、重置密码、删除、最后管理员保护） / 全局模型配置共享 /
#            AI 工具审批、只读守卫与事务回滚 / 审批卡片 approve 与 reject 接口 /
#            Markdown 图片内容与上传接口 / 操作日志（仅管理员、覆盖业务与登录记录、不落密码） /
#            BUG 聚合统计（分页不影响统计、筛选同步生效） / 项目状态分布统计 /
#            健康检查数据库探测 / 项目列表分页与统计 / 项目轻量选项接口 / 看板列表与统计一致性 / AI 会话消息数聚合 /
#            Agent 令牌 last_used_at 写库节流 / 附件上传、列表、下载与删除 / 附件白名单与大小限制 / 删除实体级联清理附件 /
#            @提及解析（中文姓名、跳过 AI）/ 评论通知（提及优先去重、负责人提醒）/ 未读数量与标记已读、越权隔离 /
#            SSE 事件序号与 run 回放（断线重连）/ 运行归属隔离 / 取消保留部分回复并写入取消审计

# 前端类型检查与构建
cd frontend
npx tsc --noEmit
npm run build
```

测试与端到端验证覆盖的关键路径：

- 未登录 / 无效 Token 访问业务接口返回 401；登录成功返回 Token；错误密码 401；退出登录后 Token 立即失效
- 修改个人资料：姓名 / 手机号 / 密码；手机号唯一校验；重置密码后旧登录态失效
- 权限：普通成员可访问全部业务接口、不能访问 `/api/users*` 与 `/api/ai/settings*`（403）；无注册接口；管理员添加 / 编辑 / 删除成员；不能删除自己、AI 成员或最后一位管理员
- 普通成员的看板、`assignee=me` 与 AI 助手均以自己的身份执行；AI 会话按成员隔离（管理员也不能读取他人会话）
- 全局模型：管理员保存后普通成员 `/api/ai/status` 立即显示该模型且无法读写配置；清除后全体回退本地模式
- 浏览器实测：登录页（演示账号、错误提示）、需求 / 任务 / BUG 默认负责人、看板 / 列表分页（每页 20、翻页、切换 50 条）、管理员添加成员、新成员无管理入口与无权限页、个人资料改名、普通成员苏辰的数据视图
- Agent API 读取 → 认领 → 提交完成说明 → 完成说明 / 评论 / 工时落库；令牌撤销后 401
- 本地模式 5 问需求澄清 → 创建结构化需求 → 一次生成关联任务 → 自动完成全部 AI 待办并写入可交付内容
- 任务状态往返时 `completed_at` 正确设置与清空；删除需求后任务 / BUG 保留并解除关联
- 模型 Key 不回显、留空不覆盖、可清除回退本地模式
- 操作日志：管理员可查询、普通成员 403；项目 / 评论 / 登录失败 / 成员管理操作均有记录且不含密码明文
- BUG 列表统计由后端聚合返回，分页不改变统计、筛选条件同步生效；项目详情页需求 / 任务 / BUG 改为服务端分页
- 附件：上传到阿里云 OSS 并关联项目 / 需求 / 任务 / BUG；可列表、下载（保留原始文件名、强制 attachment）与删除；扩展名白名单与 50MB 限制；操作写入动态与操作日志；删除实体时级联清理附件记录
- 站内通知：评论中 `@姓名` 提及成员或评论实体时通知相关负责人（不通知自己与 AI）；通知列表 / 未读数 / 单条已读 / 全部已读按成员隔离；标记已读不产生操作审计日志
- AI 对话容错：SSE 事件带连续序号与 `run_id`；运行状态 / 事件回放 / 取消接口按成员隔离；取消生成会保留部分回复并标记 `status=cancelled`，写入「取消 AI 对话」操作日志

## 设计取舍与后续路线

**有意做的简化（相对禅道）：**

- 六个模块、一套状态机；去掉产品 / 计划 / 发布 / 测试单 / 文档 / 组织管理等重模块。
- 单工作区；权限只做「管理员 / 普通成员」两级，不引入细粒度项目角色或 RBAC 矩阵。目前仅「成员管理」「操作日志」与「模型配置」为管理员专属，其余业务功能对全部登录成员开放。
- 不开放注册，成员由管理员线下开通；密码按需求以明文存储（小团队内部工具），接口响应不返回密码字段。
- 评论为扁平结构（无多层回复），支持附件与 @ 提及站内通知；动态只保留最近协作事件；不使用 WebSocket，页面在写操作后主动刷新。
- 列表分页由后端 `limit/offset` 驱动，前端默认每页 20 条、可选 20 / 50 / 100；项目详情内的需求 / 任务 / BUG 列表同样为服务端分页，仅在对应标签页激活时加载当前页。
- 本地模式是确定性的规则向导，不追求开放式闲聊；需要自由对话时由管理员配置任意 OpenAI 兼容模型即可，所有成员共用。
- 模型配置为实例级全局配置（单行 `ai_settings` + 环境变量兜底），不是成员级个人配置。
- AI 工具层已补充人工审批（删除与批量拆解）与「读工具只读会话 + 写工具单工具事务回滚」；审批状态复用 `ai_sessions.context`，未引入独立审批表与数据库只读账号。若后续面向更大范围或更高风险的数据操作，可进一步扩展为数据库级只读连接与可配置审批策略。

**后续可演进方向：**

- 更细粒度角色 / 项目成员权限、多工作区、通知（站内 / 飞书 / 邮件）
- 密码哈希与登录限流、会话管理页（查看 / 踢出其他设备）
- 附件、@ 提及、需求父子拆分、迭代与里程碑、工时报表
- 更完整的性能与工程化优化项见 [`docs/OPTIMIZATION_ROADMAP.md`](docs/OPTIMIZATION_ROADMAP.md)（密码哈希、登录限流、异步阻塞、全文搜索、Alembic、多进程部署、测试与 CI 等）；部署相关见 [`docs/DEPLOYMENT.md`](docs/DEPLOYMENT.md)
- MCP Server 封装（复用现有工具定义），让本地编程助手零配置接入
- 基于 OpenUI Lang 的生成式报表 / 仪表盘，让 AI 直接生成可交互的经营视图
- 生产部署：Alembic 迁移、PostgreSQL / MySQL 高可用、对象存储与审计日志
