# 轻舟 PMS

> 参考禅道、为小团队做减法的项目管理系统：只保留 **个人看板 · 项目 · 需求 · 任务 · BUG · AI** 六个模块，并把「AI 能直接读写数据、自动完成任务」作为一等公民。

前后端分离但单进程交付：后端 **FastAPI + SQLAlchemy 2 + SQLite（可切换 MySQL）**，前端 **React 19 + TypeScript + Vite + OpenUI**。界面紧凑、信息密度高，AI 助手既支持 DeepSeek / OpenAI 兼容模型，也内置了**无需 API Key 即可完整演示的本地模式**。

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
| **个人看板** | 今日问候与工作摘要、四个核心指标（待处理 / 进行中 / 今日到期 / 相关未关闭 BUG）、我的任务三列看板（支持拖拽改状态）、每日简报、我的 BUG、最近动态、项目进展 |
| **项目** | 项目卡片与状态筛选、搜索、进度与「需求 / 任务 / BUG」统计；项目详情含概览 / 需求 / 任务 / BUG / 动态五个标签页、状态分布图、编辑与删除 |
| **需求** | 需求列表（项目 / 状态 / 优先级 / 负责人筛选 + 搜索）、新建 / 编辑 / 删除、Markdown 描述、验收标准清单、关联任务进度、评论；一键触发 **AI 澄清** 与 **拆解为任务** |
| **任务** | 任务看板（拖拽改状态）与列表双视图、多条件筛选、任务详情抽屉（描述、完成标准、完成说明、工时、标签、评论）、快捷状态流转、**让 AI 完成** |
| **BUG** | 严重程度 / 状态 / 优先级 / 负责人筛选与搜索、提交与编辑、复现步骤、环境、解决方案、评论、确认 → 解决 → 关闭 → 重新激活 |
| **AI 助手** | 一个对话框完成全部站点操作：需求挖掘澄清（5 问向导）、任务分解、读取任务并自动完成、查询 / 新建 / 更新项目、需求、任务、BUG；支持模型模式与本地模式；会话历史持久化；工具调用时间线可视化 |
| **AI 设置** | 页面内配置 DeepSeek / OpenAI / 通义千问 / 自定义 OpenAI 兼容服务，测试连接、清除 Key；Key 仅保存在服务端且永不回显明文 |
| **API 接入** | 为外部 AI 编程助手生成 API 令牌，提供「读取任务 → 认领 → 提交完成说明」的 Agent API、接入指南、能力清单与可复制的提示词 / curl 示例 |
| **全局体验** | `Ctrl/⌘ + K` 全局搜索与「问小舟」、顶栏快速新建、Toast 提示、确认弹窗、响应式布局（1180px 以下侧栏收起为图标栏） |

## 界面预览

| 任务看板 | AI 工具调用时间线 |
| --- | --- |
| ![任务看板](docs/screenshots/tasks.png) | ![AI 工具调用](docs/screenshots/ai-auto.png) |

> 截图使用项目内置演示数据（5 位成员，其中 1 位为 AI 助手「AI 助手」；5 个项目、14 条需求、37 个任务、10 个 BUG）。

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

打开 <http://127.0.0.1:8000> 即可使用。FastAPI 文档在 <http://127.0.0.1:8000/docs>。

也可以直接使用启动脚本：

```bash
# Windows
start.bat
# macOS / Linux
./start.sh
```

> 启动脚本会优先使用 `.venv` 或 `backend/.venv` 中的 Python；若缺少依赖会给出安装提示；若 `frontend/dist` 不存在会自动安装并构建前端。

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

### 环境变量

复制 `backend/.env.example` 为 `backend/.env` 按需修改；不配置也能直接运行。

