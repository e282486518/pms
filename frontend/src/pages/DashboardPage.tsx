import { useCallback, useEffect, useMemo, useState, type DragEvent } from "react";
import { useNavigate } from "react-router-dom";
import {
  ArrowRight,
  ArrowUpRight,
  Bug as BugIcon,
  CalendarClock,
  CheckCircle2,
  CirclePlay,
  Clock3,
  Inbox,
  ListTodo,
  Plus,
  Sparkles,
  Timer,
} from "lucide-react";
import { Button } from "@openuidev/react-ui/Button";
import { api } from "../lib/api";
import { errorMessage, useApp } from "../lib/store";
import { dueInfo, fmtDate, greeting, labelOf, priorityColor, timeAgo, todayHeader } from "../lib/format";
import type { DashboardData, Task, TaskStatus } from "../lib/types";
import { Avatar, EmptyState, ErrorBlock, PageLoading, ProjectTag, StatusPill } from "../components/ui";
import { TaskCard } from "../components/TaskCard";

type BoardStatus = "todo" | "doing" | "done";

const COLUMNS: { status: BoardStatus; label: string; dot: string }[] = [
  { status: "todo", label: "待处理", dot: "#9a9f97" },
  { status: "doing", label: "进行中", dot: "#3c5f8d" },
  { status: "done", label: "已完成", dot: "#2f7555" },
];

const COL_EMPTY: Record<string, string> = {
  todo: "没有待处理任务，可以从这里添加",
  doing: "把待处理任务拖到这里开始推进",
  done: "完成的任务会出现在这里",
};

const TYPE_URL: Record<string, (id: number) => string> = {
  project: (id) => `/projects/${id}`,
};

