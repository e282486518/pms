import { useCallback, useEffect, useMemo, useState } from "react";
import { Bug as BugIcon, CheckCircle2, CircleAlert, Flame, Plus, Search, ShieldCheck } from "lucide-react";
import { Button, Input } from "@openuidev/react-ui";
import { api } from "../lib/api";
import { errorMessage, useApp } from "../lib/store";
import { useDebounced, useOpenFromQuery } from "../lib/hooks";
import { labelOf, timeAgo } from "../lib/format";
import type { Bug } from "../lib/types";
import { Avatar, EmptyState, ErrorBlock, PageLoading, Pager, PriorityLabel, SelectField, Spinner, StatusPill } from "../components/ui";

export function BugsPage() {
  const { version, meta, openForm, openDrawer } = useApp();
  useOpenFromQuery("bug");

  const [items, setItems] = useState<Bug[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [fetching, setFetching] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const defaultAssignee = meta?.current_user.id ? String(meta.current_user.id) : "all";
  const [projectId, setProjectId] = useState("all");
  const [status, setStatus] = useState("all");
  const [severity, setSeverity] = useState("all");
  // 默认只展示当前登录成员负责的 BUG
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
      const res = await api.bugs.list({
        project_id: projectId === "all" ? undefined : Number(projectId),
        status: status === "all" ? undefined : status,
        severity: severity === "all" ? undefined : severity,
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
  }, [projectId, status, severity, assignee, debouncedQuery, page, pageSize]);

  useEffect(() => {
    void load();
  }, [load, version]);

  useEffect(() => {
    setPage(1);
  }, [projectId, status, severity, assignee, debouncedQuery]);

  const pages = Math.max(1, Math.ceil(total / pageSize));
  useEffect(() => {
    if (page > pages) setPage(pages);
  }, [page, pages]);

  const stats = useMemo(() => {
    const open = items.filter((b) => b.status === "open" || b.status === "confirmed");
    return {
      open: open.length,
      critical: open.filter((b) => b.severity === "blocker" || b.severity === "critical").length,
      resolved: items.filter((b) => b.status === "resolved").length,
      closed: items.filter((b) => b.status === "closed").length,
    };
  }, [items]);

  const projectOptions = useMemo(() => [{ value: "all", label: "全部项目" }, ...projects.map((p) => ({ value: String(p.id), label: p.name }))], [projects]);
  const statusOptions = useMemo(() => [{ value: "all", label: "全部状态" }, ...(meta?.enums?.bug_status ?? []).map((v) => ({ value: v, label: labelOf(meta, "bug_status", v) }))], [meta]);
  const severityOptions = useMemo(() => [{ value: "all", label: "全部严重程度" }, ...(meta?.enums?.bug_severity ?? []).map((v) => ({ value: v, label: labelOf(meta, "bug_severity", v) }))], [meta]);
  const assigneeOptions = useMemo(
    () => [{ value: "all", label: "全部负责人" }, ...(meta?.users ?? []).map((u) => ({ value: String(u.id), label: u.name + (u.is_ai ? "（AI）" : "") }))],
    [meta],
  );

  const hasFilters = projectId !== "all" || status !== "all" || severity !== "all" || assignee !== defaultAssignee || query.trim() !== "";
  const resetFilters = () => {
    setProjectId("all");
    setStatus("all");
    setSeverity("all");
    setAssignee(defaultAssignee);
    setQuery("");
    setPage(1);
  };

  return (
    <div className="page-scroll">
      <div className="page">
        <div className="page-header">
          <div className="page-header-main">
            <h1 className="page-title">BUG</h1>
            <p className="page-subtitle">默认展示当前登录成员负责的 BUG（可切换负责人查看全部）；记录现象、复现步骤与环境，跟完「确认 → 解决 → 关闭」的每一步。当前 {total} 个结果。</p>
          </div>
          <div className="page-actions">
            <Button variant="primary" size="small" iconLeft={<Plus size={14} />} onClick={() => openForm("bug")}>
              提交 BUG
            </Button>
          </div>
        </div>

        <div className="mini-stats">
          <div className="mini-stat">
            <span className="mini-stat-icon tone-red">
              <CircleAlert size={15} />
            </span>
            <div className="mini-stat-body">
              <span className="mini-stat-value">{stats.open}</span>
              <span className="mini-stat-label">未关闭</span>
            </div>
          </div>
          <div className="mini-stat">
            <span className="mini-stat-icon tone-amber">
              <Flame size={15} />
            </span>
            <div className="mini-stat-body">
              <span className="mini-stat-value">{stats.critical}</span>
              <span className="mini-stat-label">严重 / 致命未关闭</span>
            </div>
          </div>
          <div className="mini-stat">
            <span className="mini-stat-icon tone-blue">
              <ShieldCheck size={15} />
            </span>
            <div className="mini-stat-body">
              <span className="mini-stat-value">{stats.resolved}</span>
              <span className="mini-stat-label">待验证已解决</span>
            </div>
          </div>
          <div className="mini-stat">
            <span className="mini-stat-icon tone-green">
              <CheckCircle2 size={15} />
            </span>
            <div className="mini-stat-body">
              <span className="mini-stat-value">{stats.closed}</span>
              <span className="mini-stat-label">已关闭</span>
            </div>
          </div>
        </div>

        <div className="toolbar">
          <div className="toolbar-left">
            <SelectField className="toolbar-select" value={projectId} onChange={setProjectId} options={projectOptions} placeholder="全部项目" />
            <SelectField className="toolbar-select" value={status} onChange={setStatus} options={statusOptions} placeholder="全部状态" />
            <SelectField className="toolbar-select" value={severity} onChange={setSeverity} options={severityOptions} placeholder="全部严重程度" />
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
              <Input value={query} onChange={(e) => setQuery(e.target.value)} placeholder="搜索 BUG 标题、现象、步骤…" aria-label="搜索 BUG" />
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
                icon={<BugIcon size={20} />}
                title={hasFilters ? "没有符合条件的 BUG" : "暂无 BUG"}
                description={hasFilters ? "试试清除部分筛选条件，或者换一个关键词。" : "当前没有登记缺陷。提交 BUG 时可以写清复现步骤、环境与严重程度。"}
                action={
                  hasFilters ? (
                    <Button variant="secondary" size="small" onClick={resetFilters}>
                      清除筛选
                    </Button>
                  ) : (
                    <Button variant="primary" size="small" iconLeft={<Plus size={14} />} onClick={() => openForm("bug")}>
                      提交 BUG
                    </Button>
                  )
                }
              />
            ) : (
              <>
                <div className="table-scroll">
                  <table className="data-table" style={{ minWidth: 900 }}>
                    <thead>
                      <tr>
                        <th style={{ width: 84 }}>编号</th>
                        <th>BUG 标题</th>
                        <th style={{ width: 98 }}>严重程度</th>
                        <th style={{ width: 92 }}>状态</th>
                        <th style={{ width: 84 }}>优先级</th>
                        <th style={{ width: 112 }}>负责人</th>
                        <th style={{ width: 100 }}>提交人</th>
                        <th style={{ width: 96 }}>更新时间</th>
                      </tr>
                    </thead>
                    <tbody>
                      {items.map((b) => (
                        <tr key={b.id} onClick={() => openDrawer("bug", b.id)}>
                          <td>
                            <span className="code">BUG-{b.id}</span>
                          </td>
                          <td>
                            <div className="cell-main">
                              <span className="cell-title">{b.title}</span>
                              <span className="cell-sub">
                                {b.project?.name ?? "—"}
                                {b.requirement ? ` · REQ-${b.requirement.id}` : ""}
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
                            <PriorityLabel priority={b.priority} />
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
                <Pager
                  page={page}
                  pageSize={pageSize}
                  total={total}
                  itemLabel="个 BUG"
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
