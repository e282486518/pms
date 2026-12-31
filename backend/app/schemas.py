from datetime import date, datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, PlainSerializer

from .utils import to_utc_iso

UTCDateTime = Annotated[datetime, PlainSerializer(to_utc_iso, return_type=str, when_used="json")]


class ORMModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# ---------- 通用 ----------


class UserOut(ORMModel):
    id: int
    name: str
    phone: str | None = None
    role: str
    color: str
    is_ai: bool
    is_admin: bool = False
    created_at: UTCDateTime | None = None


# ---------- 登录与成员管理 ----------


class LoginRequest(BaseModel):
    phone: str = Field(min_length=3, max_length=20, description="手机号")
    password: str = Field(min_length=1, max_length=64, description="密码（明文，仅用于登录校验）")


class LoginResponse(BaseModel):
    token: str
    user: UserOut


class ProfileUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=40, description="姓名")
    phone: str | None = Field(default=None, max_length=20, description="手机号")
    password: str | None = Field(default=None, max_length=64, description="新密码；留空表示不修改")


class UserCreate(BaseModel):
    name: str = Field(min_length=1, max_length=40, description="姓名")
    phone: str = Field(min_length=6, max_length=20, description="手机号（登录账号，唯一）")
    password: str = Field(min_length=4, max_length=64, description="初始密码（明文保存）")
    role: str = Field(default="成员", max_length=80, description="职位 / 角色说明")
    color: str | None = Field(default=None, max_length=20, description="头像颜色，留空自动分配")
    is_admin: bool = Field(default=False, description="是否管理员：true=管理员，false=普通成员")


class UserUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=40)
    phone: str | None = Field(default=None, max_length=20)
    password: str | None = Field(default=None, max_length=64, description="重置密码；留空表示不修改")
    role: str | None = Field(default=None, max_length=80)
    color: str | None = Field(default=None, max_length=20)
    is_admin: bool | None = Field(default=None, description="是否管理员")


class UserList(BaseModel):
    items: list[UserOut]
    total: int


class ProjectBrief(BaseModel):
    id: int
    name: str
    key: str
    color: str


class RequirementBrief(BaseModel):
    id: int
    title: str
    status: str
    priority: str


class EntityRef(BaseModel):
    id: int
    title: str


class CommentCreate(BaseModel):
    content: str = Field(min_length=1, max_length=4000, description="评论内容，支持 Markdown 与图片")
    user_id: int | None = Field(default=None, description="评论人 ID，默认当前用户")


class CommentOut(BaseModel):
    id: int
    entity_type: str
    entity_id: int
    content: str
    user: UserOut | None = None
    created_at: UTCDateTime


class AttachmentOut(BaseModel):
    id: int
    entity_type: str
    entity_id: int
    name: str
    url: str
    size: int
    content_type: str
    uploader: UserOut | None = None
    created_at: UTCDateTime


class AttachmentList(BaseModel):
    items: list[AttachmentOut]
    total: int


class NotificationOut(BaseModel):
    id: int
    type: str
    title: str
    content: str = ""
    link: str = ""
    entity_type: str = ""
    entity_id: int = 0
    is_read: bool = False
    actor: UserOut | None = None
    created_at: UTCDateTime


class NotificationList(BaseModel):
    items: list[NotificationOut]
    total: int
    unread: int


class UnreadCountOut(BaseModel):
    count: int


class MarkAllReadOut(BaseModel):
    updated: int


class ActivityOut(BaseModel):
    id: int
    entity_type: str
    entity_id: int
    project_id: int | None = None
    actor: UserOut | None = None
    action: str
    detail: str
    created_at: UTCDateTime


# ---------- 项目 ----------


class ProjectCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120, description="项目名称")
    key: str | None = Field(default=None, max_length=12, description="项目标识（大写字母/数字，2-8 位），留空自动生成")
    description: str = Field(default="", max_length=4000)
    color: str = Field(default="#1F5D4C", max_length=20)
    status: Literal["planning", "active", "paused", "done"] = "planning"
    owner_id: int | None = None
    start_date: date | None = None
    due_date: date | None = None


class ProjectUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    key: str | None = Field(default=None, max_length=12)
    description: str | None = Field(default=None, max_length=4000)
    color: str | None = Field(default=None, max_length=20)
    status: Literal["planning", "active", "paused", "done"] | None = None
    owner_id: int | None = None
    start_date: date | None = None
    due_date: date | None = None