| 变量 | 默认值 | 说明 |
| --- | --- | --- |
| `DATABASE_URL` | `sqlite:///backend/data/pms.db` | 数据库连接；MySQL 示例见下文 |
| `LLM_API_KEY` | 空 | 模型 Key；留空则使用本地模式（也可在页面「模型设置」中保存） |
| `LLM_BASE_URL` | `https://api.deepseek.com` | OpenAI 兼容接口地址 |
| `LLM_MODEL` | `deepseek-chat` | 模型名称 |
| `APP_TZ` | `Asia/Shanghai` | 业务时区，用于「今天 / 逾期」等日期计算 |
| `CORS_ORIGINS` | `*` | 允许的跨域来源，逗号分隔 |

## 5 分钟体验路径

1. **个人看板**：查看今日简报与四个指标；把「待处理」里的任务拖到「进行中」，列计数、指标与动态同步更新。点击任意卡片打开任务详情。
2. **全局搜索**：按 `Ctrl + K`，输入「看板」，在需求、任务之间跳转；输入任意一句话可直接交给小舟。
3. **新建与评论**：顶栏「新建」→ 新建需求 / 任务 / BUG / 项目；在详情抽屉里评论，动态会出现在个人看板与项目详情中。
4. **AI 需求澄清**：进入「AI 助手」，点击「澄清一个需求」，连续回答 5 个问题，得到结构化需求与验收标准；回复「生成任务」一次性生成并关联任务。
5. **AI 自动完成任务**：新开对话，点击「读取并自动完成任务」。小舟会读取 AI 助手的待办任务、逐条认领、按完成标准产出内容，并把完成说明、工时、评论与动态写入任务。
6. **API 接入**：进入「AI 助手 → API 接入」，生成令牌，复制提示词给外部 AI 编程助手（或使用页面里的 curl 示例），在终端里完成「读取 → 认领 → 完成」。
7. **项目详情**：进入「轻舟 PMS 2.0」，切换需求 / 任务 / BUG / 动态标签页，点击「AI 总结进展」让小舟汇总当前项目。

> 演示数据中的 3 个 AI 助手待办任务（发布说明、验收用例清单、Agent API 调用示例）专门为「读取并自动完成」准备，本地模式即可产出完整交付内容。

## AI 助手设计

### 两种模式

| 模式 | 触发条件 | 能力 |
| --- | --- | --- |
| **模型模式** | 配置了 API Key（页面设置或 `LLM_API_KEY` 环境变量） | OpenAI 兼容模型的流式工具调用：开放式对话、按上下文追问澄清、按需求内容智能拆解任务、生成更丰富的交付说明。默认提供 DeepSeek / OpenAI / 通义千问预设，可填任意兼容地址（Kimi、本地 vLLM / Ollama 等） |
| **本地模式** | 未配置 Key（默认） | 确定性的意图路由 + 多轮向导：查询与工作简报、新建 / 更新项目 / 需求 / 任务 / BUG、5 问需求澄清（新建与已有需求）、任务拆解、读取 AI 任务并自动完成。无需任何外部服务即可完整演示 |

- 页面「AI 助手 → 模型设置」可随时切换；切到模型模式不会改动站点数据。模型请求失败时，消息区会显示可读错误（鉴权、网络、超时、模型 404 等），不会静默失败。
- API Key 只保存在服务端 `ai_settings` 表（或环境变量），任何接口都只返回掩码；前端不接触明文 Key。
- 模型调用与本地模式最终都落到同一套工具执行器 `backend/app/services/ai_tools.py`，因此两条路径的行为、校验与副作用完全一致。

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
- 新建：「新建任务：整理项目周报，项目：轻舟 PMS，负责人：AI 助手，优先级：高，截止：2026-12-31」「提交 BUG：…」「新建项目：团队知识库，简介：…」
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
| `suggestions` | 快捷回复建议（如「生成任务」「开始执行」） |
| `error` | 可读错误信息（鉴权 / 连接 / 超时 / 模型返回错误等） |
| `done` | 已持久化的最终消息（含工具时间线）与会话信息 |

会话与消息持久化在 `ai_sessions` / `ai_messages`，页面刷新或从左侧会话列表进入均可回看完整的工具调用记录。

## 对 AI 友好：Agent 接入

