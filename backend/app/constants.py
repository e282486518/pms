"""站点枚举与中文标签。机器可读的完整定义见 GET /api/meta。"""

PRIORITIES = ["urgent", "high", "medium", "low"]
# 思考强度（reasoning_effort）：空字符串表示不指定，由模型自行决定
REASONING_EFFORTS = ["", "none", "low", "medium", "high", "max"]
REQUIREMENT_STATUSES = ["draft", "clarifying", "confirmed", "in_progress", "done", "closed"]
REQUIREMENT_CATEGORIES = ["feature", "improvement", "research", "other"]
TASK_STATUSES = ["todo", "doing", "done", "cancelled"]
BUG_STATUSES = ["open", "confirmed", "resolved", "closed"]
BUG_SEVERITIES = ["blocker", "critical", "major", "minor"]
PROJECT_STATUSES = ["planning", "active", "paused", "done"]
PROJECT_COLORS = ["#1F5D4C", "#B7622F", "#3E5C8A", "#7A5A8F", "#9A7B2F", "#A24857", "#2E6E78"]

LABELS: dict[str, dict[str, str]] = {
    "priority": {"urgent": "紧急", "high": "高", "medium": "中", "low": "低"},
    "requirement_status": {
        "draft": "草稿",
        "clarifying": "澄清中",
        "confirmed": "已确认",
        "in_progress": "进行中",
        "done": "已完成",
        "closed": "已关闭",
    },
    "requirement_category": {
        "feature": "新功能",
        "improvement": "体验优化",
        "research": "调研",
        "other": "其他",
    },
    "task_status": {"todo": "待处理", "doing": "进行中", "done": "已完成", "cancelled": "已取消"},
    "bug_status": {"open": "激活", "confirmed": "已确认", "resolved": "已解决", "closed": "已关闭"},
    "bug_severity": {"blocker": "致命", "critical": "严重", "major": "一般", "minor": "轻微"},
    "project_status": {"planning": "规划中", "active": "进行中", "paused": "已暂停", "done": "已完成"},
}

ENTITY_LABELS = {
    "project": "项目",
    "requirement": "需求",
    "task": "任务",
    "bug": "BUG",
}

# 操作日志分类（管理员审计页筛选用）
AUDIT_CATEGORIES: dict[str, str] = {
    "auth": "登录与账号",
    "user": "成员管理",
    "project": "项目",
    "requirement": "需求",
    "task": "任务",
    "bug": "BUG",
    "comment": "评论",
    "ai": "AI 助手",
    "token": "API 令牌",
    "upload": "上传",
    "attachment": "附件",
    "agent": "外部 Agent",
    "other": "其他",
}