class ProjectStats(BaseModel):
    requirements_total: int = 0
    requirements_open: int = 0
    requirements_done: int = 0
    tasks_total: int = 0
    tasks_todo: int = 0
    tasks_doing: int = 0
    tasks_done: int = 0
    bugs_total: int = 0
    bugs_open: int = 0
    progress: int = Field(default=0, description="基于已完成任务占比的项目进度百分比")
    done_hours: float = 0
    estimate_hours: float = 0
    task_status_counts: dict[str, int] = Field(default_factory=dict, description="按任务状态统计（含已取消），用于项目详情分布图")
    requirement_status_counts: dict[str, int] = Field(default_factory=dict, description="按需求状态统计，用于项目详情分布图")


class ProjectOut(BaseModel):
    id: int
    name: str
    key: str
    description: str
    color: str
    status: str
    owner: UserOut | None = None
    start_date: date | None = None
    due_date: date | None = None
    created_at: UTCDateTime
    updated_at: UTCDateTime
    stats: ProjectStats


class ProjectList(BaseModel):
    items: list[ProjectOut]
    total: int


class ProjectOption(BaseModel):
    id: int
    name: str
    key: str
    color: str
    status: str


class ProjectOptionList(BaseModel):
    items: list[ProjectOption]
    total: int


# ---------- 需求 ----------


class RequirementCreate(BaseModel):
    title: str = Field(min_length=1, max_length=200, description="需求标题")
    project_id: int = Field(description="所属项目 ID（必填，可通过 GET /api/projects 获取）")
    description: str = Field(default="", max_length=20000, description="需求描述，支持 Markdown 与澄清结构化信息")
    acceptance_criteria: str = Field(default="", max_length=12000, description="验收标准，每行一条")
    priority: Literal["urgent", "high", "medium", "low"] = "medium"
    category: Literal["feature", "improvement", "research", "other"] = "feature"
    status: Literal["draft", "clarifying", "confirmed", "in_progress", "done", "closed"] = "draft"
    source: str = Field(default="", max_length=80, description="需求来源，如 用户访谈 / 内部规划 / 客户反馈")
    assignee_id: int | None = None
    creator_id: int | None = None


class RequirementUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    project_id: int | None = None
    description: str | None = Field(default=None, max_length=20000)
    acceptance_criteria: str | None = Field(default=None, max_length=12000)
    priority: Literal["urgent", "high", "medium", "low"] | None = None
    category: Literal["feature", "improvement", "research", "other"] | None = None
    status: Literal["draft", "clarifying", "confirmed", "in_progress", "done", "closed"] | None = None
    source: str | None = Field(default=None, max_length=80)
    assignee_id: int | None = None


class TaskCard(BaseModel):
    id: int
    project_id: int
    requirement_id: int | None = None
    title: str
    status: str
    priority: str
    assignee: UserOut | None = None
    due_date: date | None = None
    estimate_hours: float = 0
    consumed_hours: float = 0
    tags: list[str] = Field(default_factory=list)
    updated_at: UTCDateTime


class RequirementOut(BaseModel):
    id: int
    title: str
    project_id: int
    description: str
    acceptance_criteria: str
    status: str
    priority: str
    category: str
    source: str
    project: ProjectBrief | None = None
    assignee: UserOut | None = None
    creator: UserOut | None = None
    task_total: int = 0
    task_done: int = 0
    created_at: UTCDateTime
    updated_at: UTCDateTime


class RequirementDetail(RequirementOut):
    tasks: list[TaskCard] = Field(default_factory=list)
    comments: list[CommentOut] = Field(default_factory=list)


class RequirementList(BaseModel):
    items: list[RequirementOut]
    total: int


# ---------- 任务 ----------


class TaskCreate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    project_id: int = Field(description="所属项目 ID（必填）")
    requirement_id: int | None = Field(default=None, description="关联需求 ID，可空；需属于同一项目")
    description: str = Field(default="", max_length=20000)
    acceptance_criteria: str = Field(default="", max_length=12000, description="完成标准 / Definition of Done，每行一条，AI 执行任务时的重要依据")
    priority: Literal["urgent", "high", "medium", "low"] = "medium"
    status: Literal["todo", "doing", "done", "cancelled"] = "todo"
    assignee_id: int | None = None
    creator_id: int | None = None
    estimate_hours: float = Field(default=0, ge=0, le=999)
    consumed_hours: float = Field(default=0, ge=0, le=999)
    start_date: date | None = None
    due_date: date | None = None
    tags: list[str] = Field(default_factory=list)
    completion_note: str = Field(default="", max_length=8000)


class TaskUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    project_id: int | None = None
    requirement_id: int | None = None
    description: str | None = Field(default=None, max_length=20000)
    acceptance_criteria: str | None = Field(default=None, max_length=12000)
    priority: Literal["urgent", "high", "medium", "low"] | None = None
    status: Literal["todo", "doing", "done", "cancelled"] | None = None
    assignee_id: int | None = None
    estimate_hours: float | None = Field(default=None, ge=0, le=999)
    consumed_hours: float | None = Field(default=None, ge=0, le=999)
    start_date: date | None = None
    due_date: date | None = None
    tags: list[str] | None = None
    completion_note: str | None = Field(default=None, max_length=8000)