站点首先是一套 API，界面只是它的一个客户端。外部 AI 与脚本可以从三个入口了解全部能力：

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

- `GET /api/agent/tasks` 支持 `assignee=ai|me|any|<姓名或ID>`、`status=todo|doing|done|active|all`、`project_id`、`limit`。
- `POST /complete` 的 `status` 默认为 `done`；执行受阻时传 `doing` 或 `todo` 并写明原因，不会把任务误标为完成，同时可用 `POST /api/agent/tasks/{id}/comment` 记录阻塞。
- 令牌撤销立即生效：旧令牌再次请求返回 `401`（`X-API-Key` 与 `Bearer` 均失效）。
- 页面「API 接入」会自动生成包含当前 Base URL 与最新令牌的提示词，可直接复制给 Claude Code、Cursor 等编程助手。

### 核心 REST API

| 资源 | 端点 |
| --- | --- |
| 站点 | `GET /api/meta`（当前用户、成员、枚举与中文标签）、`GET /api/dashboard`、`GET /api/search?q=` |
| 项目 | `GET/POST /api/projects`、`GET/PATCH/DELETE /api/projects/{id}`、`GET /api/projects/{id}/activities` |
| 需求 | `GET/POST /api/requirements`、`GET/PATCH/DELETE /api/requirements/{id}`、`GET/POST /api/requirements/{id}/comments` |
| 任务 | `GET/POST /api/tasks`、`GET/PATCH/DELETE /api/tasks/{id}`、`GET/POST /api/tasks/{id}/comments` |
| BUG | `GET/POST /api/bugs`、`GET/PATCH/DELETE /api/bugs/{id}`、`GET/POST /api/bugs/{id}/comments` |
| AI | `POST /api/ai/chat`（SSE）、`GET/POST /api/ai/sessions`、`GET/PATCH/DELETE /api/ai/sessions/{id}`、`GET/PUT /api/ai/settings`、`POST /api/ai/settings/test`、`GET /api/ai/status` |
| 令牌 | `GET/POST /api/ai/tokens`、`DELETE /api/ai/tokens/{id}` |
| Agent | `GET /api/agent/tasks`、`GET /api/agent/tasks/{id}`、`POST /api/agent/tasks/{id}/claim|complete|comment` |

约定：

- 列表统一返回 `{ "items": [...], "total": n }`，支持组合筛选与 `limit` / `offset`。
- 错误统一为 `{ "detail": "中文可读说明" }`，并用正确的 HTTP 状态码（400 参数 / 404 不存在 / 401 令牌失效）。
- 列表筛选中的 `assignee` 直接接受 `me`、`ai`、成员姓名或 ID，方便人和 AI 使用同一套调用方式。
- 枚举值与中文标签以 `GET /api/meta` 为准；例如任务状态 `todo/doing/done/cancelled`、需求状态 `draft/clarifying/confirmed/in_progress/done/closed`、BUG 状态 `open/confirmed/resolved/closed`。

## 架构与代码结构

