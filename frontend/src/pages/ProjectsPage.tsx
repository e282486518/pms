import { useCallback, useEffect, useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import { ArrowRight, FolderKanban, FolderPlus, Plus, Search } from "lucide-react";
import { Button } from "@openuidev/react-ui/Button";
import { Input } from "@openuidev/react-ui/Input";
import { api } from "../lib/api";
import { errorMessage, useApp } from "../lib/store";
import { dueInfo, fmtDate, labelOf } from "../lib/format";
import type { Project } from "../lib/types";
import { Avatar, EmptyState, ErrorBlock, PageLoading, StatusPill } from "../components/ui";

const FILTERS = [
  { value: "all", label: "全部" },
  { value: "active", label: "进行中" },
  { value: "planning", label: "规划中" },
  { value: "paused", label: "已暂停" },
  { value: "done", label: "已完成" },
];

export function ProjectsPage() {
  const { version, openForm, meta } = useApp();
  const navigate = useNavigate();
  const [projects, setProjects] = useState<Project[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [filter, setFilter] = useState("all");
  const [query, setQuery] = useState("");

  const load = useCallback(async () => {
    try {
      const res = await api.projects.list();
      setProjects(res.items);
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

  const counts = useMemo(() => {
    const map: Record<string, number> = { all: projects.length };
    for (const p of projects) map[p.status] = (map[p.status] ?? 0) + 1;
    return map;
  }, [projects]);

  const visible = useMemo(() => {
    const q = query.trim().toLowerCase();
    return projects.filter((p) => {
      if (filter !== "all" && p.status !== filter) return false;
      if (q && !`${p.name} ${p.key} ${p.description}`.toLowerCase().includes(q)) return false;
      return true;
    });
  }, [projects, filter, query]);

  const activeCount = counts.active ?? 0;

  return (
    <div className="page-scroll">
      <div className="page">
        <div className="page-header">
          <div className="page-header-main">
            <h1 className="page-title">项目</h1>
            <p className="page-subtitle">
              {activeCount > 0 ? `${activeCount} 个项目正在推进` : "还没有进行中的项目"}
              {projects.length > 0 ? ` · 共 ${projects.length} 个项目` : ""}，在同一个视图里跟踪需求、任务与缺陷。
            </p>
          </div>
          <div className="page-actions">
            <Button variant="primary" size="small" iconLeft={<Plus size={14} />} onClick={() => openForm("project")}>
              新建项目
            </Button>
          </div>
        </div>

        <div className="toolbar">
          <div className="toolbar-left">
            <div className="seg-tabs" role="tablist" aria-label="项目状态筛选">
              {FILTERS.map((f) => (
                <button key={f.value} type="button" role="tab" aria-selected={filter === f.value} className={`seg-tab ${filter === f.value ? "active" : ""}`} onClick={() => setFilter(f.value)}>
                  {f.label}
                  <span className="seg-count">{counts[f.value] ?? 0}</span>
                </button>
              ))}
            </div>
          </div>
          <div className="toolbar-right">
            <div className="toolbar-search">
              <Search size={14} />
              <Input value={query} onChange={(e) => setQuery(e.target.value)} placeholder="搜索项目名称、标识…" aria-label="搜索项目" />
            </div>
          </div>
        </div>

        {loading ? (
          <PageLoading rows={3} />
        ) : error ? (
          <ErrorBlock message={error} onRetry={() => void load()} />
        ) : visible.length === 0 ? (
          <div className="card">
            {projects.length === 0 ? (
              <EmptyState
                icon={<FolderKanban size={20} />}
                title="还没有项目"
                description="创建第一个项目，把需求、任务与 BUG 放进同一条工作流；也可以让 AI 助手帮你规划。"
                action={
                  <Button variant="primary" size="small" iconLeft={<FolderPlus size={14} />} onClick={() => openForm("project")}>
                    新建项目
                  </Button>
                }
              />
            ) : (
              <EmptyState icon={<Search size={20} />} title="没有符合条件的项目" description="换一个状态或关键词试试。" />
            )}
          </div>
        ) : (
          <div className="project-grid">
            {visible.map((p) => {
              const due = dueInfo(p.due_date);
              const overdue = p.due_date && due.tone === "overdue" && p.status !== "done";
              return (
                <article
                  key={p.id}
                  className="project-card"
                  style={{ ["--pc" as string]: p.color }}
                  onClick={() => navigate(`/projects/${p.id}`)}
                  role="button"
                  tabIndex={0}
                  onKeyDown={(e) => {
                    if (e.key === "Enter") navigate(`/projects/${p.id}`);
                  }}
                >
                  <div className="project-card-top">
                    <span className="project-glyph">{p.key.slice(0, 2)}</span>
                    <div className="project-card-heading">
                      <div className="project-card-name">{p.name}</div>
                      <div className="project-card-key">
                        <span className="code">{p.key}</span>
                        <span className="dot-sep">·</span>
                        <span>PRJ-{p.id}</span>
                      </div>
                    </div>
                    <StatusPill group="project_status" value={p.status} meta={meta} />
                  </div>
                  <p className="project-card-desc">{p.description || "还没有项目简介。"}</p>

                  <div className="project-progress-row">
                    <span>整体进度</span>
                    <span className="num">{p.stats.progress}%</span>
                  </div>
                  <div className="progress">
                    <div className="progress-bar" style={{ width: `${p.stats.progress}%` }} />
                  </div>

                  <div className="project-card-stats">
                    <span>
                      <b>{p.stats.requirements_total}</b>需求
                    </span>
                    <span>
                      <b>
                        {p.stats.tasks_done}/{p.stats.tasks_total}
                      </b>
                      任务
                    </span>
                    <span className={p.stats.bugs_open > 0 ? "bug-count" : ""}>
                      <b>{p.stats.bugs_open}</b>未关闭 BUG
                    </span>
                  </div>

                  <div className="project-card-foot">
                    <span className="project-card-person">
                      {p.owner ? (
                        <>
                          <Avatar user={p.owner} size="xs" /> {p.owner.name}
                        </>
                      ) : (
                        "未指定负责人"
                      )}
                    </span>
                    <span style={{ color: overdue ? "var(--red)" : undefined, fontWeight: overdue ? 600 : 400 }}>
                      {p.status === "done" ? "已收尾" : p.due_date ? (overdue ? `已逾期 ${Math.abs(due.diff ?? 0)} 天` : `截止 ${fmtDate(p.due_date, true)}`) : "未设截止"}
                    </span>
                    <span className="project-card-arrow">
                      <ArrowRight size={14} />
                    </span>
                  </div>
                </article>
              );
            })}
          </div>
        )}
      </div>
    </div>
  );
}
