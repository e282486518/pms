"""演示数据：首次启动时自动写入；`python -m app.seed --reset` 可重置数据库。"""

from __future__ import annotations

import sys
from datetime import datetime, timedelta

from sqlalchemy import func, select

from . import models
from .database import Base, SessionLocal, engine, init_db
from .utils import local_today, relative_day, utcnow


def _t(*, days: float = 0, hours: float = 0, minutes: float = 0) -> datetime:
    return utcnow() - timedelta(days=days, hours=hours, minutes=minutes)


def seed_database(db) -> None:
    now = utcnow()

    # ------------------------------------------------------------------ 成员
    # 预置成员（演示密码均为 123456，明文存储；林墨为管理员）
    users = {
        "me": models.User(name="林墨", phone="13800000001", password="123456", role="产品负责人", color="#1F5D4C", is_admin=True),
        "su": models.User(name="苏辰", phone="13800000002", password="123456", role="前端工程师", color="#B7622F"),
        "chen": models.User(name="陈屿", phone="13800000003", password="123456", role="后端工程师", color="#3E5C8A"),
        "tang": models.User(name="唐可", phone="13800000004", password="123456", role="测试与体验", color="#7A5A8F"),
        "ai": models.User(name="AI 助手", phone=None, password=None, role="自动化执行单元", color="#242821", is_ai=True),
    }
    db.add_all(users.values())
    db.flush()
    U = {k: v for k, v in users.items()}

    # ------------------------------------------------------------------ 项目
    projects: dict[str, models.Project] = {}

    def add_project(key: str, name: str, code: str, desc: str, color: str, status: str, owner: str, start: int, due: int, created_days: float, updated_h: float):
        p = models.Project(
            name=name,
            key=code,
            description=desc,
            color=color,
            status=status,
            owner_id=U[owner].id,
            start_date=relative_day(start),
            due_date=relative_day(due),
            created_at=_t(days=created_days),
            updated_at=_t(hours=updated_h),
        )
        db.add(p)
        projects[key] = p
        return p

    add_project("pms", "轻舟 PMS 2.0", "QZ", "面向小团队的一体化研发协作平台：把需求、任务、缺陷与 AI 助手放进同一条工作流，让计划与执行保持同步。", "#1F5D4C", "active", "me", -42, 28, 46, 2)
    add_project("portal", "客户门户小程序", "PORTAL", "让客户自助查看项目进度、在线提交反馈与验收交付物，减少项目群里的重复同步。", "#B7622F", "active", "su", -21, 35, 26, 5)
    add_project("insight", "数据看板重构", "INSIGHT", "重构经营数据看板，统一指标口径，让团队从同一份数据出发做决策。", "#3E5C8A", "planning", "me", 5, 60, 12, 8)
    add_project("web", "官网体验升级", "WEB", "品牌官网 3.0：更清晰的价值表达、更快的首屏加载与更顺滑的移动端阅读体验。", "#7A5A8F", "paused", "tang", -64, 12, 70, 20)
    add_project("research", "2026 秋季客户调研", "RESEARCH", "走访 8 家不同规模的客户团队，理解他们在需求协作与进度同步上的真实痛点。", "#9A7B2F", "done", "me", -78, -30, 82, 30 * 24)
    db.flush()
    P = projects

    # ------------------------------------------------------------------ 需求
    reqs: dict[str, models.Requirement] = {}

    def add_req(
        key: str,
        project: str,
        title: str,
        status: str,
        priority: str,
        category: str,
        assignee: str | None,
        creator: str,
        source: str,
        desc: str,
        ac: str,
        created_days: float,
        updated_h: float,
        age_h_for_visibility: bool = True,
    ):
        r = models.Requirement(
            project_id=P[project].id,
            title=title,
            status=status,
            priority=priority,
            category=category,
            assignee_id=U[assignee].id if assignee else None,
            creator_id=U[creator].id,
            source=source,
            description=desc.strip(),
            acceptance_criteria=ac.strip(),
            created_at=_t(days=created_days),
            updated_at=_t(hours=updated_h),
        )
        db.add(r)
        reqs[key] = r
        return r

    add_req(
        "r_ai", "pms", "AI 助手对话式管理工作流", "in_progress", "urgent", "feature", "me", "me", "内部规划",
        """
在 AI 助手中，通过一个对话框完成需求、任务、缺陷与项目的日常管理，降低在多个页面之间切换的成本。

**核心能力**
- 读取并汇总项目内的需求、任务与 BUG
- 通过工具调用直接创建、更新、完成任务
- 展示每次工具调用的执行结果与影响范围

**为什么现在做**
团队每天约有三分之一的时间花在「找信息、改状态、同步进展」上。把管理动作收敛到对话里，可以让每个人只描述意图，剩下的交给助手完成。
""",
        """
- 可以在对话中查询任意项目的需求、任务和 BUG
- 创建需求与任务后，列表无需手动刷新即可看到最新数据
- 工具调用过程以时间线展示，失败时明确提示原因
- 未配置模型 Key 时，本地模式仍可完成查询、创建与任务拆解
""",
        38, 3,
    )
    add_req(
        "r_board", "pms", "个人看板聚合我的待办与动态", "in_progress", "high", "improvement", "su", "me", "内部规划",
        """
把「我的任务」「我的 BUG」「最近动态」聚合到个人看板，打开系统就能知道今天该做什么、什么正在阻塞。

**首屏信息**
- 四个核心指标：待处理、进行中、今日到期、逾期
- 我的任务看板：待处理 / 进行中 / 已完成
- 今日工作简报：逾期、到期与进行中任务的摘要
""",
        """
- 首屏可直接看到我的待处理、进行中与已完成任务
- 逾期与今日到期的任务有明确的视觉区分
- 最近动态包含成员、AI 助手与外部 Agent 的操作记录
- 点击看板卡片可打开任务详情并更新状态
""",
        35, 10,
    )
    add_req(
        "r_clarify", "pms", "需求澄清向导：从模糊想法到可执行需求", "clarifying", "high", "feature", "me", "me", "用户访谈",
        """
用户提出需求时往往只有一句模糊的想法，缺少目标、用户场景与验收标准，导致开发阶段反复确认。

希望 AI 通过追问关键问题完成需求澄清，并沉淀为结构化的需求描述与验收标准。

**目前的想法**
输入一句模糊需求，助手先追问，再整理成结构化需求草稿，最后可以直接拆解为任务。但具体问哪些维度、问几轮、能否跳过，还没有定论。

**待澄清问题**
- 澄清需要覆盖哪些维度、最少问几个问题？
- 用户能否跳过问题直接生成草稿？
- 澄清完成后是否自动进入任务拆解？
""",
        """
- 针对一句模糊想法，AI 至少追问 3 个关键问题
- 澄清结果结构化输出：背景、目标、用户场景、范围、验收标准
- 支持跳过剩余问题并生成草稿需求
""",
        6, 5,
    )
    add_req(
        "r_drag", "pms", "任务看板支持拖拽与筛选", "in_progress", "medium", "improvement", "su", "me", "内部规划",
        """
任务看板需要支持按项目、负责人、优先级筛选，并可通过拖拽直接变更任务状态，减少进入详情页修改的步骤。

拖拽落点后先乐观更新界面，再调用接口确认；如果接口失败则回滚卡片位置并给出提示。
""",
        """
- 看板与列表视图可一键切换
- 支持按项目、负责人筛选，筛选结果与列计数一致
- 拖拽任务到其他列后状态立即更新，刷新后保持一致
- 接口失败时卡片回滚并提示
""",
        28, 22,
    )
    add_req(
        "r_agent", "pms", "开放 Agent API 供外部 AI 读取并完成任务", "in_progress", "high", "feature", "chen", "me", "内部规划",
        """
让外部 AI 编程助手可以通过标准 API 读取待办任务、认领任务、提交完成说明并推进状态。

**接口范围**
- 任务列表：含需求背景、完成标准、预估工时与项目信息
- 认领任务、完成任务、追加评论
- API 令牌管理与面向 Agent 的使用说明
""",
        """
- 使用 X-API-Key 可读取指派给 AI 的待办任务
- 认领后任务状态变为「进行中」，负责人更新为执行方
- 完成任务时写入完成说明、评论与动态
- 令牌撤销后 401 立即生效
""",
        24, 4,
    )
    add_req(
        "r_mobile", "pms", "移动端适配与响应式布局", "draft", "low", "improvement", "tang", "me", "客户反馈",
        """
当前界面在小屏设备上侧边栏与表格会被挤压，希望补齐移动端的基础适配，优先保证个人看板与任务列表可用。

**暂定范围**
- 侧边栏收起为抽屉
- 表格在窄屏下切换为卡片列表
- 看板列横向滚动

具体是否覆盖 BUG 与需求页面，待排期时再确认。
""",
        """
- 390px 宽度下个人看板与任务列表无横向滚动
- 侧边栏可收起并正常展开
- 主要操作按钮在触屏上可点击
""",
        4, 30,
    )
    add_req(
        "r_portal_progress", "portal", "客户自助查看项目进度", "in_progress", "high", "feature", "su", "me", "客户反馈",
        """
客户希望不经过项目群，就能看到当前项目的阶段、里程碑与近期更新。

**页面内容**
- 项目概览：当前阶段、整体进度
- 里程碑时间线：已完成、进行中、待开始
- 近期更新：由项目经理挑选后发布给客户
""",
        """
- 客户登录后可看到自己参与的项目
- 时间线按里程碑展示状态与日期
- 仅展示已发布的更新，内部动态不外泄
""",
        20, 9,
    )
    add_req(
        "r_portal_accept", "portal", "反馈与验收在线确认", "confirmed", "medium", "feature", "tang", "me", "客户反馈",
        """
将交付物验收从聊天记录搬到线上：项目经理提交交付物，客户逐项确认或退回，并留下可追溯的结论。

**关键规则**
- 支持部分验收与整体退回
- 退回时必须填写原因
- 超过 5 个工作日未处理自动提醒负责人
""",
        """
- 每次验收都有明确的提交人、处理人与时间
- 退回时必须填写原因，并通知项目负责人
- 验收记录可按项目导出
""",
        18, 26,
    )
    add_req(
        "r_portal_login", "portal", "微信小程序一键登录", "clarifying", "high", "feature", "chen", "me", "内部规划",
        """
客户门户以微信小程序为载体，需要支持微信授权登录，并兼容已有手机号账号的绑定。

**待确认**
- 同一个手机号同时存在于多个客户企业时如何选择企业？
- 未绑定手机号的微信用户是否允许先浏览公开进度？
- 是否需要支持切换账号？
""",
        """
- 微信授权后 3 秒内完成登录
- 已存在的手机号账号可完成绑定，数据不丢失
- 登录失败时有明确提示与重试入口
""",
        10, 18,
    )
    add_req(
        "r_metrics", "insight", "统一指标口径与数据字典", "clarifying", "high", "research", "me", "me", "内部规划",
        """
销售、运营与财务各自维护了一套报表，同一个指标名称在不同报表里的计算方式不一致，导致周会上经常对不上数。

希望先梳理核心指标，统一口径并沉淀为数据字典，作为后续看板开发的基础。

**需要确认**
- 第一批纳入统一口径的核心指标范围
- 口径冲突时由谁拍板
- 数据字典维护在哪里、多久更新一次
""",
        """
- 至少覆盖 8 个核心指标的统一定义
- 每个指标包含口径说明、计算公式、数据来源与负责人
- 冲突项有明确的评审结论与生效日期
""",
        9, 12,
    )
    add_req(
        "r_dashboard", "insight", "经营看板核心指标可视化", "confirmed", "medium", "feature", "su", "me", "内部规划",
        """
在指标口径统一后，为管理层提供一屏经营看板，支持按月切换与核心指标下钻。

**首批指标**
- 月度经常性收入、回款率、客户留存率
- 交付准时率、迭代吞吐、缺陷逃逸率
""",
        """
- 一屏展示首批 6 个核心指标，支持按月份切换
- 每个指标可查看计算口径与更新时间
- 页面在 1440px 与 1280px 下布局正常
""",
        8, 40,
    )
    add_req(
        "r_web_perf", "web", "首屏性能优化至 1.5 秒内", "confirmed", "high", "improvement", "su", "tang", "客户反馈",
        """
官网移动端首屏加载时间偏长，影响投放转化。目标是在 4G 网络模拟下，将首屏 LCP 从 3.2 秒优化到 1.5 秒以内。

**优化方向**
- 首屏图片改用 AVIF / WebP 并响应式加载
- 字体子集化与延迟加载
- 移除首屏未使用的脚本
""",
        """
- 4G 模拟环境下首屏 LCP ≤ 1.5 秒
- 首屏 CLS < 0.1
- 图片资源总体积下降 40% 以上
""",
        30, 48,
    )
    add_req(
        "r_research", "research", "客户协作痛点调研报告", "done", "medium", "research", "me", "me", "用户访谈",
        """
通过 8 场客户深访，总结小团队在需求协作、进度同步与验收环节的核心痛点，为 2027 年产品规划提供依据。

**主要发现**
- 需求确认过程散落在聊天记录，缺少可追溯结论
- 客户最关心「现在到哪一步了」，而不是完整任务列表
- 项目负责人大量时间花在手动同步进度
""",
        """
- 完成不少于 8 场深访并保留匿名记录
- 输出调研报告与 5 类核心痛点
- 形成 3 个可评估的产品机会
""",
        60, 30 * 24,
    )
    add_req(
        "r_release", "pms", "12 月迭代发布与回归", "confirmed", "medium", "other", "tang", "me", "内部规划",
        """
12 月迭代计划在月底发布，需完成核心流程回归、发布说明撰写与上线检查。

**发布范围**
- AI 助手对话式管理（Beta）
- 任务看板拖拽与筛选
- 个人看板与今日简报
""",
        """
- 需求 → 任务 → 完成 → 看板同步主链路回归通过
- 发布说明按新增 / 优化 / 修复整理完成
- 上线检查清单全部确认
""",
        7, 16,
    )
    db.flush()
    R = reqs

    # ------------------------------------------------------------------ 任务
    tasks: dict[str, models.Task] = {}

    def add_task(
        key: str,
        project: str,
        req: str | None,
        title: str,
        status: str,
        priority: str,
        assignee: str | None,
        due: int | None,
        est: float,
        consumed: float,
        desc: str = "",
        ac: str = "",
        tags: list[str] | None = None,
        created_h: float = 72,
        updated_h: float | None = None,
        completed_h: float | None = None,
        note: str = "",
        creator: str = "me",
    ):
        created_at = _t(hours=created_h)
        completed_at = _t(hours=completed_h) if status == "done" and completed_h is not None else None
        t = models.Task(
            project_id=P[project].id,
            requirement_id=R[req].id if req else None,
            title=title,
            description=desc.strip(),
            acceptance_criteria=ac.strip(),
            status=status,
            priority=priority,
            assignee_id=U[assignee].id if assignee else None,
            creator_id=U[creator].id,
            estimate_hours=est,
            consumed_hours=consumed,
            due_date=relative_day(due) if due is not None else None,
            tags=tags or [],
            completion_note=note.strip(),
            created_at=created_at,
            updated_at=_t(hours=updated_h) if updated_h is not None else (completed_at or created_at),
            completed_at=completed_at,
        )
        db.add(t)
        tasks[key] = t
        return t

    # 项目 1：轻舟 PMS
    add_task("t_drag", "pms", "r_drag", "实现任务看板拖拽排序", "doing", "high", "su", 1, 6, 3,
             desc="支持在看板列之间拖拽任务卡片，落点后即时更新状态与计数，并处理接口失败时的回滚。",
             ac="- 拖拽到新列后状态即时更新\n- 列计数与筛选结果同步\n- 请求失败时卡片回滚并提示",
             tags=["前端", "交互"], created_h=52, updated_h=21)
    add_task("t_filter", "pms", "r_drag", "完成任务看板筛选与视图切换", "done", "medium", "su", -3, 5, 5,
             desc="实现任务看板与列表视图切换，以及按项目、负责人、优先级的组合筛选。",
             ac="- 看板 / 列表视图一键切换\n- 多条件筛选结果正确\n- 筛选后列计数同步更新",
             tags=["前端"], created_h=120, updated_h=30, completed_h=30, note="筛选与视图切换已完成，列计数取筛选后的任务集合。")
    add_task("t_boardfe", "pms", "r_board", "实现个人看板前端布局", "done", "high", "su", -1, 6, 7,
             desc="实现个人看板的四指标栏、我的任务三列看板与右侧每日简报卡片。",
             ac="- 首屏信息层级与设计稿一致\n- 1440px 与 1280px 下布局不溢出\n- 卡片可点击进入任务详情",
             tags=["前端", "看板"], created_h=96, updated_h=20, completed_h=20, note="布局已完成，补充了逾期与今日到期的视觉区分。")
    add_task("t_boardapi", "pms", "r_board", "个人看板聚合接口与今日简报", "doing", "high", "chen", 0, 5, 2.5,
             desc="提供个人看板聚合接口，一次返回统计、我的任务、相关 BUG、最近活动与规则化今日简报。",
             ac="- 单个接口返回全部看板数据\n- 简报内容随任务到期与逾期情况变化\n- 响应时间小于 300ms",
             tags=["后端"], created_h=60, updated_h=8)
    add_task("t_agentapi", "pms", "r_agent", "实现 Agent API 任务认领/完成接口", "doing", "urgent", "chen", 0, 6, 4,
             desc="实现外部 Agent 使用的任务读取、认领与完成接口，校验 X-API-Key 令牌，并写入活动与评论。",
             ac="- GET /api/agent/tasks 支持按状态与负责人过滤\n- POST claim 后状态变为进行中且负责人更新\n- POST complete 写入完成说明、评论与动态",
             tags=["后端", "AI"], created_h=44, updated_h=2)
    add_task("t_restdoc", "pms", "r_agent", "开放 REST API 与 OpenAPI 文档", "done", "high", "chen", -4, 4, 4,
             desc="为项目、需求、任务、BUG 提供完整 REST API，并开放 OpenAPI 文档供 AI 与开发者读取。",
             ac="- 所有模块具备增删改查接口\n- /openapi.json 可正常访问\n- 错误响应包含可读的中文说明",
             tags=["后端"], created_h=140, updated_h=50, completed_h=50, note="REST API 与 OpenAPI 文档已上线，覆盖全部核心实体。")
    add_task("t_agentdoc", "pms", "r_agent", "补充 Agent API 调用示例与说明", "todo", "medium", "ai", 3, 2, 0,
             desc="根据 /api/agent/guide 的内容，整理一份面向外部 AI 编程助手的调用示例，覆盖读取任务、认领与完成三个步骤。",
             ac="- 给出可复制的 curl 示例，覆盖列表、认领、完成\n- 说明 X-API-Key 的请求头位置\n- 注明完成任务后会写入哪些字段与动态",
             tags=["文档", "AI"], created_h=26, updated_h=12)
    add_task("t_ai_cases", "pms", "r_ai", "为「AI 助手对话式管理工作流」补充验收用例清单", "todo", "medium", "ai", 1, 1.5, 0,
             desc="依据需求描述与验收标准，为 AI 助手对话式工作流补充可执行的验收用例清单，覆盖查询、创建、拆解与失败提示。",
             ac="- 至少 8 条用例，以 checklist 输出\n- 覆盖正常流程、异常输入与未配置 Key 的本地模式\n- 每条用例包含前置条件与预期结果",
             tags=["测试", "AI"], created_h=20, updated_h=10)
    add_task("t_ai_proto", "pms", "r_ai", "梳理 AI 助手工具调用协议", "done", "high", "chen", -5, 3, 3,
             desc="定义 AI 助手工具调用的请求、流式事件与错误约定，前后端按同一协议联调。",
             ac="- 明确 tool_start / tool_result / delta 事件结构\n- 工具失败时返回可读错误\n- 前端可按协议渲染时间线",
             tags=["AI", "后端"], created_h=150, updated_h=70, completed_h=70, note="协议已定稿，事件分为 session / tool_start / tool_result / delta / done / error。")
    add_task("t_ai_timeline", "pms", "r_ai", "验收 AI 助手工具调用时间线", "doing", "high", "me", 0, 1.5, 0.5,
             desc="逐项验证 AI 助手在对话中执行工具调用时的时间线展示：成功、失败与多条调用场景。",
             ac="- 工具调用开始 / 结束状态清晰\n- 失败时显示可读的错误原因\n- 刷新页面后仍可查看历史调用记录",
             tags=["验收", "AI"], created_h=22, updated_h=6)
    add_task("t_clarify_review", "pms", "r_clarify", "评审需求 #3 的澄清问题清单", "doing", "high", "me", 0, 2, 0.5,
             desc="评审「需求澄清向导」的候选问题，确定首轮必问维度与追问策略。",
             ac="- 输出首轮必问的 3-5 个问题\n- 标明可跳过的问题\n- 与团队对齐后同步到需求描述",
             tags=["需求", "评审"], created_h=30, updated_h=5)
    add_task("t_clarify_lib", "pms", "r_clarify", "输出需求澄清问题库 v1", "todo", "medium", "me", 2, 2, 0,
             desc="整理目标、用户场景、范围边界、验收标准四类问题，形成可复用的澄清问题库。",
             ac="- 每类至少 4 个问题\n- 问题措辞不带诱导性\n- 标注适用场景",
             tags=["需求"], created_h=18, updated_h=18)
    add_task("t_clarify_qa", "pms", "r_clarify", "回归验证 AI 澄清对话流程", "todo", "high", "tang", 3, 3, 0,
             desc="对需求澄清向导执行端到端回归，覆盖多轮追问、跳过与取消等分支。",
             ac="- 覆盖 3 轮以上追问\n- 覆盖跳过与取消\n- 澄清结果可生成需求草稿",
             tags=["测试"], created_h=16, updated_h=16)
    add_task("t_regression", "pms", "r_release", "回归测试 12 月迭代核心流程", "todo", "high", "tang", 4, 4, 0,
             desc="对 12 月迭代的需求、任务、BUG 与 AI 助手主流程执行回归验证。",
             ac="- 覆盖需求 → 任务 → 完成 → 看板同步主链路\n- 回归发现的缺陷全部登记 BUG\n- 输出回归结论与遗留风险",
             tags=["测试", "回归"], created_h=40, updated_h=14)
    add_task("t_release_notes", "pms", "r_release", "生成 12 月迭代发布说明初稿", "todo", "medium", "ai", 0, 1, 0,
             desc="基于本次迭代已完成的功能与已修复的缺陷，生成面向客户的 12 月迭代发布说明初稿。",
             ac="- 按「新增 / 优化 / 修复」三段组织\n- 每条说明不超过 40 字，避免内部术语\n- 末尾列出 3 个重点修复的缺陷编号",
             tags=["文档", "AI"], created_h=12, updated_h=3)
    add_task("t_nov_notes", "pms", "r_release", "整理 11 月迭代发布说明", "done", "medium", "ai", -28, 1, 0.8,
             desc="汇总 11 月迭代的新增功能、体验优化与缺陷修复，输出面向客户的发布说明。",
             ac="- 按新增 / 优化 / 修复三段输出\n- 每条不超过 40 字\n- 输出后同步到发布文档",
             tags=["文档", "AI"], created_h=24 * 29, updated_h=24 * 28, completed_h=24 * 28, note="已按新增 / 优化 / 修复输出 11 月发布说明，共 14 条。")
    add_task("t_board_empty", "pms", "r_board", "个人看板空状态与加载态打磨", "todo", "low", "su", 5, 2, 0,
             desc="为个人看板补充骨架屏、空状态文案与弱网加载提示。",
             ac="- 首次加载展示骨架屏\n- 无任务时展示引导操作\n- 接口失败时可重试",
             tags=["前端", "体验"], created_h=28, updated_h=28)
    add_task("t_bug_perm", "pms", None, "回复客户成功团队关于权限的咨询", "todo", "low", "me", 2, 0.5, 0,
             desc="客户成功团队咨询客户门户中「仅查看」角色能否导出验收记录，整理结论后回复。",
             ac="- 明确角色权限矩阵\n- 在项目群同步结论",
             tags=["协作"], created_h=10, updated_h=10)
    add_task("t_drag_accept", "pms", "r_drag", "验收任务看板拖拽交互", "todo", "high", "me", -1, 1, 0,
             desc="对任务看板拖拽交互做一轮验收，重点检查跨列拖拽、计数刷新与失败回滚。",
             ac="- 三种拖拽场景均符合预期\n- 弱网下失败回滚有提示",
             tags=["验收", "前端"], created_h=48, updated_h=48)
    # 项目 2：客户门户
    add_task("t_accept_edge", "portal", "r_portal_accept", "确认客户门户验收流程的边界场景", "todo", "medium", "me", 0, 1.5, 0,
             desc="与客户成功团队确认验收流程中的退回、部分验收与超时自动确认规则。",
             ac="- 明确退回后是否允许修改交付物\n- 明确部分验收的结算与状态流转\n- 结论记录在需求评论中",
             tags=["需求"], created_h=28, updated_h=9)
    add_task("t_portal_fe", "portal", "r_portal_progress", "开发客户门户项目进度页", "doing", "high", "su", 4, 16, 6,
             desc="实现客户视角的项目进度页，包含项目概览、里程碑时间线与已发布的近期更新。",
             ac="- 客户只能看到自己参与的项目\n- 里程碑按时间线展示\n- 未发布的内部动态不展示",
             tags=["前端", "小程序"], created_h=110, updated_h=11)
    add_task("t_portal_api", "portal", "r_portal_progress", "设计客户门户进度接口", "done", "high", "chen", -2, 4, 4,
             desc="设计并实现客户门户进度聚合接口，按客户可见范围过滤数据。",
             ac="- 接口按客户 ID 隔离数据\n- 只返回已发布更新\n- 接口文档补充到 OpenAPI",
             tags=["后端"], created_h=130, updated_h=45, completed_h=45, note="进度聚合接口已完成，按客户可见范围过滤。")
    add_task("t_portal_login", "portal", "r_portal_login", "对齐微信小程序登录与账号绑定方案", "todo", "high", "chen", 2, 3, 0,
             desc="和产品、客户端对齐微信授权登录、手机号绑定与多企业账号选择的方案。",
             ac="- 输出登录与绑定流程图\n- 明确多企业账号的选择规则\n- 评审通过后拆解开发任务",
             tags=["后端", "小程序"], created_h=36, updated_h=36)
    add_task("t_portal_test", "portal", "r_portal_accept", "编写反馈验收流程测试用例", "doing", "medium", "tang", 2, 4, 1.5,
             desc="编写反馈与验收流程的测试用例，覆盖部分验收、退回、超时提醒等分支。",
             ac="- 覆盖 6 类主流程与异常分支\n- 用例可直接在测试环境执行",
             tags=["测试"], created_h=70, updated_h=17)
    add_task("t_portal_ia", "portal", "r_portal_progress", "输出客户门户信息架构图", "done", "medium", "tang", -3, 3, 3,
             desc="梳理客户门户的页面结构与导航层级，输出信息架构图。",
             ac="- 覆盖项目列表、进度页、验收页与反馈入口\n- 与产品、前端评审通过",
             tags=["设计"], created_h=160, updated_h=80, completed_h=80, note="信息架构图已评审通过，共 4 个一级页面。")
    add_task("t_portal_feedback", "portal", None, "整理上周客户反馈周报", "done", "low", "ai", -1, 1, 0.8,
             desc="汇总上周来自客户群、工单与访谈的反馈，去重后归类为体验问题、缺陷与需求候选。",
             ac="- 每条反馈注明来源与客户\n- 按缺陷 / 体验问题 / 需求候选三类归档\n- 输出不超过 10 条要点",
             tags=["文档", "AI"], created_h=36, updated_h=26, completed_h=26, note="已归类 23 条反馈，提炼 4 个需求候选，其中 2 条已同步到需求池。")
    # 项目 3：数据看板
    add_task("t_metric_conflict", "insight", "r_metrics", "整理指标口径冲突清单", "todo", "high", "me", 1, 2, 0,
             desc="比对销售、运营与财务三份报表中同名指标的口径差异，列出需要拍板的冲突项。",
             ac="- 至少覆盖 8 个核心指标\n- 每项标明冲突来源与建议口径",
             tags=["数据", "需求"], created_h=50, updated_h=12)
    add_task("t_metric_review", "insight", "r_metrics", "评审数据看板指标口径草案", "todo", "high", "me", -1, 2, 0,
             desc="组织产品、运营与财务评审指标口径草案，记录结论与待定项。",
             ac="- 输出评审纪要与最终口径表\n- 待定项指定负责人与截止时间",
             tags=["评审", "数据"], created_h=46, updated_h=46)
    add_task("t_metric_db", "insight", "r_metrics", "统一指标字典数据表结构", "todo", "medium", "chen", 6, 4, 0,
             desc="设计指标字典的数据表结构，支持口径说明、公式、数据来源与版本记录。",
             ac="- 表结构支持指标版本与负责人\n- 与看板查询接口兼容",
             tags=["后端", "数据"], created_h=42, updated_h=42)
    add_task("t_dashboard_card", "insight", "r_dashboard", "实现经营看板核心指标卡片", "todo", "medium", "su", 8, 5, 0,
             desc="实现经营看板的首批核心指标卡片，支持按月切换与口径说明浮层。",
             ac="- 展示首批 6 个核心指标\n- 支持按月切换\n- 每个指标可查看计算口径",
             tags=["前端", "数据"], created_h=38, updated_h=38)
    add_task("t_roadmap", "insight", None, "确认 Q1 路线图与项目排期", "doing", "medium", "me", 4, 2, 0.8,
             desc="结合 12 月迭代进展与客户反馈，确认 2027 年第一季度的项目优先级与关键里程碑。",
             ac="- 输出 Q1 路线图一页纸\n- 每个项目明确负责人、开始与截止日期",
             tags=["规划"], created_h=34, updated_h=7)
    # 项目 4：官网
    add_task("t_web_img", "web", "r_web_perf", "优化官网首屏图片加载", "todo", "high", "su", 3, 4, 0,
             desc="通过 AVIF / WebP 响应式图片与关键图片预加载，将首屏 LCP 压到 1.5 秒内。",
             ac="- 首屏 LCP ≤ 1.5 秒（4G 模拟）\n- CLS 无明显抖动\n- 图片总体积下降 40%",
             tags=["前端", "性能"], created_h=56, updated_h=56)
    # 项目 5：调研
    add_task("t_research_report", "research", "r_research", "撰写客户协作痛点调研报告", "done", "medium", "me", -31, 6, 5.5,
             desc="整合 8 场客户深访记录，输出调研报告并提炼核心痛点与产品机会。",
             ac="- 输出完整调研报告\n- 提炼 5 类核心痛点\n- 形成 3 个产品机会",
             tags=["调研"], created_h=24 * 45, updated_h=24 * 31, completed_h=24 * 31, note="输出 18 页调研报告，提炼 5 类核心痛点与 3 个产品机会。")
    add_task("t_research_interview", "research", "r_research", "邀约并完成 8 场客户深访", "done", "medium", "tang", -45, 8, 8,
             desc="邀约 8 家不同规模客户团队完成深访，覆盖项目负责人、执行成员与客户方对接人。",
             ac="- 完成 8 场深访并记录\n- 每场输出访谈纪要",
             tags=["调研"], created_h=24 * 60, updated_h=24 * 44, completed_h=24 * 44, note="8 场深访全部完成，纪要已归档。")
    # 林墨其他已完成项
    add_task("t_board_ia", "pms", "r_board", "完成个人看板信息架构评审", "done", "high", "me", -2, 1, 1,
             desc="评审个人看板的模块优先级与信息密度，确认首屏只保留四个核心指标。",
             ac="- 确认首屏信息层级\n- 记录待补充的指标",
             tags=["评审"], created_h=70, updated_h=40, completed_h=40, note="信息架构已确认：四指标栏 + 我的任务看板 + 每日简报 + 最近动态。")
    add_task("t_portal_schedule", "portal", None, "确认客户门户项目排期", "done", "medium", "me", -6, 1, 1,
             desc="与前端、后端和设计确认客户门户的里程碑排期与上线时间。",
             ac="- 三方确认排期\n- 里程碑同步到项目信息",
             tags=["规划"], created_h=24 * 8, updated_h=24 * 6, completed_h=24 * 6, note="排期已确认：进度页先上线，登录与验收在下一里程碑。")
    add_task("t_patch", "pms", None, "发布 v1.9.2 补丁版本", "done", "high", "me", -3, 1, 1.5,
             desc="汇总两项线上修复，完成 v1.9.2 补丁版本发布与线上验证。",
             ac="- 发布说明已同步客户群\n- 线上冒烟通过",
             tags=["发布"], created_h=24 * 4, updated_h=24 * 3, completed_h=24 * 3, note="已完成 v1.9.2 发布，线上冒烟通过。")
    db.flush()
    T = tasks

    # ------------------------------------------------------------------ BUG
    bugs: dict[str, models.Bug] = {}

    def add_bug(
        key: str,
        project: str,
        req: str | None,
        title: str,
        severity: str,
        priority: str,
        status: str,
        reporter: str,
        assignee: str | None,
        desc: str,
        steps: str,
        env: str,
        created_h: float,
        resolution: str = "",
        resolved_h: float | None = None,
        closed_h: float | None = None,
    ):
        created_at = _t(hours=created_h)
        resolved_at = _t(hours=resolved_h) if resolved_h is not None else None
        if status == "closed" and closed_h is not None:
            updated_at = _t(hours=closed_h)
        elif resolved_at is not None:
            updated_at = resolved_at
        else:
            updated_at = created_at
        b = models.Bug(
            project_id=P[project].id,
            requirement_id=R[req].id if req else None,
            title=title,
            description=desc.strip(),
            steps=steps.strip(),
            environment=env,
            severity=severity,
            priority=priority,
            status=status,
            reporter_id=U[reporter].id,
            assignee_id=U[assignee].id if assignee else None,
            resolution=resolution.strip(),
            created_at=created_at,
            updated_at=updated_at,
            resolved_at=resolved_at,
        )
        db.add(b)
        bugs[key] = b
        return b

    add_bug("b_dup", "pms", "r_ai", "AI 对话在工具调用后偶发重复输出", "critical", "urgent", "open", "tang", "chen",
            "工具调用完成后，最终回复被重复追加一遍，刷新会话后内容正常。",
            "1. 打开 AI 助手并新建对话\n2. 发送「读取我的任务」\n3. 等待工具调用完成\n4. 观察助手回复出现两次相同总结",
            "Chrome 131 / Windows 11 / v2.0.0-beta.3", 2)
    add_bug("b_count", "pms", "r_drag", "任务看板拖拽到「已完成」后列计数未刷新", "major", "high", "confirmed", "me", "su",
            "将任务从「进行中」拖到「已完成」后，卡片移动成功，但已完成列头部的计数仍显示旧值。",
            "1. 进入任务看板并切换到「进行中」列\n2. 将任意任务拖到「已完成」列\n3. 观察已完成列头部计数",
            "Chrome 131 / v2.0.0-beta.3", 24)
    add_bug("b_overdue", "pms", "r_board", "个人看板逾期任务缺少醒目标记", "minor", "medium", "open", "su", "me",
            "逾期任务与普通任务的视觉差异不明显，只靠日期颜色区分，容易漏看。",
            "1. 进入个人看板\n2. 观察截止日期早于今天的任务卡片",
            "1440px 桌面端 / v2.0.0-beta.3", 50)
    add_bug("b_safari", "portal", "r_portal_progress", "客户门户进度页在 Safari 下时间线错位", "major", "medium", "resolved", "tang", "su",
            "Safari 中里程碑时间线的节点与文字错位，横向出现滚动条。",
            "1. 使用 Safari 打开客户门户项目进度页\n2. 查看里程碑时间线区域",
            "Safari 18 / macOS 15", 96,
            resolution="为时间线容器补充 min-width: 0，并移除导致溢出的固定宽度；已在 Safari 18 验证通过。", resolved_h=24)
    add_bug("b_token", "pms", "r_agent", "Agent API 令牌撤销后仍可调用任务列表", "blocker", "urgent", "open", "me", "chen",
            "撤销令牌后，旧令牌在短时间内仍能读取任务列表，存在越权风险。",
            "1. 创建 API 令牌\n2. 调用 GET /api/agent/tasks 确认返回 200\n3. 撤销该令牌后立即重放同一请求\n4. 实际返回 200（预期 401）",
            "API / v2.0.0-beta.3", 5)
    add_bug("b_paging", "pms", None, "需求列表筛选后分页重置异常", "minor", "low", "closed", "tang", "su",
            "在第二页切换筛选条件后，列表停留在第二页导致显示为空。",
            "1. 进入需求列表并翻到第二页\n2. 切换任意筛选项\n3. 页面显示为空",
            "Chrome 131 / v1.9.1", 24 * 7,
            resolution="筛选条件变化时将 offset 重置为 0，并补充了对应单元测试。", resolved_h=24 * 6, closed_h=24 * 5)
    add_bug("b_login", "portal", "r_portal_login", "小程序登录偶发 401 且无重试提示", "major", "high", "open", "tang", "chen",
            "微信授权后偶发返回 401，界面停在加载态，没有重试入口。",
            "1. 清除小程序缓存后重新进入\n2. 点击微信一键登录\n3. 偶发停留在加载态，控制台返回 401",
            "微信开发者工具 1.06 / iOS 18", 46)
    add_bug("b_web_wrap", "web", "r_web_perf", "官网移动端首屏标题换行不自然", "minor", "low", "open", "tang", "su",
            "在 iPhone 15 宽度下，首屏主标题在「增长」二字中间断开换行。",
            "1. 使用 iPhone 15 模拟器打开官网首页\n2. 观察首屏主标题换行",
            "iPhone 15 / Safari 18", 70)
    add_bug("b_drawer", "pms", None, "任务详情抽屉在 1280px 下底部操作按钮被截断", "minor", "medium", "resolved", "tang", "su",
            "在 1280×720 分辨率下打开任务详情，抽屉底部的「标记完成」按钮超出视口，无法点击。",
            "1. 将浏览器窗口调整为 1280×720\n2. 在任务列表打开任意任务详情\n3. 滚动到抽屉底部观察操作区",
            "Chrome 131 / 1280×720 / v2.0.0-beta.2", 120,
            resolution="将抽屉高度调整为 calc(100vh - 32px)，内容区独立滚动，操作区固定在底部；已在 1280×720 下验证。", resolved_h=20)
    add_bug("b_quick", "pms", "r_ai", "AI 助手快捷指令连续点击会重复发送", "minor", "low", "closed", "tang", "su",
            "在网络较慢时连续点击快捷指令，同一句话会被发送两次，产生两条用户消息。",
            "1. 打开 AI 助手\n2. 模拟慢速网络\n3. 快速连续点击同一个快捷指令",
            "Chrome 131 / v2.0.0-beta.2", 24 * 6,
            resolution="发送中禁用快捷指令与发送按钮，并在请求层对 500ms 内的重复消息去重。", resolved_h=24 * 5, closed_h=24 * 4)
    db.flush()
    B = bugs

    # ------------------------------------------------------------------ 评论
    def add_comment(entity_type: str, entity, user: str, content: str, hours_ago: float):
        c = models.Comment(
            entity_type=entity_type,
            entity_id=entity.id,
            user_id=U[user].id,
            content=content.strip(),
            created_at=_t(hours=hours_ago),
        )
        db.add(c)
        return c

    add_comment("requirement", R["r_ai"], "chen", "工具协议已和前端对齐，时间线事件分为 tool_start / tool_result 两类。", 10)
    add_comment("requirement", R["r_ai"], "me", "验收时重点看失败场景的提示是否可读。", 6)
    add_comment("requirement", R["r_clarify"], "me", "访谈里三位用户都提到不知道需求还要写验收标准，这可以作为澄清向导的切入点。", 26)
    add_comment("requirement", R["r_clarify"], "tang", "建议首轮不超过 4 个问题，避免像填问卷。", 20)
    add_comment("requirement", R["r_agent"], "chen", "Agent API 的令牌使用 X-API-Key 请求头，撤销后应立即失效，正在排查缓存。", 9)
    add_comment("requirement", R["r_board"], "su", "首屏四个指标已经对齐，进行中的任务卡片放在右侧简报下方。", 28)
    add_comment("requirement", R["r_metrics"], "me", "财务口径和运营口径的「回款率」差异最大，建议第一批评审先对齐这个指标。", 14)
    add_comment("task", T["t_agentapi"], "me", "完成后把调用示例同步到 AI 助手的 API 接入页。", 12)
    add_comment("task", T["t_drag"], "su", "乐观更新已加，等接口联调后补失败回滚的提示样式。", 18)
    add_comment("bug", B["b_token"], "chen", "正在排查令牌缓存，今晚给出修复。", 3)
    add_comment("bug", B["b_dup"], "chen", "已在本地复现，定位为工具调用结束后重复派发 done 事件导致。", 1.5)
    add_comment("bug", B["b_count"], "su", "确认是列计数取了未筛选的缓存，修复后会补回归用例。", 20)
    db.flush()

    # ------------------------------------------------------------------ 动态
    def add_activity(entity_type: str, entity_id: int, project_id: int | None, actor: str | None, action: str, detail: str, created_at: datetime):
        db.add(
            models.Activity(
                entity_type=entity_type,
                entity_id=entity_id,
                project_id=project_id,
                actor_id=U[actor].id if actor else None,
                action=action,
                detail=detail[:300],
                created_at=created_at,
            )
        )

    # 实体创建动态（设置在较早时间，保证首页最新动态是近期协作事件）
    for p in P.values():
        add_activity("project", p.id, p.id, None, "创建了项目", f"「{p.name}」", p.created_at)
    for r in R.values():
        add_activity("requirement", r.id, r.project_id, None, "创建了需求", f"「{r.title}」", r.created_at)
    for t in T.values():
        actor_key = next((k for k, u in U.items() if u.id == t.creator_id), None)
        add_activity("task", t.id, t.project_id, actor_key, "创建了任务", f"「{t.title}」", t.created_at)
        if t.status == "done" and t.completed_at:
            add_activity("task", t.id, t.project_id, "ai" if t.assignee_id == U["ai"].id else actor_key, "完成了任务", f"「{t.title}」", t.completed_at)
    for b in B.values():
        reporter_key = next((k for k, u in U.items() if u.id == b.reporter_id), None)
        add_activity("bug", b.id, b.project_id, reporter_key, "提交了 BUG", f"「{b.title}」", b.created_at)
        if b.resolved_at:
            add_activity("bug", b.id, b.project_id, "su", "解决了 BUG", f"「{b.title}」", b.resolved_at)

    # 近期协作动态
    add_activity("bug", B["b_dup"].id, P["pms"].id, "tang", "提交了 BUG", f"「{B['b_dup'].title}」· 严重程度：严重", _t(hours=2))
    add_activity("bug", B["b_dup"].id, P["pms"].id, "chen", "评论了 BUG", "「AI 对话在工具调用后偶发重复输出」：已在本地复现，定位为重复派发 done 事件导致。", _t(minutes=45))
    add_activity("bug", B["b_token"].id, P["pms"].id, "chen", "评论了 BUG", "「Agent API 令牌撤销后仍可调用任务列表」：正在排查令牌缓存，今晚给出修复。", _t(hours=3))
    add_activity("task", T["t_boardfe"].id, P["pms"].id, "su", "完成了任务", f"「{T['t_boardfe'].title}」", _t(hours=20))
    add_activity("task", T["t_drag"].id, P["pms"].id, "su", "更新了任务", f"「{T['t_drag'].title}」· 状态：待处理 → 进行中", _t(hours=21))
    add_activity("task", T["t_ai_timeline"].id, P["pms"].id, "me", "认领了任务", f"「{T['t_ai_timeline'].title}」", _t(hours=22))
    add_activity("task", T["t_portal_feedback"].id, P["portal"].id, "ai", "完成了任务", f"「{T['t_portal_feedback'].title}」", _t(hours=26))
    add_activity("task", T["t_filter"].id, P["pms"].id, "su", "完成了任务", f"「{T['t_filter'].title}」", _t(hours=30))
    add_activity("requirement", R["r_board"].id, P["pms"].id, "su", "评论了需求", "「个人看板聚合我的待办与动态」：首屏四个指标已经对齐。", _t(hours=28))
    add_activity("task", T["t_board_ia"].id, P["pms"].id, "me", "完成了任务", f"「{T['t_board_ia'].title}」", _t(hours=40))
    add_activity("task", T["t_ai_proto"].id, P["pms"].id, "chen", "完成了任务", f"「{T['t_ai_proto'].title}」", _t(hours=70))
    add_activity("requirement", R["r_agent"].id, P["pms"].id, "me", "更新了需求", f"「{R['r_agent'].title}」· 补充验收标准", _t(hours=32))
    add_activity("task", T["t_patch"].id, P["pms"].id, "me", "完成了任务", f"「{T['t_patch'].title}」", _t(hours=72))
    db.commit()


def seed_if_empty() -> bool:
    with SessionLocal() as db:
        count = db.scalar(select(func.count(models.User.id))) or 0
        if count > 0:
            return False
        seed_database(db)
        return True


def reset_and_seed() -> None:
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    with SessionLocal() as db:
        seed_database(db)


if __name__ == "__main__":
    init_db()
    if "--reset" in sys.argv:
        reset_and_seed()
        print("数据库已重置并写入演示数据。")
    else:
        created = seed_if_empty()
        print("已写入演示数据。" if created else "数据库已有数据，跳过。")