class TaskOut(BaseModel):
    id: int
    title: str
    project_id: int
    requirement_id: int | None = None
    description: str
    acceptance_criteria: str
    status: str
    priority: str
    assignee: UserOut | None = None
    creator: UserOut | None = None
    project: ProjectBrief | None = None
    requirement: EntityRef | None = None
    estimate_hours: float = 0
    consumed_hours: float = 0
    start_date: date | None = None
    due_date: date | None = None
    tags: list[str] = Field(default_factory=list)
    completion_note: str = ""
    created_at: UTCDateTime
    updated_at: UTCDateTime
    completed_at: UTCDateTime | None = None


class TaskDetail(TaskOut):
    comments: list[CommentOut] = Field(default_factory=list)


class TaskList(BaseModel):
    items: list[TaskOut]
    total: int


# ---------- BUG ----------


class BugCreate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    project_id: int = Field(description="所属项目 ID（必填）")
    requirement_id: int | None = None
    task_id: int | None = None
    description: str = Field(default="", max_length=20000)
    steps: str = Field(default="", max_length=8000, description="复现步骤")
    environment: str = Field(default="", max_length=200, description="环境 / 版本 / 设备")
    severity: Literal["blocker", "critical", "major", "minor"] = "major"
    priority: Literal["urgent", "high", "medium", "low"] = "medium"
    status: Literal["open", "confirmed", "resolved", "closed"] = "open"
    reporter_id: int | None = None
    assignee_id: int | None = None
    resolution: str = Field(default="", max_length=8000)


class BugUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    project_id: int | None = None
    requirement_id: int | None = None
    task_id: int | None = None
    description: str | None = Field(default=None, max_length=20000)
    steps: str | None = Field(default=None, max_length=8000)
    environment: str | None = Field(default=None, max_length=200)
    severity: Literal["blocker", "critical", "major", "minor"] | None = None
    priority: Literal["urgent", "high", "medium", "low"] | None = None
    status: Literal["open", "confirmed", "resolved", "closed"] | None = None
    reporter_id: int | None = None
    assignee_id: int | None = None
    resolution: str | None = Field(default=None, max_length=8000)


class BugOut(BaseModel):
    id: int
    title: str
    project_id: int
    requirement_id: int | None = None
    task_id: int | None = None
    description: str
    steps: str
    environment: str
    severity: str
    priority: str
    status: str
    reporter: UserOut | None = None
    assignee: UserOut | None = None
    project: ProjectBrief | None = None
    requirement: EntityRef | None = None
    resolution: str = ""
    created_at: UTCDateTime
    updated_at: UTCDateTime
    resolved_at: UTCDateTime | None = None


class BugDetail(BugOut):
    comments: list[CommentOut] = Field(default_factory=list)


class BugStats(BaseModel):
    total: int = 0
    open: int = Field(default=0, description="未关闭（激活 + 已确认）数量")
    critical: int = Field(default=0, description="未关闭且严重程度为严重 / 致命的数量")
    resolved: int = Field(default=0, description="已解决待验证数量")
    closed: int = Field(default=0, description="已关闭数量")


class BugList(BaseModel):
    items: list[BugOut]
    total: int
    stats: BugStats = Field(default_factory=BugStats)


# ---------- 看板 / 搜索 / 元数据 ----------


class Briefing(BaseModel):
    title: str
    points: list[str]
    suggestion: str
    prompts: list[str] = Field(default_factory=list)


class MyTasks(BaseModel):
    todo: list[TaskOut] = Field(default_factory=list)
    doing: list[TaskOut] = Field(default_factory=list)
    done: list[TaskOut] = Field(default_factory=list)
    counts: dict[str, int] = Field(default_factory=dict)


class DashboardOut(BaseModel):
    user: UserOut
    date: date
    stats: dict[str, int]
    tasks: MyTasks
    bugs: list[BugOut]
    activities: list[ActivityOut]
    projects: list[ProjectOut]
    briefing: Briefing


class SearchEntity(BaseModel):
    type: Literal["project", "requirement", "task", "bug"]
    id: int
    title: str
    subtitle: str = ""
    status: str = ""
    url: str


class SearchOut(BaseModel):
    query: str
    items: list[SearchEntity]


class MetaOut(BaseModel):
    app_name: str
    current_user: UserOut
    users: list[UserOut]
    labels: dict[str, dict[str, str]]
    entity_labels: dict[str, str]
    enums: dict[str, list[str]]
    colors: list[str]
    audit_categories: dict[str, str] = Field(default_factory=dict)


# ---------- AI ----------