export function DashboardPage() {
  const { version, invalidate, openDrawer, openForm, toast, meta, aiStatus } = useApp();
  const navigate = useNavigate();
  const [data, setData] = useState<DashboardData | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [dragTaskId, setDragTaskId] = useState<number | null>(null);
  const [dragOver, setDragOver] = useState<TaskStatus | null>(null);

  const load = useCallback(async () => {
    try {
      const res = await api.dashboard();
      setData(res);
      setError(null);
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load, version]);

  const moveTask = async (taskId: number, to: BoardStatus) => {
    if (!data) return;
    const cols: BoardStatus[] = ["todo", "doing", "done"];
    let from: BoardStatus | null = null;
    let moving: Task | undefined;
    for (const col of cols) {
      const found = data.tasks[col].find((t) => t.id === taskId);
      if (found) {
        from = col;
        moving = found;
        break;
      }
    }
    if (!from || !moving || from === to) return;
    const snapshot = data;
    const next: DashboardData = {
      ...data,
      tasks: {
        ...data.tasks,
        [from]: data.tasks[from].filter((t) => t.id !== taskId),
        [to]: [{ ...moving, status: to }, ...data.tasks[to]],
        counts: { ...data.tasks.counts, [from]: Math.max(0, data.tasks.counts[from] - 1), [to]: data.tasks.counts[to] + 1 },
      },
      stats: {
        ...data.stats,
        my_todo: from === "todo" ? data.stats.my_todo - 1 : to === "todo" ? data.stats.my_todo + 1 : data.stats.my_todo,
        my_doing: from === "doing" ? data.stats.my_doing - 1 : to === "doing" ? data.stats.my_doing + 1 : data.stats.my_doing,
      },
    };
    setData(next);
    try {
      await api.tasks.update(taskId, { status: to });
      const label = COLUMNS.find((c) => c.status === to)?.label ?? to;
      toast(`已移至「${label}」`);
      invalidate();
    } catch (err) {
      setData(snapshot);
      toast(errorMessage(err), "error");
    }
  };

  const askAi = (prompt: string) => navigate(`/ai?prompt=${encodeURIComponent(prompt)}&auto=1`);

  const criticalBugs = useMemo(() => (data ? data.bugs.filter((b) => b.severity === "blocker" || b.severity === "critical").length : 0), [data]);
  const subtitle = useMemo(() => {
    if (!data) return "";
    const parts: string[] = [];
    if (data.stats.overdue > 0) parts.push(`${data.stats.overdue} 个任务已逾期`);
    if (data.stats.due_today > 0) parts.push(`${data.stats.due_today} 个任务今天到期`);
    if (parts.length) return `${parts.join("，")}。先处理最紧急的一件，再推进进行中的事项。`;
    return "今天没有到期或逾期的任务，适合推进进行中的事项或整理需求池。";
  }, [data]);

  if (loading && !data) {
    return (
      <div className="page-scroll">
        <div className="page">
          <PageLoading rows={4} />
        </div>
      </div>
    );
  }

  if (error || !data) {
    return (
      <div className="page-scroll">
        <div className="page">
          <ErrorBlock message={error ?? "加载个人看板失败"} onRetry={() => void load()} />
        </div>
      </div>
    );
  }

  const { stats, tasks, briefing } = data;

  return (
    <div className="page-scroll">
      <div className="page">
        <div className="dash-head">
          <div className="dash-date">
            <CalendarClock size={13} />
            {todayHeader()}
          </div>
          <div className="dash-title-row">
            <div>
              <h1 className="dash-title">{greeting(data.user.name)}</h1>
              <p className="dash-subtitle">{subtitle}</p>
            </div>
            <div className="page-actions">
              <Button variant="secondary" size="small" onClick={() => navigate("/tasks")}>
                全部任务
              </Button>
              <Button variant="primary" size="small" iconLeft={<Sparkles size={14} />} onClick={() => askAi("今天做什么")}>
                让 AI 安排今天
              </Button>
            </div>
          </div>
        </div>

        <div className="kpi-grid">
          <div className="kpi-card">
            <span className="kpi-icon tone-blue">
              <ListTodo />
            </span>
            <div className="kpi-body">
              <span className="kpi-label">待处理任务</span>
              <div className="kpi-value-row">
                <span className="kpi-value">{stats.my_todo}</span>
              </div>
              <span className={`kpi-foot ${stats.overdue > 0 ? "danger" : ""}`}>{stats.overdue > 0 ? `其中 ${stats.overdue} 个已逾期` : "等待开始推进"}</span>
            </div>
          </div>
          <div className="kpi-card">
            <span className="kpi-icon tone-amber">
              <Timer />
            </span>
            <div className="kpi-body">
              <span className="kpi-label">进行中</span>
              <div className="kpi-value-row">
                <span className="kpi-value">{stats.my_doing}</span>
              </div>
              <span className="kpi-foot">本周已完成 {stats.my_done_week} 个</span>
            </div>
          </div>
          <div className="kpi-card">
            <span className="kpi-icon tone-accent">
              <CalendarClock />
            </span>
            <div className="kpi-body">
              <span className="kpi-label">今日到期</span>
              <div className="kpi-value-row">
                <span className="kpi-value">{stats.due_today}</span>
              </div>
              <span className={`kpi-foot ${stats.due_today > 0 ? "warn" : ""}`}>{stats.due_today > 0 ? "记得在今天收尾" : "今天节奏轻松"}</span>
            </div>
          </div>
          <div className="kpi-card">
            <span className="kpi-icon tone-red">
              <BugIcon />
            </span>
            <div className="kpi-body">
              <span className="kpi-label">相关未关闭 BUG</span>
              <div className="kpi-value-row">
                <span className="kpi-value">{stats.open_bugs}</span>
              </div>
              <span className={`kpi-foot ${criticalBugs > 0 ? "danger" : ""}`}>{criticalBugs > 0 ? `含 ${criticalBugs} 个严重/致命` : "没有严重/致命缺陷"}</span>
            </div>
          </div>
        </div>

        <div className="dash-grid">
          <div className="card board-card">
            <div className="card-head">
              <div className="card-head-left">
                <span className="card-title">我的任务</span>
                <span className="card-count">{tasks.counts.todo + tasks.counts.doing + tasks.counts.done}</span>
              </div>
              <button type="button" className="text-link" onClick={() => navigate("/tasks")}>
                打开任务看板 <ArrowRight size={12} />
              </button>
            </div>
            <div className="board">
              {COLUMNS.map((col) => (
                <div
                  key={col.status}
                  className={`board-col ${dragOver === col.status ? "drag-over" : ""}`}
                  onDragOver={(e) => {
                    e.preventDefault();
                    if (dragTaskId != null) setDragOver(col.status);
                  }}
                  onDragLeave={(e) => {
                    if (!e.currentTarget.contains(e.relatedTarget as Node)) setDragOver((cur) => (cur === col.status ? null : cur));
                  }}
                  onDrop={(e) => {
                    e.preventDefault();
                    const raw = e.dataTransfer.getData("text/plain");
                    const id = raw ? Number(raw) : dragTaskId;
                    setDragOver(null);
                    setDragTaskId(null);
                    if (id) void moveTask(id, col.status);
                  }}
                >
                  <div className="board-col-head">
                    <span className="col-dot" style={{ background: col.dot }} />
                    <span className="col-name">{col.label}</span>
                    <span className="col-count">{tasks.counts[col.status] ?? tasks[col.status].length}</span>
                    <button
                      type="button"
                      className="col-add"
                      title={`新建${col.label}任务`}
                      aria-label={`新建${col.label}任务`}
                      onClick={() => openForm("task", { defaults: { status: col.status } })}
                    >
                      <Plus size={14} />
                    </button>
                  </div>
                  <div className="board-col-body">
                    {tasks[col.status].length === 0 ? (
                      <div className="col-empty">{COL_EMPTY[col.status]}</div>
                    ) : (
                      tasks[col.status].map((task) => (
                        <TaskCard
                          key={task.id}
                          task={task}
                          draggable
                          dragging={dragTaskId === task.id}
                          onDragStart={(e) => {
                            e.dataTransfer.setData("text/plain", String(task.id));
                            e.dataTransfer.effectAllowed = "move";
                            setDragTaskId(task.id);
                          }}
                          onDragEnd={() => {
                            setDragTaskId(null);
                            setDragOver(null);
                          }}
                          onClick={() => openDrawer("task", task.id)}
                        />
                      ))
                    )}
                  </div>
                </div>
              ))}
            </div>
          </div>

          <div className="dash-side">
            <div className="brief-card">
              <div className="brief-head">
                <div className="brief-title">
                  <Sparkles size={15} />
                  {briefing.title}
                </div>
                <span className="brief-badge">
                  <span className={`status-dot ${aiStatus?.mode === "llm" ? "" : "local"}`} />
                  {aiStatus?.mode === "llm" ? "AI 生成" : "离线简报"}
                </span>
              </div>
              <div className="brief-points">
                {briefing.points.map((p, i) => (
                  <div key={i} className="brief-point">
                    <span>{p}</span>
                  </div>
                ))}
              </div>
              <div className="brief-suggest">
                <strong>建议：</strong>
                {briefing.suggestion}
              </div>
              <div className="brief-actions">
                <button type="button" className="brief-btn" onClick={() => askAi("帮我安排今天的工作")}>
                  <Sparkles size={13} /> 让 AI 安排今天
                </button>
                <button type="button" className="brief-btn ghost" onClick={() => navigate("/ai")}>
                  问问小舟 <ArrowUpRight size={12} />
                </button>
              </div>
            </div>

            <div className="card">
              <div className="card-head">
                <div className="card-head-left">
                  <span className="card-title">我的 BUG</span>
                  {data.bugs.length > 0 && <span className="card-count">{data.bugs.length}</span>}
                </div>
                <button type="button" className="text-link" onClick={() => navigate("/bugs")}>
                  全部 <ArrowRight size={12} />
                </button>
              </div>
              {data.bugs.length === 0 ? (
                <div className="mini-item" style={{ cursor: "default" }}>
                  <div className="mini-item-body">
                    <div className="mini-item-title" style={{ fontWeight: 500, color: "var(--muted)" }}>
                      没有与你相关的未关闭 BUG
                    </div>
                  </div>
                </div>
              ) : (
                <div className="mini-list">
                  {data.bugs.slice(0, 4).map((bug) => (
                    <div key={bug.id} className="mini-item" onClick={() => openDrawer("bug", bug.id)}>
                      <StatusPill group="bug_severity" value={bug.severity} />
                      <div className="mini-item-body">
                        <div className="mini-item-title">{bug.title}</div>
                        <div className="mini-item-meta">
                          <span className="code">BUG-{bug.id}</span>
                          <span className="dot-sep">·</span>
                          <span>{bug.project?.key ?? "—"}</span>
                          <span className="dot-sep">·</span>
                          <span>{labelOf(meta, "bug_status", bug.status)}</span>
                          {bug.assignee && (
                            <>
                              <span className="dot-sep">·</span>
                              <Avatar user={bug.assignee} size="xs" />
                            </>
                          )}
                        </div>
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>

            <div className="card">
              <div className="card-head">
                <div className="card-head-left">
                  <span className="card-title">最近动态</span>
                </div>
                <span className="muted" style={{ fontSize: 11 }}>
                  实时同步
                </span>
              </div>
              <div className="feed">
                {data.activities.length === 0 ? (
                  <div className="drawer-empty-inline" style={{ margin: "8px 14px 12px" }}>
                    暂无动态
                  </div>
                ) : (
                  data.activities.slice(0, 7).map((a) => {
                    const clickable = a.entity_id > 0 && (a.entity_type === "requirement" || a.entity_type === "task" || a.entity_type === "bug" || a.entity_type === "project");
                    return (
                      <div
                        key={a.id}
                        className="feed-item"
                        style={{ cursor: clickable ? "pointer" : "default" }}
                        onClick={() => {
                          if (!clickable) return;
                          if (a.entity_type === "project") navigate(`/projects/${a.entity_id}`);
                          else openDrawer(a.entity_type, a.entity_id);
                        }}
                      >
                        <Avatar user={a.actor} size="xs" className="feed-actor" />
                        <div className="feed-body">
                          <div className="feed-text">
                            <b>{a.actor?.name ?? "系统"}</b> {a.action} <span className="feed-detail">{a.detail}</span>
                          </div>
                          <div className="feed-time">{timeAgo(a.created_at)}</div>
                        </div>
                      </div>
                    );
                  })
                )}
              </div>
            </div>
          </div>
        </div>

        <div className="card dash-projects">
          <div className="card-head">
            <div className="card-head-left">
              <span className="card-title">项目进展</span>
              <span className="card-count">{stats.active_projects} 个进行中</span>
            </div>
            <button type="button" className="text-link" onClick={() => navigate("/projects")}>
              全部项目 <ArrowRight size={12} />
            </button>
          </div>
          {data.projects.length === 0 ? (
            <EmptyState icon={<Plus size={18} />} title="还没有项目" description="创建第一个项目，把需求、任务与 BUG 放进同一条工作流。" action={<Button variant="primary" size="small" onClick={() => openForm("project")}>新建项目</Button>} />
          ) : (
            <div className="project-mini-grid">
              {data.projects.map((p) => (
                <div key={p.id} className="project-mini" style={{ ["--pc" as string]: p.color }} onClick={() => navigate(`/projects/${p.id}`)} role="button" tabIndex={0} onKeyDown={(e) => { if (e.key === "Enter") navigate(`/projects/${p.id}`); }}>
                  <div className="project-mini-head">
                    <span className="project-mini-glyph">{p.key.slice(0, 2)}</span>
                    <span className="project-mini-name">{p.name}</span>
                    <StatusPill group="project_status" value={p.status} />
                    <span className="project-mini-pct">{p.stats.progress}%</span>
                  </div>
                  <div className="progress">
                    <div className="progress-bar" style={{ width: `${p.stats.progress}%` }} />
                  </div>
                  <div className="project-mini-foot">
                    <span>
                      任务 {p.stats.tasks_done}/{p.stats.tasks_total}
                    </span>
                    <span>
                      需求 {p.stats.requirements_total} 条 · 未关闭 BUG {p.stats.bugs_open}
                    </span>
                    <span>{p.due_date ? `截止 ${fmtDate(p.due_date)}` : "未设截止"}</span>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

