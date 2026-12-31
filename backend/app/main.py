import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text

from .auth import AuthContextMiddleware, require_user
from .config import PROJECT_DIR, settings
from .database import engine, init_db
from .logging_setup import setup_logging
from .routers import agent, ai, attachments, audit, auth, bugs, core, notifications, projects, requirements, tasks, uploads, users
from .seed import seed_if_empty
from .services.ops import OpError

setup_logging()
logger = logging.getLogger("pms.app")

FRONTEND_DIST = PROJECT_DIR / "frontend" / "dist"


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    seed_if_empty()
    logger.info("飞舟 PMS 已启动（数据库：%s）", settings.resolved_database_url)
    yield
    logger.info("飞舟 PMS 已停止")


DESCRIPTION = """
飞舟 PMS 是一套面向小团队的轻量项目管理服务，简化自禅道：保留 **个人看板、项目、需求、任务、BUG、AI** 六个模块，并支持多成员登录与管理员权限。

- **登录与权限**：手机号 + 密码登录（不开放注册，管理员在成员管理中开通账号）。系统只有两种角色：管理员（全部操作）与普通成员（除成员管理、模型配置外的全部功能）。
- **AI 友好**：所有能力先有 REST API，再有界面；内置 AI 助手通过工具调用完成需求澄清、任务拆解、任务自动执行。模型配置为全局设置，保存后所有成员默认使用同一个模型。
- **外部 Agent 接入**：通过 `X-API-Key` 读取任务、认领、提交完成说明，接入指南见 `/api/agent/guide`。
- **鉴权方式**：除登录、健康检查、Agent API 与文档外，站点 REST API 都需要 `Authorization: Bearer <登录 token>`（Swagger 右上角 Authorize 可填入登录返回的 token）。
- **数据层**：默认 SQLite，可通过 `DATABASE_URL` 无缝切换到 MySQL。
- **操作日志**：登录、业务操作、管理员操作与兜底请求都会记录到操作日志（`audit_logs`），仅管理员可通过 `/api/audit-logs` 与页面「管理 → 操作日志」查询。
""".strip()

TAGS_METADATA = [
    {"name": "登录与账号", "description": "手机号 + 密码登录、退出登录、查看与修改个人资料"},
    {"name": "成员管理（仅管理员）", "description": "添加成员、编辑资料、设置管理员与重置密码、删除成员（不开放自助注册）"},
    {"name": "操作日志（仅管理员）", "description": "管理员审计：登录、业务操作、成员管理、模型设置、令牌等操作记录查询"},
    {"name": "站点", "description": "当前用户、元数据、个人看板聚合、全局搜索"},
    {"name": "项目", "description": "项目 CRUD 与进度统计"},
    {"name": "需求", "description": "需求 CRUD、验收标准、关联任务与评论"},
    {"name": "任务", "description": "任务 CRUD、状态流转、完成标准、工时与评论"},
    {"name": "BUG", "description": "缺陷 CRUD、严重程度、复现步骤与解决方案"},
    {"name": "AI 助手", "description": "按成员隔离的会话、SSE 对话、模型设置（仅管理员）与 API 令牌"},
    {"name": "上传", "description": "图片上传到阿里云 OSS，返回完整访问链接"},
    {"name": "附件", "description": "项目 / 需求 / 任务 / BUG 附件上传到阿里云 OSS、列表、下载与删除"},
    {"name": "通知", "description": "站内通知：评论 @ 提及与负责人评论提醒，未读数量、标记已读"},
    {"name": "Agent API（外部 AI 接入）", "description": "供外部 AI 读取任务列表、认领、完成任务（X-API-Key）"},
]


