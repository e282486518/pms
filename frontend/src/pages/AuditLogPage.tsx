import { useMemo, useState } from "react";
import { ScrollText, Search } from "lucide-react";
import { Button } from "@openuidev/react-ui/Button";
import { Input } from "@openuidev/react-ui/Input";
import { api } from "../lib/api";
import { useApp } from "../lib/store";
import { useDebounced, useServerPagedList } from "../lib/hooks";
import type { AuditLog, ListResponse } from "../lib/types";
import { EmptyState, ErrorBlock, NoAccessCard, PageLoading, Pager, SelectField, Spinner } from "../components/ui";

const FALLBACK_CATEGORIES: Record<string, string> = {
  auth: "登录与账号",
  user: "成员管理",
  project: "项目",
  requirement: "需求",
  task: "任务",
  bug: "BUG",
  comment: "评论",
  ai: "AI 助手",
  token: "API 令牌",
  upload: "上传",
  attachment: "附件",
  agent: "外部 Agent",
  other: "其他",
};

const CATEGORY_TONE: Record<string, string> = {
  auth: "pill-blue",
  user: "pill-purple",
  project: "pill-accent",
  requirement: "pill-blue",
  task: "pill-green",
  bug: "pill-red",
  comment: "pill-gray",
  ai: "pill-purple",
  token: "pill-amber",
  upload: "pill-blue",
  attachment: "pill-blue",
  agent: "pill-amber",
  other: "pill-gray",
};

