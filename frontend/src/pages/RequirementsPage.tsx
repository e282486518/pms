import { useCallback, useEffect, useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import { BookOpen, Plus, Search, Sparkles } from "lucide-react";
import { Button, Input } from "@openuidev/react-ui";
import { api } from "../lib/api";
import { errorMessage, useApp } from "../lib/store";
import { useDebounced, useOpenFromQuery } from "../lib/hooks";
import { labelOf, parseChecklist, timeAgo } from "../lib/format";
import type { Requirement } from "../lib/types";
import { Avatar, EmptyState, ErrorBlock, PageLoading, Pager, PriorityLabel, ProjectTag, SelectField, Spinner, StatusPill } from "../components/ui";

export function RequirementsPage() {
  const { version, meta, openForm, openDrawer } = useApp();
  const navigate = useNavigate();
  useOpenFromQuery("requirement");

  const [items, setItems] = useState<Requirement[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [fetching, setFetching] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const defaultAssignee = meta?.current_user.id ? String(meta.current_user.id) : "all";
  const [projectId, setProjectId] = useState("all");
  const [status, setStatus] = useState("all");
  const [priority, setPriority] = useState("all");
  // 默认只展示当前登录成员负责的需求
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

  const load = useCallback(async () => {
    setFetching(true);
    try {
      const res = await api.requirements.list({
        project_id: projectId === "all" ? undefined : Number(projectId),
        status: status === "all" ? undefined : status,
        priority: priority === "all" ? undefined : priority,
        assignee: assignee === "all" ? undefined : assignee,
        q: debouncedQuery.trim() || undefined,
        limit: pageSize,
        offset: (page - 1) * pageSize,
      });
      setItems(res.items);
      setTotal(res.total);
      setError(null);
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setLoading(false);
      setFetching(false);
    }
  }, [projectId, status, priority, assignee, debouncedQuery, page, pageSize]);

  useEffect(() => {
    void load();
  }, [load, version]);

  // 筛选条件变化时回到第一页
  useEffect(() => {
    setPage(1);
  }, [projectId, status, priority, assignee, debouncedQuery]);

  const pages = Math.max(1, Math.ceil(total / pageSize));
  useEffect(() => {
    if (page > pages) setPage(pages);
  }, [page, pages]);

  const projectOptions = useMemo(() => [{ value: "all", label: "全部项目" }, ...projects.map((p) => ({ value: String(p.id), label: p.name }))], [projects]);
  const statusOptions = useMemo(() => [{ value: "all", label: "全部状态" }, ...(meta?.enums?.requirement_status ?? []).map((v) => ({ value: v, label: labelOf(meta, "requirement_status", v) }))], [meta]);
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

  return (
    <div className="page-scroll">
      <div className="page">
        <div className="page-header">
          <div className="page-header-main">
            <h1 className="page-title">需求</h1>
            <p className="page-subtitle">默认展示当前登录成员负责的需求（可切换负责人查看全部）；记录想法、澄清范围与验收标准，确认后可交给 AI 拆解为任务。当前 {total} 条结果。</p>
          </div>
          <div className="page-actions">
            <Button variant="secondary" size="small" iconLeft={<Sparkles size={14} />} onClick={() => navigate("/ai?prompt=" + encodeURIComponent("帮我澄清一个新需求") + "&auto=1")}>
              AI 需求澄清
            </Button>
            <Button variant="primary" size="small" iconLeft={<Plus size={14} />} onClick={() => openForm("requirement")}>
              新建需求
            </Button>
          </div>
        </div>

        <div className="toolbar">
          <div className="toolbar-left">
            <SelectField className="toolbar-select" value={projectId} onChange={setProjectId} options={projectOptions} placeholder="全部项目" />
            <SelectField className="toolbar-select" value={status} onChange={setStatus} options={statusOptions} placeholder="全部状态" />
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
              <Input value={query} onChange={(e) => setQuery(e.target.value)} placeholder="搜索需求标题或描述…" aria-label="搜索需求" />
            </div>
          </div>
        </div>

        {loading ? (
          <PageLoading rows={4} />
        ) : error ? (
          <ErrorBlock message={error} onRetry={() => void load()} />
        ) : (
          <div className="table-card">
            {items.length === 0 ? (
              <EmptyState
                icon={<BookOpen size={20} />}
                title={hasFilters ? "没有符合条件的需求" : "还没有需求"}
                description={hasFilters ? "试试清除部分筛选条件，或者换一个关键词。" : "可以先记录一条需求；也可以让 AI 助手通过几个问题帮你把模糊想法澄清成结构化需求。"}
                action={
                  hasFilters ? (
                    <Button variant="secondary" size="small" onClick={resetFilters}>
                      清除筛选
                    </Button>
                  ) : (
                    <Button variant="primary" size="small" iconLeft={<Plus size={14} />} onClick={() => openForm("requirement")}>
                      新建需求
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
                        <th style={{ width: 84 }}>编号</th>
                        <th>需求标题</th>
                        <th style={{ width: 150 }}>项目</th>
                        <th style={{ width: 102 }}>状态</th>
                        <th style={{ width: 86 }}>优先级</th>
                        <th style={{ width: 112 }}>负责人</th>
                        <th style={{ width: 104 }}>任务进度</th>
                        <th style={{ width: 94 }}>更新时间</th>
                      </tr>
                    </thead>
                    <tbody>
                      {items.map((r) => {
                        const pct = r.task_total ? Math.round((r.task_done / r.task_total) * 100) : 0;
                        const acCount = parseChecklist(r.acceptance_criteria).length;
                        return (
                          <tr key={r.id} onClick={() => openDrawer("requirement", r.id)}>
                            <td>
                              <span className="code">REQ-{r.id}</span>
                            </td>
                            <td>
                              <div className="cell-main">
                                <span className="cell-title">{r.title}</span>
                                <span className="cell-sub">
                                  {labelOf(meta, "requirement_category", r.category)}
                                  {r.source ? ` · ${r.source}` : ""} · {acCount > 0 ? `${acCount} 条验收标准` : "待补充验收标准"}
                                </span>
                              </div>
                            </td>
                            <td>
                              <ProjectTag project={r.project} showName />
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
                                  <span className="progress" style={{ width: 42 }}>
                                    <span className="progress-bar" style={{ display: "block", width: `${pct}%` }} />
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
                        );
                      })}
                    </tbody>
                  </table>
                </div>
                <Pager
                  page={page}
                  pageSize={pageSize}
                  total={total}
                  itemLabel="条需求"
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