def create_app() -> FastAPI:
    app = FastAPI(
        title=f"{settings.app_name} API",
        description=DESCRIPTION,
        version="1.1.0",
        lifespan=lifespan,
        openapi_tags=TAGS_METADATA,
        docs_url="/docs",
        redoc_url=None,
    )

    # 注意顺序：AuthContextMiddleware 先加（内层），CORSMiddleware 后加（最外层）
    app.add_middleware(AuthContextMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.exception_handler(OpError)
    async def op_error_handler(_request: Request, exc: OpError):
        return JSONResponse(status_code=exc.status_code, content={"detail": exc.message})

    @app.get("/api/health", tags=["站点"], summary="健康检查（无需登录）", description="探测服务与数据库连接；数据库不可用时返回 503，便于容器编排与反向代理健康检查。")
    def health():
        try:
            with engine.connect() as conn:
                conn.execute(text("SELECT 1"))
        except Exception as exc:
            logger.error("健康检查数据库探测失败：%s", exc)
            return JSONResponse(status_code=503, content={"ok": False, "database": "error"})
        return {"ok": True, "database": "ok"}

    # 开放路由：登录、Agent API（自带 X-API-Key 鉴权）
    app.include_router(auth.router)
    app.include_router(agent.router)
    # 需要登录的路由：所有业务接口
    for router in (core.router, projects.router, requirements.router, tasks.router, bugs.router, ai.router, uploads.router, attachments.router, notifications.router):
        app.include_router(router, dependencies=[Depends(require_user)])
    # 管理员专属：成员管理与操作日志
    app.include_router(users.router)
    app.include_router(audit.router)

    @app.get("/llms.txt", include_in_schema=False)
    def llms_txt(request: Request):
        base = str(request.base_url).rstrip("/")
        text = f"""# {settings.app_name}

> 轻量、AI 友好的项目管理服务（个人看板 / 项目 / 需求 / 任务 / BUG / AI），支持多成员登录与管理员权限。

## 给 AI 助手 / 编程 Agent 的入口
- Agent 接入指南（Markdown）：{base}/api/agent/guide
- Agent 能力清单（JSON）：{base}/api/agent/manifest
- OpenAPI 规范：{base}/openapi.json
- Swagger 文档：{base}/docs
- 站点元数据（枚举、中文标签、成员）：{base}/api/meta（需登录）

## 登录与权限
- 登录：POST {base}/api/auth/login  {{"phone": "13800000001", "password": "123456"}} → 返回 token
- 站点 REST API 需带请求头：Authorization: Bearer <token>
- 不开放注册：成员由管理员通过 /api/users 添加（管理员专属接口：/api/users* 与 /api/ai/settings*）
- 模型配置为全局设置，管理员保存后所有成员默认使用同一个模型

## 核心 REST API（需登录 Bearer Token）
- 个人看板聚合：GET {base}/api/dashboard
- 项目：GET/POST {base}/api/projects · GET/PATCH/DELETE {base}/api/projects/{{id}}
- 需求：GET/POST {base}/api/requirements · GET/PATCH/DELETE {base}/api/requirements/{{id}}（列表支持 limit=20/50/100 与 offset）
- 任务：GET/POST {base}/api/tasks · GET/PATCH/DELETE {base}/api/tasks/{{id}}
- BUG：GET/POST {base}/api/bugs · GET/PATCH/DELETE {base}/api/bugs/{{id}}
- 外部 Agent 任务：GET {base}/api/agent/tasks?assignee=ai&status=todo（请求头 X-API-Key，独立于登录 Token）
- AI 对话（SSE）：POST {base}/api/ai/chat

## 推荐流程（外部 AI 自动完成任务）
1. GET /api/agent/tasks?assignee=ai&status=todo
2. POST /api/agent/tasks/{{id}}/claim
3. 按 description 与 acceptance_criteria 完成工作
4. POST /api/agent/tasks/{{id}}/complete，summary 写清产出与验证方式
"""
        return PlainTextResponse(text, media_type="text/markdown; charset=utf-8")

    if FRONTEND_DIST.exists():
        assets_dir = FRONTEND_DIST / "assets"
        if assets_dir.exists():
            app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

        @app.get("/{full_path:path}", include_in_schema=False)
        def spa_fallback(full_path: str):
            if full_path == "api" or full_path.startswith("api/"):
                return JSONResponse(status_code=404, content={"detail": "Not Found"})
            if full_path in ("openapi.json", "redoc"):
                return JSONResponse(status_code=404, content={"detail": "Not Found"})
            candidate = (FRONTEND_DIST / full_path).resolve()
            try:
                candidate.relative_to(FRONTEND_DIST.resolve())
            except ValueError:
                return JSONResponse(status_code=404, content={"detail": "Not Found"})
            if full_path and candidate.is_file():
                return FileResponse(candidate)
            index = FRONTEND_DIST / "index.html"
            if index.exists():
                return FileResponse(index)
            return JSONResponse(status_code=404, content={"detail": "Frontend not built"})

    return app


app = create_app()


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("app.main:app", host="127.0.0.1", port=8000, reload=False)
