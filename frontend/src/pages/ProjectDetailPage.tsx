import { useCallback, useEffect, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import {
  ArrowLeft,
  ArrowRight,
  BookOpen,
  Bug as BugIcon,
  CalendarDays,
  CheckCircle2,
  Clock3,
  FolderKanban,
  Info as InfoIcon,
  ListChecks,
  Pencil,
  Plus,
  Sparkles,
  SquareCheckBig,
  Trash2,
  TrendingUp,
  Users,
} from "lucide-react";
import { Button } from "@openuidev/react-ui/Button";
import { api } from "../lib/api";
import { errorMessage, useApp } from "../lib/store";
import { useServerPagedList } from "../lib/hooks";
import { dueInfo, fmtDate, fmtDateTime, fmtRange, labelOf, parseChecklist, priorityColor, timeAgo } from "../lib/format";
import type { Activity, Bug, Comment, ListResponse, Project, Requirement, Task } from "../lib/types";
import { Avatar, EmptyState, ErrorBlock, PageLoading, Pager, PriorityLabel, ProjectTag, StatusPill } from "../components/ui";
import { Markdown } from "../components/Markdown";
import { AttachmentsPanel } from "../components/AttachmentsPanel";
import { CommentSection } from "../components/drawers";

type TabKey = "overview" | "requirements" | "tasks" | "bugs" | "activities";

const TASK_STATUS_COLORS: Record<string, string> = { todo: "#a5a89f", doing: "#3c5f8d", done: "#2f7555", cancelled: "#cbc7ba" };
const REQ_STATUS_COLORS: Record<string, string> = { draft: "#a5a89f", clarifying: "#c06a2c", confirmed: "#3c5f8d", in_progress: "#705492", done: "#2f7555", closed: "#cbc7ba" };

export function ProjectDetailPage() {
  const { projectId } = useParams();
  const pid = Number(projectId);
  const navigate = useNavigate();
  const { version, invalidate, openForm, openDrawer, askConfirm, toast, meta } = useApp();
  const [project, setProject] = useState<Project | null>(null);
  const [reqPreview, setReqPreview] = useState<Requirement[]>([]);
  const [activities, setActivities] = useState<Activity[]>([]);
  const [comments, setComments] = useState<Comment[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [tab, setTab] = useState<TabKey>("overview");

  const load = useCallback(async () => {
    if (!Number.isFinite(pid)) {
      setError("无效的项目编号");
      setLoading(false);
      return;
    }
    try {
      const [p, r, a, c] = await Promise.all([
        api.projects.get(pid),
        api.requirements.list({ project_id: pid, limit: 6 }),
        api.projects.activities(pid, 40),
        api.projects.comments(pid),
      ]);
      setProject(p);
      setReqPreview(r.items);
      setActivities(a);
      setComments(c);
      setError(null);
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setLoading(false);
    }
  }, [pid]);

  const reloadComments = useCallback(async () => {
    try {
      setComments(await api.projects.comments(pid));
    } catch {
      /* 评论刷新失败时保持现有列表 */
    }
  }, [pid]);

  useEffect(() => {
    void load();
  }, [load, version]);

  // 需求 / 任务 / BUG 标签页改为服务端分页：仅在对应标签页激活时加载当前页
  const reqList = useServerPagedList<ListResponse<Requirement>>(
    ({ limit, offset }) => api.requirements.list({ project_id: pid, limit, offset }),
    { resetKey: `req-${pid}`, reloadKey: version, enabled: tab === "requirements" && Number.isFinite(pid) },
  );
  const taskList = useServerPagedList<ListResponse<Task>>(
    ({ limit, offset }) => api.tasks.list({ project_id: pid, limit, offset }),
    { resetKey: `task-${pid}`, reloadKey: version, enabled: tab === "tasks" && Number.isFinite(pid) },
  );
  const bugList = useServerPagedList<ListResponse<Bug>>(
    ({ limit, offset }) => api.bugs.list({ project_id: pid, limit, offset }),
    { resetKey: `bug-${pid}`, reloadKey: version, enabled: tab === "bugs" && Number.isFinite(pid) },
  );

  if (loading && !project) {
    return (
      <div className="page-scroll">
        <div className="page">
          <PageLoading rows={4} />
        </div>
      </div>
    );
  }

  if (error || !project) {
    return (
      <div className="page-scroll">
        <div className="page">
          <button type="button" className="back-link" onClick={() => navigate("/projects")}>
            <ArrowLeft size={14} /> 全部项目
          </button>
          <ErrorBlock message={error ?? "项目不存在"} onRetry={() => void load()} />
        </div>
      </div>
    );
  }

  const due = dueInfo(project.due_date);
  const s = project.stats;
  // 分布与总数全部来自项目统计（后端聚合），不再依赖加载全量列表
  const taskDist = s.task_status_counts ?? {};
  const reqDist = s.requirement_status_counts ?? {};
  const taskTotal = Object.values(taskDist).reduce((sum, n) => sum + n, 0);
  const reqTotal = s.requirements_total;
  const bugTotal = s.bugs_total;
  const bugOpen = s.bugs_open;

  const tabs: { key: TabKey; label: string; count?: number }[] = [
    { key: "overview", label: "概览" },
    { key: "requirements", label: "需求", count: reqTotal },
    { key: "tasks", label: "任务", count: taskTotal },
    { key: "bugs", label: "BUG", count: bugTotal },
    { key: "activities", label: "动态", count: activities.length },
  ];

  const deleteProject = () => {
    askConfirm({
      title: `删除项目「${project.name}」？`,
      description: `项目下的 ${reqTotal} 条需求、${taskTotal} 个任务与 ${bugTotal} 个 BUG 会被一并删除，相关评论与动态也会移除，且无法恢复。`,
      confirmText: "删除项目",
      danger: true,
      onConfirm: async () => {
        await api.projects.remove(project.id);
        toast("项目已删除");
        navigate("/projects");
        invalidate();
      },
    });
  };

  const askAiBrief = () => {
    navigate(`/ai?prompt=${encodeURIComponent(`请总结项目「${project.name}」的当前进展，并给出接下来最值得做的三件事`)}&auto=1`);
  };

  const openActivity = (a: Activity) => {
    if (a.entity_id <= 0) return;
    if (a.entity_type === "project") navigate(`/projects/${a.entity_id}`);
    else if (a.entity_type === "requirement" || a.entity_type === "task" || a.entity_type === "bug") openDrawer(a.entity_type, a.entity_id);
  };

  const renderFeed = (items: Activity[]) => (
    <div className="feed" style={{ padding: "4px 0 6px" }}>
      {items.length === 0 ? (
        <div className="drawer-empty-inline" style={{ margin: "8px 14px 12px" }}>
          暂无动态
        </div>
      ) : (
        items.map((a) => (
          <div key={a.id} className="feed-item" style={{ cursor: a.entity_id > 0 ? "pointer" : "default" }} onClick={() => openActivity(a)}>
            <Avatar user={a.actor} size="xs" className="feed-actor" />
            <div className="feed-body">
              <div className="feed-text">
                <b>{a.actor?.name ?? "系统"}</b> {a.action} <span className="feed-detail">{a.detail}</span>
              </div>
              <div className="feed-time">{timeAgo(a.created_at)}</div>
            </div>
          </div>
        ))
      )}
    </div>
  );

  return (
    <div className="page-scroll">
      <div className="page">
        <button type="button" className="back-link" onClick={() => navigate("/projects")}>
          <ArrowLeft size={14} /> 全部项目
        </button>

        <div className="detail-hero">
          <div className="detail-hero-left">
            <span className="detail-glyph" style={{ ["--pc" as string]: project.color }}>
              {project.key.slice(0, 2)}
            </span>
            <div style={{ minWidth: 0 }}>
              <div className="detail-title-line">
                <h1 className="detail-title">{project.name}</h1>
                <StatusPill group="project_status" value={project.status} />
                <span className="tag">{project.key}</span>
                <span className="code code-light">PRJ-{project.id}</span>
              </div>
              {project.description ? (
                <div className="detail-desc">
                  <Markdown text={project.description} />
                </div>
              ) : (
                <p className="detail-desc">还没有项目简介。</p>
              )}
              <div className="detail-meta">
                <span className="detail-meta-item">
                  <Users size={13} /> 负责人：{project.owner ? project.owner.name : "未指定"}
                </span>
                <span className="detail-meta-item">
                  <CalendarDays size={13} /> {fmtRange(project.start_date, project.due_date)}
                </span>
                {project.status !== "done" && project.due_date && (
                  <span className="detail-meta-item" style={{ color: due.tone === "overdue" ? "var(--red)" : undefined }}>
                    <Clock3 size={13} /> {due.tone === "overdue" ? `已逾期 ${Math.abs(due.diff ?? 0)} 天` : due.text === "今天" ? "今天截止" : `距截止还有 ${due.diff} 天`}
                  </span>
                )}
              </div>
            </div>
          </div>
          <div className="detail-actions">
            <Button variant="secondary" size="small" iconLeft={<Sparkles size={14} />} onClick={askAiBrief}>
              AI 总结进展
            </Button>
            <Button variant="secondary" size="small" iconLeft={<Pencil size={13} />} onClick={() => openForm("project", { mode: "edit", id: project.id })}>
              编辑
            </Button>
            <Button variant="primary" size="small" iconLeft={<Plus size={14} />} onClick={() => openForm("task", { defaults: { project_id: project.id } })}>
              新建任务
            </Button>
          </div>
        </div>

        <div className="stat-tiles">
          <div className="stat-tile">
            <span className="stat-tile-icon tone-accent">
              <TrendingUp size={15} />
            </span>
            <div className="stat-tile-body">
              <span className="stat-tile-label">整体进度</span>
              <span className="stat-tile-value">
                {s.progress}% <small>按已完成任务计算</small>
              </span>
            </div>
          </div>
          <div className="stat-tile">
            <span className="stat-tile-icon tone-blue">
              <BookOpen size={15} />
            </span>
            <div className="stat-tile-body">
              <span className="stat-tile-label">需求</span>
              <span className="stat-tile-value">
                {s.requirements_done}/{s.requirements_total} <small>已完成</small>
              </span>
            </div>
          </div>
          <div className="stat-tile">
            <span className="stat-tile-icon tone-purple">
              <SquareCheckBig size={15} />
            </span>
            <div className="stat-tile-body">
              <span className="stat-tile-label">任务</span>
              <span className="stat-tile-value">
                {s.tasks_done}/{s.tasks_total} <small>{s.tasks_doing} 个进行中</small>
              </span>
            </div>
          </div>
          <div className="stat-tile">
            <span className="stat-tile-icon tone-red">
              <BugIcon size={15} />
            </span>
            <div className="stat-tile-body">
              <span className="stat-tile-label">BUG</span>
              <span className="stat-tile-value" style={{ color: bugOpen > 0 ? "var(--red)" : undefined }}>
                {bugOpen} <small>未关闭 · 共 {bugTotal} 个</small>
              </span>
            </div>
          </div>
        </div>

        <div className="tabs-row" role="tablist">
          {tabs.map((t) => (
            <button key={t.key} type="button" role="tab" aria-selected={tab === t.key} className={`tab-btn ${tab === t.key ? "active" : ""}`} onClick={() => setTab(t.key)}>
              {t.label}
              {t.count !== undefined && <span className="tab-count">{t.count}</span>}
            </button>
          ))}
        </div>

        <div className="detail-tab-content">
          {tab === "overview" && (
            <div className="project-overview-grid">
              <div className="overview-stack">
                <div className="card overview-block">
                  <div className="overview-title">
                    <InfoIcon size={14} /> 项目简介
                  </div>
                  <div className="overview-text">{project.description ? <Markdown text={project.description} /> : "还没有项目简介。"}</div>
                </div>

                <div className="card overview-block">
                  <div className="overview-title">
                    <TrendingUp size={14} /> 任务状态分布
                    <span className="card-count" style={{ marginLeft: 2 }}>{taskTotal}</span>
                  </div>
                  {taskTotal === 0 ? (
                    <div className="drawer-empty-inline">还没有任务。拆解需求或直接新建一个任务开始推进。</div>
                  ) : (
                    <>
                      <div className="distribution-bar" style={{ height: 9 }}>
                        {(["done", "doing", "todo", "cancelled"] as const).map((st) =>
                          taskDist[st] > 0 ? <div key={st} className="distribution-seg" style={{ width: `${(taskDist[st] / taskTotal) * 100}%`, background: TASK_STATUS_COLORS[st] }} title={`${labelOf(meta, "task_status", st)} ${taskDist[st]} 个`} /> : null,
                        )}
                      </div>
                      <div className="distribution-counts">
                        {(["todo", "doing", "done", "cancelled"] as const).filter((st) => taskDist[st] > 0).map((st) => (
                          <span key={st}>
                            <span className="legend-dot" style={{ background: TASK_STATUS_COLORS[st] }} />
                            {labelOf(meta, "task_status", st)} <b className="num" style={{ color: "var(--ink)" }}>{taskDist[st]}</b>
                          </span>
                        ))}
                      </div>
                    </>
                  )}
                  <div className="overview-title" style={{ marginTop: 16 }}>
                    <BookOpen size={14} /> 需求状态分布
                    <span className="card-count" style={{ marginLeft: 2 }}>{reqTotal}</span>
                  </div>
                  {reqTotal === 0 ? (
                    <div className="drawer-empty-inline">还没有需求。可以先记录一条需求，或让 AI 助手帮你澄清。</div>
                  ) : (
                    <>
                      <div className="distribution-bar" style={{ height: 9 }}>
                        {(["done", "in_progress", "confirmed", "clarifying", "draft", "closed"] as const).map((st) =>
                          (reqDist[st] ?? 0) > 0 ? <div key={st} className="distribution-seg" style={{ width: `${((reqDist[st] ?? 0) / reqTotal) * 100}%`, background: REQ_STATUS_COLORS[st] }} title={`${labelOf(meta, "requirement_status", st)} ${reqDist[st]} 条`} /> : null,
                        )}
                      </div>
                      <div className="distribution-counts">
                        {(["draft", "clarifying", "confirmed", "in_progress", "done", "closed"] as const).filter((st) => (reqDist[st] ?? 0) > 0).map((st) => (
                          <span key={st}>
                            <span className="legend-dot" style={{ background: REQ_STATUS_COLORS[st] }} />
                            {labelOf(meta, "requirement_status", st)} <b className="num" style={{ color: "var(--ink)" }}>{reqDist[st]}</b>
                          </span>
                        ))}
                      </div>
                    </>
                  )}
                </div>

                <div className="card">
                  <div className="card-head">
                    <div className="card-head-left">
                      <span className="card-title">
                        <ListChecks size={14} /> 需求推进
                      </span>
                      <span className="card-count">{reqTotal}</span>
                    </div>
                    <button type="button" className="text-link accent" onClick={() => openForm("requirement", { defaults: { project_id: project.id } })}>
                      + 新建需求
                    </button>
                  </div>
                  {reqPreview.length === 0 ? (
                    <div className="drawer-empty-inline" style={{ margin: 14 }}>
                      还没有需求。
                    </div>
                  ) : (
                    <div className="related-list" style={{ padding: "8px 8px 10px" }}>
                      {reqPreview.map((r) => {
                        const pct = r.task_total ? Math.round((r.task_done / r.task_total) * 100) : 0;
                        return (
                          <button key={r.id} type="button" className="related-item" onClick={() => openDrawer("requirement", r.id)}>
                            <span className="code code-light">REQ-{r.id}</span>
                            <span className="related-title">{r.title}</span>
                            {r.task_total > 0 ? (
                              <span style={{ display: "inline-flex", alignItems: "center", gap: 5, width: 72, flexShrink: 0 }}>
                                <span className="progress" style={{ flex: 1 }}>
                                  <span className="progress-bar" style={{ display: "block", width: `${pct}%` }} />
                                </span>
                                <span className="code code-light">
                                  {r.task_done}/{r.task_total}
                                </span>
                              </span>
                            ) : (
                              <span className="code code-light">未拆解</span>
                            )}
                            <StatusPill group="requirement_status" value={r.status} />
                          </button>
                        );
                      })}
                    </div>
                  )}
                </div>
              </div>

              <div className="overview-stack">
                <div className="card overview-block">
                  <div className="overview-title">
                    <FolderKanban size={14} /> 项目信息
                  </div>
                  <div className="prop-grid" style={{ background: "transparent", border: "none", padding: 0, gap: "9px 12px" }}>
                    <div className="prop-item">
                      <span className="prop-label">项目负责人</span>
                      <span className="prop-value">
                        {project.owner ? (
                          <>
                            <Avatar user={project.owner} size="xs" /> {project.owner.name}
                          </>
                        ) : (
                          "未指定"
                        )}
                      </span>
                    </div>
                    <div className="prop-item">
                      <span className="prop-label">项目标识</span>
                      <span className="prop-value">
                        <span className="tag">{project.key}</span>
                      </span>
                    </div>
                    <div className="prop-item">
                      <span className="prop-label">开始日期</span>
                      <span className="prop-value">{project.start_date ? fmtDate(project.start_date, true) : "未设置"}</span>
                    </div>
                    <div className="prop-item">
                      <span className="prop-label">截止日期</span>
                      <span className="prop-value">
                        {project.due_date ? fmtDate(project.due_date, true) : "未设置"}
                        {project.due_date && project.status !== "done" && due.tone === "overdue" && <span className="pill pill-red">逾期</span>}
                      </span>
                    </div>
                    <div className="prop-item">
                      <span className="prop-label">工时投入</span>
                      <span className="prop-value num">
                        {s.done_hours}h <span className="muted" style={{ fontWeight: 400 }}>/ 预估 {s.estimate_hours}h</span>
                      </span>
                    </div>
                    <div className="prop-item">
                      <span className="prop-label">创建时间</span>
                      <span className="prop-value">{fmtDateTime(project.created_at, false)}</span>
                    </div>
                  </div>
                  <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", marginTop: 13, paddingTop: 11, borderTop: "1px solid var(--line-soft)" }}>
                    <span className="muted" style={{ fontSize: 11 }}>
                      更新于 {timeAgo(project.updated_at)}
                    </span>
                    <button type="button" className="text-link" style={{ color: "var(--red)" }} onClick={deleteProject}>
                      <Trash2 size={12} /> 删除项目
                    </button>
                  </div>
                </div>

                <div className="card">
                  <div className="card-head">
                    <div className="card-head-left">
                      <span className="card-title">最近动态</span>
                    </div>
                    <button type="button" className="text-link" onClick={() => setTab("activities")}>
                      全部 <ArrowRight size={12} />
                    </button>
                  </div>
                  {renderFeed(activities.slice(0, 7))}
                </div>

                <div className="card overview-block project-attachments">
                  <AttachmentsPanel entityType="project" entityId={project.id} />
                </div>

                <div className="card overview-block project-comments">
                  <CommentSection entityType="project" entityId={project.id} comments={comments} onPosted={reloadComments} />
                </div>
              </div>
            </div>
          )}

          {tab === "requirements" && (
            <>
              <div className="toolbar">
                <div className="toolbar-left">
                  <span className="muted" style={{ fontSize: 12 }}>
                    共 {reqList.total} 条需求 · 按最近更新排序
                  </span>
                </div>
                <div className="toolbar-right">
                  <Button variant="primary" size="small" iconLeft={<Plus size={14} />} onClick={() => openForm("requirement", { defaults: { project_id: project.id } })}>
                    新建需求
                  </Button>
                </div>
              </div>
              {reqList.loading ? (
                <PageLoading rows={4} />
              ) : reqList.error ? (
                <ErrorBlock message={reqList.error} onRetry={reqList.reload} />
              ) : (
                <div className="table-card">
                  {reqList.items.length === 0 ? (
                    <EmptyState
                      icon={<BookOpen size={20} />}
                      title="还没有需求"
                      description="先把想法记成需求，再让 AI 助手澄清或拆解为任务。"
                      action={
                        <Button variant="primary" size="small" iconLeft={<Plus size={14} />} onClick={() => openForm("requirement", { defaults: { project_id: project.id } })}>
                          新建需求
                        </Button>
                      }
                    />
                  ) : (
                    <>
                    <div className="table-scroll">
                      <table className="data-table">
                        <thead>
                          <tr>
                            <th style={{ width: 82 }}>编号</th>
                            <th>需求标题</th>
                            <th style={{ width: 100 }}>状态</th>
                            <th style={{ width: 86 }}>优先级</th>
                            <th style={{ width: 110 }}>负责人</th>
                            <th style={{ width: 110 }}>任务进度</th>
                            <th style={{ width: 96 }}>更新时间</th>
                          </tr>
                        </thead>
                        <tbody>
                          {reqList.items.map((r) => (
                            <tr key={r.id} onClick={() => openDrawer("requirement", r.id)}>
                              <td>
                                <span className="code">REQ-{r.id}</span>
                              </td>
                              <td>
                                <div className="cell-main">
                                  <span className="cell-title">{r.title}</span>
                                  <span className="cell-sub">
                                    {labelOf(meta, "requirement_category", r.category)}
                                    {r.source ? ` · 来源 ${r.source}` : ""} · {r.acceptance_criteria ? `${parseChecklist(r.acceptance_criteria).length} 条验收标准` : "暂无验收标准"}
                                  </span>
                                </div>
                              </td>
                              <td>
                                <StatusPill group="requirement_status" value={r.status} />
                              </td>
                              <td>
                                <PriorityLabel priority={r.priority} />
                              </td>
                              <td>
                                {r.assignee ? (
                                  <span className="row" style={{ gap: 5 }}>
                                    <Avatar user={r.assignee} size="xs" /> {r.assignee.name}
                                  </span>
                                ) : (
                                  <span className="muted">未分配</span>
                                )}
                              </td>
                              <td>
                                {r.task_total > 0 ? (
                                  <span className="row" style={{ gap: 6 }}>
                                    <span className="progress" style={{ width: 44 }}>
                                      <span className="progress-bar" style={{ display: "block", width: `${Math.round((r.task_done / r.task_total) * 100)}%` }} />
                                    </span>
                                    <span className="code code-light">
                                      {r.task_done}/{r.task_total}
                                    </span>
                                  </span>
                                ) : (
                                  <span className="muted" style={{ fontSize: 11.5 }}>未拆解</span>
                                )}
                              </td>
                              <td>
                                <span className="muted" style={{ fontSize: 11.5 }}>{timeAgo(r.updated_at)}</span>
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                    <Pager page={reqList.page} pageSize={reqList.pageSize} total={reqList.total} itemLabel="条需求" onPageChange={reqList.setPage} onPageSizeChange={reqList.setPageSize} />
                    </>
                  )}
                </div>
              )}
            </>
          )}

          {tab === "tasks" && (
            <>
              <div className="toolbar">
                <div className="toolbar-left">
                  <span className="muted" style={{ fontSize: 12 }}>
                    共 {taskList.total} 个任务 · 待处理 {taskDist.todo ?? 0} · 进行中 {taskDist.doing ?? 0} · 已完成 {taskDist.done ?? 0}
                  </span>
                </div>
                <div className="toolbar-right">
                  <Button variant="primary" size="small" iconLeft={<Plus size={14} />} onClick={() => openForm("task", { defaults: { project_id: project.id } })}>
                    新建任务
                  </Button>
                </div>
              </div>
              {taskList.loading ? (
                <PageLoading rows={4} />
              ) : taskList.error ? (
                <ErrorBlock message={taskList.error} onRetry={taskList.reload} />
              ) : (
                <div className="table-card">
                  {taskList.items.length === 0 ? (
                    <EmptyState
                      icon={<SquareCheckBig size={20} />}
                      title="还没有任务"
                      description="把需求拆解成任务，或直接创建一个可执行的任务。"
                      action={
                        <Button variant="primary" size="small" iconLeft={<Plus size={14} />} onClick={() => openForm("task", { defaults: { project_id: project.id } })}>
                          新建任务
                        </Button>
                      }
                    />
                  ) : (
                    <>
                    <div className="table-scroll">
                      <table className="data-table">
                        <thead>
                          <tr>
                            <th style={{ width: 86 }}>编号</th>
                            <th>任务标题</th>
                            <th style={{ width: 100 }}>状态</th>
                            <th style={{ width: 86 }}>优先级</th>
                            <th style={{ width: 110 }}>负责人</th>
                            <th style={{ width: 92 }}>截止</th>
                            <th style={{ width: 78 }}>工时</th>
                          </tr>
                        </thead>
                        <tbody>
                          {taskList.items.map((t) => {
                            const d = dueInfo(t.due_date);
                            const doneTask = t.status === "done" || t.status === "cancelled";
                            return (
                              <tr key={t.id} onClick={() => openDrawer("task", t.id)}>
                                <td>
                                  <span className="code">TASK-{t.id}</span>
                                </td>
                                <td>
                                  <div className="cell-main">
                                    <span className="cell-title">{t.title}</span>
                                    <span className="cell-sub">
                                      {t.requirement ? `REQ-${t.requirement.id} · ${t.requirement.title}` : "独立任务"}
                                      {t.tags.length > 0 ? ` · ${t.tags.slice(0, 2).map((x) => `#${x}`).join(" ")}` : ""}
                                    </span>
                                  </div>
                                </td>
                                <td>
                                  <StatusPill group="task_status" value={t.status} />
                                </td>
                                <td>
                                  <PriorityLabel priority={t.priority} />
                                </td>
                                <td>
                                  {t.assignee ? (
                                    <span className="row" style={{ gap: 5 }}>
                                      <Avatar user={t.assignee} size="xs" /> {t.assignee.name}
                                    </span>
                                  ) : (
                                    <span className="muted">未分配</span>
                                  )}
                                </td>
                                <td>
                                  <span className={doneTask ? "cell-due-normal" : d.tone === "overdue" ? "cell-due-overdue" : d.tone === "today" ? "cell-due-today" : "cell-due-normal"}>
                                    {t.due_date ? (doneTask ? fmtDate(t.due_date) : d.tone === "normal" ? fmtDate(t.due_date) : d.text) : "—"}
                                  </span>
                                </td>
                                <td>
                                  <span className="code code-light">
                                    {t.consumed_hours}/{t.estimate_hours}h
                                  </span>
                                </td>
                              </tr>
                            );
                          })}
                        </tbody>
                      </table>
                    </div>
                    <Pager page={taskList.page} pageSize={taskList.pageSize} total={taskList.total} itemLabel="个任务" onPageChange={taskList.setPage} onPageSizeChange={taskList.setPageSize} />
                    </>
                  )}
                </div>
              )}
            </>
          )}

          {tab === "bugs" && (
            <>
              <div className="toolbar">
                <div className="toolbar-left">
                  <span className="muted" style={{ fontSize: 12 }}>
                    共 {bugList.total} 个 BUG · 未关闭 {bugOpen} 个
                  </span>
                </div>
                <div className="toolbar-right">
                  <Button variant="primary" size="small" iconLeft={<Plus size={14} />} onClick={() => openForm("bug", { defaults: { project_id: project.id } })}>
                    提交 BUG
                  </Button>
                </div>
              </div>
              {bugList.loading ? (
                <PageLoading rows={4} />
              ) : bugList.error ? (
                <ErrorBlock message={bugList.error} onRetry={bugList.reload} />
              ) : (
                <div className="table-card">
                  {bugList.items.length === 0 ? (
                    <EmptyState
                      icon={<CheckCircle2 size={20} />}
                      title="暂无 BUG"
                      description="当前项目还没有登记缺陷，保持得不错。"
                    />
                  ) : (
                    <>
                    <div className="table-scroll">
                      <table className="data-table">
                        <thead>
                          <tr>
                            <th style={{ width: 82 }}>编号</th>
                            <th>BUG 标题</th>
                            <th style={{ width: 96 }}>严重程度</th>
                            <th style={{ width: 92 }}>状态</th>
                            <th style={{ width: 110 }}>负责人</th>
                            <th style={{ width: 100 }}>提交人</th>
                            <th style={{ width: 96 }}>更新时间</th>
                          </tr>
                        </thead>
                        <tbody>
                          {bugList.items.map((b) => (
                            <tr key={b.id} onClick={() => openDrawer("bug", b.id)}>
                              <td>
                                <span className="code">BUG-{b.id}</span>
                              </td>
                              <td>
                                <div className="cell-main">
                                  <span className="cell-title">{b.title}</span>
                                  <span className="cell-sub">
                                    {b.requirement ? `关联 REQ-${b.requirement.id}` : "未关联需求"}
                                    {b.environment ? ` · ${b.environment}` : ""}
                                  </span>
                                </div>
                              </td>
                              <td>
                                <StatusPill group="bug_severity" value={b.severity} />
                              </td>
                              <td>
                                <StatusPill group="bug_status" value={b.status} />
                              </td>
                              <td>
                                {b.assignee ? (
                                  <span className="row" style={{ gap: 5 }}>
                                    <Avatar user={b.assignee} size="xs" /> {b.assignee.name}
                                  </span>
                                ) : (
                                  <span className="muted">未分配</span>
                                )}
                              </td>
                              <td>
                                <span className="row" style={{ gap: 5 }}>
                                  <Avatar user={b.reporter} size="xs" /> {b.reporter?.name ?? "—"}
                                </span>
                              </td>
                              <td>
                                <span className="muted" style={{ fontSize: 11.5 }}>{timeAgo(b.updated_at)}</span>
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                    <Pager page={bugList.page} pageSize={bugList.pageSize} total={bugList.total} itemLabel="个 BUG" onPageChange={bugList.setPage} onPageSizeChange={bugList.setPageSize} />
                    </>
                  )}
                </div>
              )}
            </>
          )}

          {tab === "activities" && (
            <div className="card">
              <div className="card-head">
                <div className="card-head-left">
                  <span className="card-title">项目动态</span>
                  <span className="card-count">{activities.length}</span>
                </div>
                <span className="muted" style={{ fontSize: 11 }}>包含成员、AI 助手与外部 Agent 的操作</span>
              </div>
              {renderFeed(activities)}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