```text
┌──────────────────────────────────────────────────────────────────────┐
│ 浏览器：React 19 + Vite + TypeScript + OpenUI（@openuidev/react-ui）   │
│ 个人看板 / 项目 / 需求 / 任务 / BUG / AI 控制台 / 全局搜索 / 详情抽屉      │
└───────────────┬──────────────────────────────────────────────────────┘
                │ REST（JSON） + SSE（/api/ai/chat）
┌───────────────▼──────────────────────────────────────────────────────┐
│ FastAPI 路由层  routers/（core, projects, requirements, tasks, bugs,  │
│                          ai, agent）                                  │
├──────────────────────────────────────────────────────────────────────┤
│ 业务操作层      services/ops.py —— 所有写入的唯一入口                    │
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
│   │   ├── main.py            # FastAPI 应用、CORS、OpenAPI 元数据、SPA 托管、/llms.txt
│   │   ├── config.py          # pydantic-settings 配置（.env / 环境变量）
│   │   ├── database.py        # 引擎与会话（SQLite WAL / MySQL 连接池）
│   │   ├── models.py          # SQLAlchemy 2 模型（11 张表）
│   │   ├── schemas.py         # Pydantic 请求/响应模型与 OpenAPI 说明
│   │   ├── constants.py       # 枚举与中文标签
│   │   ├── seed.py            # 演示数据；python -m app.seed --reset
│   │   ├── services/
│   │   │   ├── ops.py         # 业务操作层（CRUD、状态流转、动态、看板、搜索、令牌）
│   │   │   ├── serializers.py # ORM → 响应模型
│   │   │   ├── ai_tools.py    # 25 个 AI 工具定义与执行器
│   │   │   ├── llm_agent.py   # OpenAI 兼容模型：系统提示词、流式工具调用、错误映射
│   │   │   └── local_agent.py # 本地模式：意图路由、澄清向导、拆解、自动完成
│   │   └── routers/           # core / projects / requirements / tasks / bugs / ai / agent
│   ├── tests/                 # pytest 端到端测试（9 项）
│   ├── requirements.txt
│   └── .env.example
├── frontend/
│   ├── src/
│   │   ├── lib/               # api.ts（REST + SSE 解析）、types.ts、format.ts、store.tsx、hooks.ts
│   │   ├── components/        # Layout、ui、forms、drawers、overlays、AiPanels、TaskCard
│   │   ├── pages/             # Dashboard / Projects / ProjectDetail / Requirements / Tasks / Bugs / AIPage
│   │   └── styles/            # tokens / base / openui / layout / components / pages / ai
│   ├── dist/                  # 已构建产物（由 FastAPI 直接托管）
│   └── package.json
├── scripts/
│   └── migrate_to_mysql.py    # SQLite → MySQL 数据迁移脚本（保留 ID、校验行数）
├── start.bat / start.sh
└── README.md
```

### 前端与 OpenUI

- 前端使用 **OpenUI**（`@openuidev/react-ui`）提供的 `Button`、`Input`、`TextArea`、`Select`、`MarkDownRenderer` 等组件与主题变量；`MarkDownRenderer` 通过 `remark-gfm` 支持表格与任务列表。
- 在其上叠加了自研的紧凑设计系统（`src/styles/`）：暖灰底 + 松柏绿主色 + 深色侧栏、12–13px 高密度排版、Manrope 数字字体、统一的圆角/阴影/状态色与动效。
- AI 消息区、工具调用时间线、详情抽屉、表单弹层均为针对业务定制的组件，以保证工具调用可见、结果可追溯、数据操作后全局即时刷新。

### 后端关键设计

- **单一业务入口**：所有写入都经过 `services/ops.py`。AI 工具、外部 Agent API、REST 路由与界面共用同一套校验、状态流转、完成时间、评论与动态逻辑，不会出现「API 改了但看板没更新」的问题。
- **AI 工具即业务能力**：`ai_tools.py` 的工具不是提示词里的假动作，而是直接调用 `ops` 的真实操作；每个工具返回统一的 `{ok, summary, data, link}`，前端据此渲染时间线并在写操作后刷新页面数据。
- **完成说明是一等字段**：任务有 `acceptance_criteria`（完成标准）与 `completion_note`（完成说明）；AI 与外部 Agent 完成任务时必须写入说明，自动进入任务评论与动态，便于人工复核。
- **流式协议简单可靠**：后端统一产出 `session / delta / tool_start / tool_result / suggestions / error / done` 事件；模型模式与本地模式对前端完全同构。
- **API Key 与令牌安全**：模型 Key 仅服务端保存且只返回掩码；Agent 令牌只保存哈希、只显示一次、撤销立即生效。

## 数据模型