function fullTime(iso: string): string {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}`;
}

export function AuditLogPage() {
  const { isAdmin } = useApp();
  if (!isAdmin) {
    return <NoAccessCard description="操作日志仅对管理员开放。普通成员无法查看审计记录，如有需要请联系团队管理员。" />;
  }
  return <AuditLogAdmin />;
}

function AuditLogAdmin() {
  const { version, meta } = useApp();
  const [category, setCategory] = useState("all");
  const [query, setQuery] = useState("");
  const debouncedQuery = useDebounced(query, 240);

  const list = useServerPagedList<ListResponse<AuditLog>>(
    ({ limit, offset }) =>
      api.auditLogs.list({
        category: category === "all" ? undefined : category,
        q: debouncedQuery.trim() || undefined,
        limit,
        offset,
      }),
    { resetKey: JSON.stringify([category, debouncedQuery]), reloadKey: version },
  );

  const categories = meta?.audit_categories ?? FALLBACK_CATEGORIES;
  const categoryOptions = useMemo(
    () => [{ value: "all", label: "全部分类" }, ...Object.entries(categories).map(([value, label]) => ({ value, label }))],
    [categories],
  );

  const hasFilters = category !== "all" || query.trim() !== "";
  const resetFilters = () => {
    setCategory("all");
    setQuery("");
  };

  return (
    <div className="page-scroll">
      <div className="page">
        <div className="page-header">
          <div className="page-header-main">
            <h1 className="page-title">操作日志</h1>
            <p className="page-subtitle">管理员审计视图：记录登录、项目 / 需求 / 任务 / BUG 变更、成员管理、模型设置、API 令牌与外部 Agent 操作，以及未被显式覆盖的写请求。仅管理员可见。当前 {list.total} 条记录。</p>
          </div>
          <div className="page-actions">
            <Button variant="secondary" size="small" onClick={list.reload}>
              刷新
            </Button>
          </div>
        </div>

        <div className="toolbar">
          <div className="toolbar-left">
            <SelectField className="toolbar-select" value={category} onChange={setCategory} options={categoryOptions} placeholder="全部分类" />
            {hasFilters && (
              <button type="button" className="text-link" onClick={resetFilters}>
                清除筛选
              </button>
            )}
          </div>
          <div className="toolbar-right">
            {list.fetching && <Spinner size={13} />}
            <div className="toolbar-search">
              <Search size={14} />
              <Input value={query} onChange={(e) => setQuery(e.target.value)} placeholder="搜索操作人、动作、详情或路径…" aria-label="搜索操作日志" />
            </div>
          </div>
        </div>

        {list.loading ? (
          <PageLoading rows={4} />
        ) : list.error ? (
          <ErrorBlock message={list.error} onRetry={list.reload} />
        ) : (
          <div className="table-card">
            {list.items.length === 0 ? (
              <EmptyState
                icon={<ScrollText size={20} />}
                title={hasFilters ? "没有符合条件的日志" : "暂无操作日志"}
                description={hasFilters ? "试试清除部分筛选条件，或者换一个关键词。" : "登录、业务操作与管理员操作都会记录在这里。"}
                action={
                  hasFilters ? (
                    <Button variant="secondary" size="small" onClick={resetFilters}>
                      清除筛选
                    </Button>
                  ) : undefined
                }
              />
            ) : (
              <>
                <div className="table-scroll">
                  <table className="data-table" style={{ minWidth: 1080 }}>
                    <thead>
                      <tr>
                        <th style={{ width: 150 }}>时间</th>
                        <th style={{ width: 104 }}>操作人</th>
                        <th style={{ width: 100 }}>分类</th>
                        <th style={{ width: 132 }}>动作</th>
                        <th>详情</th>
                        <th style={{ width: 190 }}>请求</th>
                        <th style={{ width: 110 }}>IP</th>
                        <th style={{ width: 82 }}>结果</th>
                      </tr>
                    </thead>
                    <tbody>
                      {list.items.map((entry) => (
                        <tr key={entry.id} style={{ cursor: "default" }}>
                          <td>
                            <span className="num" style={{ fontSize: 11.5, color: "var(--muted)" }} title={entry.created_at}>
                              {fullTime(entry.created_at)}
                            </span>
                          </td>
                          <td>
                            <div className="cell-main">
                              <span className="cell-title" style={{ fontWeight: 600 }}>{entry.user_name || "匿名 / 系统"}</span>
                              {entry.user_id != null && <span className="cell-sub">ID {entry.user_id}</span>}
                            </div>
                          </td>
                          <td>
                            <span className={`pill ${CATEGORY_TONE[entry.category] ?? "pill-gray"}`}>
                              <span className="pill-dot" />
                              {categories[entry.category] ?? entry.category}
                            </span>
                          </td>
                          <td>
                            <span style={{ color: "var(--ink-2)", fontWeight: 600 }}>{entry.action}</span>
                          </td>
                          <td>
                            <span
                              title={entry.detail}
                              style={{ display: "block", maxWidth: 340, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap", fontSize: 12, color: "var(--ink-2)" }}
                            >
                              {entry.detail || "—"}
                            </span>
                          </td>
                          <td>
                            {entry.method || entry.path ? (
                              <span className="row" style={{ gap: 5, minWidth: 0 }}>
                                {entry.method && <span className="code code-light">{entry.method}</span>}
                                <span className="muted" style={{ fontSize: 11, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap", maxWidth: 130 }} title={entry.path}>
                                  {entry.path || "—"}
                                </span>
                              </span>
                            ) : (
                              <span className="muted">—</span>
                            )}
                          </td>
                          <td>
                            <span className="num muted" style={{ fontSize: 11.5 }}>{entry.ip || "—"}</span>
                          </td>
                          <td>
                            {entry.status_code > 0 ? (
                              <span className={`code ${entry.status_code >= 400 ? "code-light" : "code-light"}`} style={entry.status_code >= 400 ? { color: "var(--red)" } : undefined}>
                                {entry.status_code}
                              </span>
                            ) : (
                              <span className="muted" title="业务操作已记录，响应状态见请求日志">—</span>
                            )}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
                <Pager
                  page={list.page}
                  pageSize={list.pageSize}
                  total={list.total}
                  itemLabel="条日志"
                  onPageChange={list.setPage}
                  onPageSizeChange={list.setPageSize}
                />
              </>
            )}
          </div>
        )}
      </div>
    </div>
  );
}