ReasoningEffort = Literal["", "none", "low", "medium", "high", "max"]


class AISettingsOut(BaseModel):
    base_url: str
    model: str
    reasoning_effort: ReasoningEffort
    api_key_masked: str
    has_api_key: bool
    key_source: Literal["settings", "env", "none"]
    mode: Literal["llm", "local"]
    provider_label: str


class AISettingsUpdate(BaseModel):
    base_url: str | None = Field(default=None, max_length=300)
    model: str | None = Field(default=None, max_length=120)
    reasoning_effort: ReasoningEffort | None = Field(default=None, description="思考强度：空字符串表示不指定，可选 none / low / medium / high / max")
    api_key: str | None = Field(default=None, max_length=300, description="新的 API Key；留空表示不修改")
    clear_api_key: bool = Field(default=False, description="设为 true 时清除已保存的 Key，回退到环境变量或本地模式")


class AIStatusOut(BaseModel):
    mode: Literal["llm", "local"]
    model: str
    provider: str
    label: str


class SessionCreate(BaseModel):
    title: str = Field(default="新对话", max_length=120)


class SessionUpdate(BaseModel):
    title: str = Field(min_length=1, max_length=120)


class SessionOut(BaseModel):
    id: int
    title: str
    created_at: UTCDateTime
    updated_at: UTCDateTime
    message_count: int = 0


class AIMessageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    session_id: int
    role: str
    content: str
    reasoning_content: str = ""
    tool_trace: list[dict[str, Any]] = Field(default_factory=list)
    status: str = "completed"
    created_at: UTCDateTime


class SessionDetail(SessionOut):
    messages: list[AIMessageOut] = Field(default_factory=list)


class ChatContext(BaseModel):
    entity_type: Literal["project", "requirement", "task", "bug"] | None = None
    entity_id: int | None = None


class ChatRequest(BaseModel):
    session_id: int | None = Field(default=None, description="会话 ID；为空时自动创建新会话")
    message: str = Field(min_length=1, max_length=8000)
    context: ChatContext | None = None


class RunStatusOut(BaseModel):
    run_id: str
    session_id: int
    status: Literal["running", "done", "cancelled", "error"]
    last_seq: int = 0


class RunCancelOut(BaseModel):
    ok: bool = True
    run_id: str
    status: str


class ApprovalDecisionRequest(BaseModel):
    session_id: int = Field(description="待审批动作所属的 AI 会话 ID")


class ApprovalResult(BaseModel):
    ok: bool
    status: Literal["success", "error", "cancelled"]
    summary: str = ""
    link: str | None = None


class TokenCreate(BaseModel):
    name: str = Field(min_length=1, max_length=80)


class TokenOut(BaseModel):
    id: int
    name: str
    prefix: str
    created_at: UTCDateTime
    last_used_at: UTCDateTime | None = None
    revoked: bool = False


class TokenCreated(TokenOut):
    token: str = Field(description="完整令牌，仅创建时返回一次，请妥善保存")


class AgentTaskOut(BaseModel):
    id: int
    title: str
    status: str
    priority: str
    project: ProjectBrief | None = None
    requirement: EntityRef | None = None
    requirement_description: str = ""
    requirement_acceptance_criteria: str = ""
    description: str
    acceptance_criteria: str
    estimate_hours: float = 0
    consumed_hours: float = 0
    due_date: date | None = None
    tags: list[str] = Field(default_factory=list)
    assignee: UserOut | None = None
    claim_url: str
    complete_url: str


class AgentTaskList(BaseModel):
    items: list[AgentTaskOut]
    total: int
    guide: str = "/api/agent/guide"


class AgentClaimRequest(BaseModel):
    agent_name: str = Field(default="AI 助手", max_length=80)


class AgentCompleteRequest(BaseModel):
    summary: str = Field(min_length=1, max_length=8000, description="完成说明：做了什么、产出是什么、如何验证")
    consumed_hours: float | None = Field(default=None, ge=0, le=999)
    status: Literal["done", "todo", "doing"] = Field(default="done", description="通常为 done；若执行受阻可设回 doing 或 todo")


class AgentCommentRequest(BaseModel):
    content: str = Field(min_length=1, max_length=4000)


class AgentActionResult(BaseModel):
    ok: bool = True
    message: str
    task: TaskOut | None = None


# ---------- 操作日志（仅管理员） ----------


class AuditLogOut(BaseModel):
    id: int
    created_at: UTCDateTime
    user_id: int | None = None
    user_name: str = ""
    category: str = "other"
    action: str
    detail: str = ""
    entity_type: str = ""
    entity_id: int = 0
    method: str = ""
    path: str = ""
    status_code: int = 0
    ip: str = ""
    request_id: str = ""


class AuditLogList(BaseModel):
    items: list[AuditLogOut]
    total: int