| 表 | 关键字段 | 说明 |
| --- | --- | --- |
| `users` | name, role, color, is_ai, is_current | 成员与 AI 执行成员（当前用户为林墨） |
| `projects` | name, key(唯一), description, color, status, owner_id, start_date, due_date | 项目 |
| `requirements` | project_id, title, description, acceptance_criteria, status, priority, category, source, creator_id, assignee_id | 需求 |
| `tasks` | project_id, requirement_id, title, description, acceptance_criteria, status, priority, assignee_id, estimate_hours, consumed_hours, start_date, due_date, tags(JSON), completion_note, completed_at | 任务；`acceptance_criteria` + `completion_note` 支撑 AI 执行闭环 |
| `bugs` | project_id, requirement_id, task_id, title, description, steps, environment, severity, priority, status, reporter_id, assignee_id, resolution, resolved_at | 缺陷 |
| `comments` | entity_type + entity_id, user_id, content | 需求 / 任务 / BUG / 项目评论（多态） |
| `activities` | entity_type + entity_id, project_id, actor_id, action, detail | 协作动态 |
| `ai_sessions` / `ai_messages` | title, context(JSON) / role, content, tool_trace(JSON) | AI 会话、消息与工具调用记录；`context` 保存本地向导状态 |
| `ai_settings` | base_url, api_key, model | 页面保存的模型配置（单行） |
| `api_tokens` | name, prefix, token_hash(唯一), last_used_at, revoked_at | 外部 Agent 令牌（SHA-256 哈希） |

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

- 模型定义全部使用跨库类型（`String(n)` / `Text` / `Date` / `DateTime` / `Float` / `Boolean` / `JSON`），没有 SQLite 专属字段；SQLite 的 `PRAGMA` 仅在 SQLite 引擎上设置。
- 空库启动时 `Base.metadata.create_all` 会自动建表；生产环境若需要版本化迁移，可在现有模型基础上接入 Alembic。
- 从 MySQL 切回 SQLite 只需移除 `DATABASE_URL` 或改回 `sqlite:///…`。

## 开发与测试

```bash
# 后端测试（使用独立的临时 SQLite 库，不污染演示数据）
cd backend
python -m pytest -q
# 9 passed：站点与筛选 / 校验错误 / CRUD 与状态流转 / Agent API 全流程与撤销 /
#           本地模式澄清-拆解-自动完成 / 指令与已有需求澄清 / 模型设置掩码与清除

# 前端类型检查与构建
cd frontend
npx tsc --noEmit
npm run build
```

测试覆盖的关键路径：

- 未认证、无效令牌、有效令牌、令牌撤销后 401（`X-API-Key` 与 `Bearer`）
- Agent API 读取 → 认领 → 提交完成说明 → 完成说明 / 评论 / 工时落库
- 本地模式 5 问需求澄清 → 创建结构化需求 → 一次生成关联任务 → 自动完成全部 AI 待办并写入可交付内容
- 任务状态往返时 `completed_at` 正确设置与清空；删除需求后任务 / BUG 保留并解除关联
- 模型 Key 不回显、留空不覆盖、可清除回退本地模式

## 设计取舍与后续路线

**有意做的简化（相对禅道）：**

- 六个模块、一套状态机；去掉产品 / 计划 / 发布 / 测试单 / 文档 / 组织管理等重模块。
- 单工作区、单当前用户，不做登录与完整 RBAC（成员用于负责人、评论与动态展示；当前用户为「林墨」）。这使本地启动与 AI 调用零门槛。
- 评论为扁平结构，无附件与 @ 提醒；动态只保留最近协作事件；不使用 WebSocket，页面在写操作后主动刷新。
- 本地模式是确定性的规则向导，不追求开放式闲聊；需要自由对话时接入任意 OpenAI 兼容模型即可。

**后续可演进方向：**

- 认证与 RBAC、多工作区、通知（站内 / 飞书 / 邮件）
- 附件、@ 提及、需求父子拆分、迭代与里程碑、工时报表
- MCP Server 封装（复用现有工具定义），让本地编程助手零配置接入
- 基于 OpenUI Lang 的生成式报表 / 仪表盘，让 AI 直接生成可交互的经营视图
- 生产部署：Alembic 迁移、PostgreSQL / MySQL 高可用、对象存储与审计日志
