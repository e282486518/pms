import { useCallback, useEffect, useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import { Columns3, List as ListIcon, Plus, Search, Sparkles, SquareCheckBig } from "lucide-react";
import { Button, Input } from "@openuidev/react-ui";
import { api } from "../lib/api";
import { errorMessage, useApp } from "../lib/store";
import { useDebounced, useOpenFromQuery } from "../lib/hooks";
import { dueInfo, fmtDate, labelOf, timeAgo } from "../lib/format";
import type { Task } from "../lib/types";
import { Avatar, EmptyState, ErrorBlock, PageLoading, Pager, PriorityLabel, ProjectTag, SelectField, Spinner, StatusPill } from "../components/ui";
import { TaskCard } from "../components/TaskCard";

type BoardStatus = "todo" | "doing" | "done";

const COLUMNS: { status: BoardStatus; label: string; dot: string; empty: string }[] = [
  { status: "todo", label: "待处理", dot: "#9a9f97", empty: "没有待处理任务，添加一个或把任务拖回这里" },
  { status: "doing", label: "进行中", dot: "#3c5f8d", empty: "把待处理任务拖到这里开始推进" },
  { status: "done", label: "已完成", dot: "#2f7555", empty: "完成的任务会出现在这里" },
];

export function TasksPage() {
  const { version, invalidate, meta, openForm, openDrawer, toast } = useApp();
  const navigate = useNavigate();
  useOpenFromQuery("task");

  const [view, setView] = useState<"board" | "list">(() => {
    const saved = window.localStorage.getItem("pms.taskView");
    return saved === "list" ? "list" : "board";
  });
  const [items, setItems] = useState<Task[]>([]);
  const [total, setTotal] = useState(0);
  // 看板各列独立分页：每列单独记录当前页与数据/总数
  const [board, setBoard] = useState<Record<BoardStatus, { items: Task[]; total: number }>>({
    todo: { items: [], total: 0 },
    doing: { items: [], total: 0 },
    done: { items: [], total: 0 },
  });
  const [boardPages, setBoardPages] = useState<Record<BoardStatus, number>>({ todo: 1, doing: 1, done: 1 });
  const [loading, setLoading] = useState(true);
  const [fetching, setFetching] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const defaultAssignee = meta?.current_user.id ? String(meta.current_user.id) : "all";
  const [projectId, setProjectId] = useState("all");
  const [status, setStatus] = useState("all");
  const [priority, setPriority] = useState("all");
  // 默认只展示当前登录成员负责的任务
  const [assignee, setAssignee] = useState<string>(() => defaultAssignee);
  const [query, setQuery] = useState("");
  const debouncedQuery = useDebounced(query, 240);
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(20);

  const [projects, setProjects] = useState<{ id: number; name: string }[]>([]);
  useEffect(() => {
    api.projects
      .list()
      .then((res) => setProjects(res.items.map((p) => ({ id: p.id, name: p.name }))))
      .catch(() => setProjects([]));
  }, [version]);

  useEffect(() => {
    window.localStorage.setItem("pms.taskView", view);
  }, [view]);

  const load = useCallback(async () => {
    setFetching(true);
    try {
      const base = {
        project_id: projectId === "all" ? undefined : Number(projectId),
        priority: priority === "all" ? undefined : priority,
        assignee: assignee === "all" ? undefined : assignee,
        q: debouncedQuery.trim() || undefined,
      };
      if (view === "board") {
        // 看板各列按状态分别查询、独立分页，只有当前列本页排满才需要第二页
        const results = await Promise.all(
          COLUMNS.map((col) =>
            api.tasks.list({
              ...base,
              status: col.status,
              order_by: "due",
              limit: pageSize,
              offset: (boardPages[col.status] - 1) * pageSize,
            }),
          ),
        );
        const next: Record<BoardStatus, { items: Task[]; total: number }> = {
          todo: { items: [], total: 0 },
          doing: { items: [], total: 0 },
          done: { items: [], total: 0 },
        };
        COLUMNS.forEach((col, i) => {
          next[col.status] = { items: results[i].items, total: results[i].total };
        });
        setBoard(next);
      } else {
        const res = await api.tasks.list({
          ...base,
          status: status === "all" ? undefined : status,
          order_by: "updated",
          limit: pageSize,
          offset: (page - 1) * pageSize,
        });
        setItems(res.items);
        setTotal(res.total);
      }
      setError(null);
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setLoading(false);
      setFetching(false);
    }
  }, [projectId, status, priority, assignee, debouncedQuery, view, page, pageSize, boardPages]);

  useEffect(() => {
    void load();
  }, [load, version]);

  useEffect(() => {
    setPage(1);
    setBoardPages((prev) => (prev.todo === 1 && prev.doing === 1 && prev.done === 1 ? prev : { todo: 1, doing: 1, done: 1 }));
  }, [projectId, status, priority, assignee, debouncedQuery, view]);

  const pages = Math.max(1, Math.ceil(total / pageSize));
  useEffect(() => {
    if (page > pages) setPage(pages);
  }, [page, pages]);

  // 看板某列总数减少后，把超出范围的页码收敛回最后一页
  useEffect(() => {
    if (view !== "board") return;
    setBoardPages((prev) => {
      const next = { ...prev };
      let changed = false;
      for (const col of COLUMNS) {
        const max = Math.max(1, Math.ceil(board[col.status].total / pageSize));
        if (next[col.status] > max) {
          next[col.status] = max;
          changed = true;
        }
      }
      return changed ? next : prev;
    });
  }, [view, board, pageSize]);

  const [dragTaskId, setDragTaskId] = useState<number | null>(null);
  const [dragOver, setDragOver] = useState<BoardStatus | null>(null);

  const moveTask = async (taskId: number, to: BoardStatus) => {
    const from = COLUMNS.find((c) => board[c.status].items.some((t) => t.id === taskId))?.status;
    if (!from || from === to) return;
    const task = board[from].items.find((t) => t.id === taskId);
    if (!task) return;
    const snapshot = board;
    setBoard((prev) => ({
      ...prev,
      [from]: { items: prev[from].items.filter((t) => t.id !== taskId), total: Math.max(0, prev[from].total - 1) },
      [to]: { items: [{ ...task, status: to }, ...prev[to].items], total: prev[to].total + 1 },
    }));
    try {
      await api.tasks.update(taskId, { status: to });
      toast(`已移至「${COLUMNS.find((c) => c.status === to)?.label}」`);
      invalidate();
    } catch (err) {
      setBoard(snapshot);
      toast(errorMessage(err), "error");
    }
  };

  const projectOptions = useMemo(() => [{ value: "all", label: "全部项目" }, ...projects.map((p) => ({ value: String(p.id), label: p.name }))], [projects]);
  const statusOptions = useMemo(() => [{ value: "all", label: "全部状态" }, ...(meta?.enums?.task_status ?? []).map((v) => ({ value: v, label: labelOf(meta, "task_status", v) }))], [meta]);
  const priorityOptions = useMemo(() => [{ value: "all", label: "全部优先级" }, ...(meta?.enums?.priority ?? []).map((v) => ({ value: v, label: labelOf(meta, "priority", v) }))], [meta]);
  const assigneeOptions = useMemo(
    () => [{ value: "all", label: "全部负责人" }, ...(meta?.users ?? []).map((u) => ({ value: String(u.id), label: u.name + (u.is_ai ? "（AI）" : "") }))],
    [meta],
  );

  const hasFilters = projectId !== "all" || status !== "all" || priority !== "all" || assignee !== defaultAssignee || query.trim() !== "";
  const resetFilters = () => {
    setProjectId("all");
    setStatus("all");
    setPriority("all");
    setAssignee(defaultAssignee);
    setQuery("");
    setPage(1);
  };
  const newTaskDefaults = () => (projectId !== "all" ? { project_id: Number(projectId) } : undefined);
  const aiAuto = () => navigate("/ai?prompt=" + encodeURIComponent("读取分配给 AI 的任务并自动完成") + "&auto=1");

  return (
    <div className="page-scroll">
      <div className="page">
        <div className="page-header">
          <div className="page-header-main">
            <h1 className="page-title">任务</h1>
            <p className="page-subtitle">默认展示当前登录成员负责的任务（可切换负责人查看全部）；指派给「AI 助手」后，可在对话框里让 AI 读取并自动完成。</p>
          </div>
          <div className="page-actions">
            <Button variant="secondary" size="small" iconLeft={<Sparkles size={14} />} onClick={aiAuto}>
              让 AI 自动完成
            </Button>
            <Button variant="primary" size="small" iconLeft={<Plus size={14} />} onClick={() => openForm("task", { defaults: newTaskDefaults() })}>
              新建任务
            </Button>
          </div>
        </div>

        <div className="toolbar">
          <div className="toolbar-left">
            <SelectField className="toolbar-select" value={projectId} onChange={setProjectId} options={projectOptions} placeholder="全部项目" />
            {view === "list" && <SelectField className="toolbar-select" value={status} onChange={setStatus} options={statusOptions} placeholder="全部状态" />}
            <SelectField className="toolbar-select" value={priority} onChange={setPriority} options={priorityOptions} placeholder="全部优先级" />
            <SelectField className="toolbar-select" value={assignee} onChange={setAssignee} options={assigneeOptions} placeholder="全部负责人" />
            {hasFilters && (
              <button type="button" className="text-link" onClick={resetFilters}>
                清除筛选
              </button>
            )}
          </div>
          <div className="toolbar-right">
            {fetching && <Spinner size={13} />}
            <div className="toolbar-search">
              <Search size={14} />
              <Input value={query} onChange={(e) => setQuery(e.target.value)} placeholder="搜索任务标题、描述…" aria-label="搜索任务" />
            </div>
            <div className="view-toggle" role="group" aria-label="视图切换">
              <button type="button" className={view === "board" ? "active" : ""} title="看板视图" aria-label="看板视图" onClick={() => setView("board")}>
                <Columns3 size={15} />
              </button>
              <button type="button" className={view === "list" ? "active" : ""} title="列表视图" aria-label="列表视图" onClick={() => setView("list")}>
                <ListIcon size={15} />
              </button>
            </div>
          </div>
        </div>

        {loading ? (
          <PageLoading rows={4} />
        ) : error ? (
          <ErrorBlock message={error} onRetry={() => void load()} />
        ) : view === "board" ? (
          <div className="task-board-wrap">
            <div className="task-board">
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
                    <span className="col-count">{board[col.status].total}</span>
                    <button
                      type="button"
                      className="col-add"
                      title={`新建${col.label}任务`}
                      aria-label={`新建${col.label}任务`}
                      onClick={() => openForm("task", { defaults: { ...(newTaskDefaults() ?? {}), status: col.status } })}
                    >
                      <Plus size={14} />
                    </button>
                  </div>
                  <div className="board-col-body">
                    {board[col.status].items.length === 0 ? (
                      <div className="col-empty">{hasFilters ? "当前筛选下没有任务" : col.empty}</div>
                    ) : (
                      board[col.status].items.map((task) => (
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
                  {board[col.status].total > pageSize && (
                    <div className="board-col-foot">
                      <Pager
                        compact
                        page={boardPages[col.status]}
                        pageSize={pageSize}
                        total={board[col.status].total}
                        itemLabel="个任务"
                        onPageChange={(p) => setBoardPages((prev) => ({ ...prev, [col.status]: p }))}
                        onPageSizeChange={(n) => {
                          setPageSize(n);
                          setPage(1);
                          setBoardPages({ todo: 1, doing: 1, done: 1 });
                        }}
                      />
                    </div>
                  )}
                </div>
              ))}
            </div>
          </div>
        ) : (
          <div className="table-card">
            {items.length === 0 ? (
              <EmptyState
                icon={<SquareCheckBig size={20} />}
                title={hasFilters ? "没有符合条件的任务" : "还没有任务"}
                description={hasFilters ? "试试清除部分筛选条件，或者换一个关键词。" : "可以直接新建任务，也可以把一条需求拆解成多个可执行任务。"}
                action={
                  hasFilters ? (
                    <Button variant="secondary" size="small" onClick={resetFilters}>
                      清除筛选
                    </Button>
                  ) : (
                    <Button variant="primary" size="small" iconLeft={<Plus size={14} />} onClick={() => openForm("task", { defaults: newTaskDefaults() })}>
                      新建任务
                    </Button>
                  )
                }
              />
            ) : (
              <>
                <div className="table-scroll">
                  <table className="data-table">
                    <thead>
                      <tr>
                        <th style={{ width: 88 }}>编号</th>
                        <th>任务标题</th>
                        <th style={{ width: 150 }}>项目</th>
                        <th style={{ width: 102 }}>状态</th>
                        <th style={{ width: 86 }}>优先级</th>
                        <th style={{ width: 112 }}>负责人</th>
                        <th style={{ width: 94 }}>截止</th>
                        <th style={{ width: 82 }}>工时</th>
                        <th style={{ width: 92 }}>更新时间</th>
                      </tr>
                    </thead>
                    <tbody>
                      {items.map((t) => {
                        const d = dueInfo(t.due_date);
                        const done = t.status === "done" || t.status === "cancelled";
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
                              <ProjectTag project={t.project} showName />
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
                              <span className={done ? "cell-due-normal" : d.tone === "overdue" ? "cell-due-overdue" : d.tone === "today" ? "cell-due-today" : "cell-due-normal"}>
                                {t.due_date ? (done ? fmtDate(t.due_date) : d.tone === "normal" ? fmtDate(t.due_date) : d.text) : "—"}
                              </span>
                            </td>
                            <td>
                              <span className="code code-light">
                                {t.consumed_hours}/{t.estimate_hours}h
                              </span>
                            </td>
                            <td>
                              <span className="muted" style={{ fontSize: 11.5 }}>{timeAgo(t.updated_at)}</span>
                            </td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </div>
                <Pager
                  page={page}
                  pageSize={pageSize}
                  total={total}
                  itemLabel="个任务"
                  onPageChange={setPage}
                  onPageSizeChange={(n) => {
                    setPageSize(n);
                    setPage(1);
                  }}
                />
              </>
            )}
          </div>
        )}
      </div>
    </div>
  );
}
