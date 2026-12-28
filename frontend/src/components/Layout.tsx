import { useEffect, useRef, useState } from "react";
import { NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import {
  BookOpen,
  Braces,
  Bug as BugIcon,
  ChevronDown,
  FolderKanban,
  FolderPlus,
  LayoutDashboard,
  Plus,
  Search,
  Sparkles,
  SquareCheckBig,
} from "lucide-react";
import { Button } from "@openuidev/react-ui";
import { useApp } from "../lib/store";
import { Avatar } from "./ui";

const NAV_MAIN = [
  { to: "/", label: "个人看板", icon: LayoutDashboard, end: true },
  { to: "/projects", label: "项目", icon: FolderKanban },
  { to: "/requirements", label: "需求", icon: BookOpen },
  { to: "/tasks", label: "任务", icon: SquareCheckBig },
  { to: "/bugs", label: "BUG", icon: BugIcon },
];

function currentLabel(pathname: string): string {
  if (pathname === "/") return "个人看板";
  if (pathname.startsWith("/projects")) return pathname === "/projects" ? "项目" : "项目详情";
  if (pathname.startsWith("/requirements")) return "需求";
  if (pathname.startsWith("/tasks")) return "任务";
  if (pathname.startsWith("/bugs")) return "BUG";
  if (pathname.startsWith("/ai")) return "AI 助手";
  return "页面";
}

function BrandMark({ size = 20 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 64 64" fill="none" aria-hidden="true">
      <path
        d="M13 39.5c7.5-1.2 13.8-4.2 19-9 5.2-4.8 9-11 11.5-18.5 1.3 8.6.3 15.7-3 21.5 4.2 1.2 7.5 3.3 10 6.3-8.7-.6-15.9.3-21.6 2.7-3.5-1.4-8.1-2.4-13.9-3z"
        fill="#F5F2E9"
      />
      <path d="M22 48.5c7-.5 12.8-1.8 17.5-4" stroke="#E8A86B" strokeWidth="3.4" strokeLinecap="round" />
    </svg>
  );
}

export function Layout() {
  const { meta, aiStatus, setCommandOpen, openForm } = useApp();
  const location = useLocation();
  const navigate = useNavigate();
  const [newOpen, setNewOpen] = useState(false);
  const newRef = useRef<HTMLDivElement>(null);
  const me = meta?.current_user;
  const memberCount = meta?.users.length ?? 0;
  const projectMatch = location.pathname.match(/^\/projects\/(\d+)$/);
  const defaultProjectId = projectMatch ? Number(projectMatch[1]) : undefined;

  // 快捷键：Ctrl/Cmd + K 打开全局搜索
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setCommandOpen(true);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [setCommandOpen]);

  // 点击外部关闭「新建」菜单
  useEffect(() => {
    if (!newOpen) return;
    const onDown = (e: MouseEvent) => {
      if (newRef.current && !newRef.current.contains(e.target as Node)) setNewOpen(false);
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setNewOpen(false);
    };
    document.addEventListener("mousedown", onDown);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onDown);
      document.removeEventListener("keydown", onKey);
    };
  }, [newOpen]);

  useEffect(() => {
    setNewOpen(false);
  }, [location.pathname, location.search]);

  const createEntity = (type: "project" | "requirement" | "task" | "bug") => {
    setNewOpen(false);
    if (type !== "project" && defaultProjectId) openForm(type, { defaults: { project_id: defaultProjectId } });
    else openForm(type);
  };

  const label = currentLabel(location.pathname);

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <div className="brand">
          <span className="brand-mark">
            <BrandMark />
          </span>
          <span className="brand-text">
            <span className="brand-name">轻舟</span>
            <span className="brand-sub">PMS · 项目管理</span>
          </span>
        </div>

        <div className="workspace-chip">
          <span className="ws-glyph">轻</span>
          <span className="ws-text">
            <span className="ws-name">轻舟工作区</span>
            <span className="ws-sub">{memberCount} 位成员 · 1 个 AI 成员</span>
          </span>
        </div>

        <div className="nav-section">工作台</div>
        <nav aria-label="主导航">
          {NAV_MAIN.map((item) => {
            const Icon = item.icon;
            return (
              <NavLink key={item.to} to={item.to} end={item.end} className={({ isActive }) => `nav-item ${isActive ? "active" : ""}`} title={item.label}>
                <Icon />
                <span>{item.label}</span>
              </NavLink>
            );
          })}
          <div className="nav-section">智能</div>
          <NavLink to="/ai" className={({ isActive }) => `nav-item nav-item-ai ${isActive ? "active" : ""}`} title="AI 助手">
            <Sparkles />
            <span>AI 助手</span>
            <span className="nav-extra">Agent</span>
          </NavLink>
        </nav>

        <div className="sidebar-spacer" />

        <button type="button" className="ai-mini" onClick={() => navigate("/ai")} style={{ textAlign: "left", cursor: "pointer" }} aria-label="打开 AI 助手">
          <div className="ai-mini-top">
            <Sparkles size={14} />
            <span>小舟 · AI 助手</span>
          </div>
          <div className="ai-mini-status">
            <span className={`status-dot ${aiStatus?.mode === "llm" ? "" : "local"}`} />
            <span>{aiStatus ? (aiStatus.mode === "llm" ? `${aiStatus.model} 已就绪` : "本地模式 · 无需 API Key") : "正在检查状态…"}</span>
          </div>
          <p>在对话框里澄清需求、拆解任务，或让 AI 直接完成任务。</p>
          <div className="ai-mini-cta">
            打开对话框 <span aria-hidden="true">→</span>
          </div>
        </button>

        <div className="sidebar-user">
          <Avatar user={me} size="md" />
          <div className="sidebar-user-info">
            <span className="sidebar-user-name">{me?.name ?? "—"}</span>
            <span className="sidebar-user-role">{me?.role ?? ""}</span>
          </div>
        </div>
      </aside>

      <div className="main-area">
        <header className="topbar">
          <div className="topbar-left">
            <span>轻舟工作区</span>
            <span className="topbar-crumb-sep">/</span>
            <span className="topbar-crumb-cur">{label}</span>
          </div>
          <div className="topbar-right">
            <button type="button" className="search-trigger" onClick={() => setCommandOpen(true)} aria-label="搜索或询问小舟">
              <Search size={14} />
              <span>搜索项目、需求、任务、BUG…</span>
              <kbd>Ctrl K</kbd>
            </button>
            <a className="topbar-icon-link" href="/docs" target="_blank" rel="noreferrer" title="REST API 文档（Swagger）" aria-label="REST API 文档">
              <Braces size={16} />
            </a>
            <div className="new-wrap" ref={newRef}>
              <Button variant="primary" size="small" iconLeft={<Plus size={15} />} iconRight={<ChevronDown size={13} />} onClick={() => setNewOpen((v) => !v)} aria-expanded={newOpen}>
                新建
              </Button>
              {newOpen && (
                <div className="new-menu" role="menu">
                  <button type="button" className="new-menu-item" role="menuitem" onClick={() => createEntity("requirement")}>
                    <span className="new-menu-icon tone-accent">
                      <BookOpen size={14} />
                    </span>
                    <span className="new-menu-text">
                      <span className="new-menu-title">新建需求</span>
                      <span className="new-menu-sub">记录并关联到项目</span>
                    </span>
                  </button>
                  <button type="button" className="new-menu-item" role="menuitem" onClick={() => createEntity("task")}>
                    <span className="new-menu-icon tone-blue">
                      <SquareCheckBig size={14} />
                    </span>
                    <span className="new-menu-text">
                      <span className="new-menu-title">新建任务</span>
                      <span className="new-menu-sub">可执行、可验收、可交给 AI</span>
                    </span>
                  </button>
                  <button type="button" className="new-menu-item" role="menuitem" onClick={() => createEntity("bug")}>
                    <span className="new-menu-icon tone-red">
                      <BugIcon size={14} />
                    </span>
                    <span className="new-menu-text">
                      <span className="new-menu-title">提交 BUG</span>
                      <span className="new-menu-sub">记录现象、步骤与环境</span>
                    </span>
                  </button>
                  <button type="button" className="new-menu-item" role="menuitem" onClick={() => createEntity("project")}>
                    <span className="new-menu-icon tone-amber">
                      <FolderPlus size={14} />
                    </span>
                    <span className="new-menu-text">
                      <span className="new-menu-title">新建项目</span>
                      <span className="new-menu-sub">开启新的工作空间</span>
                    </span>
                  </button>
                  <div className="new-menu-sep" />
                  <button
                    type="button"
                    className="new-menu-item"
                    role="menuitem"
                    onClick={() => {
                      setNewOpen(false);
                      navigate("/ai?prompt=" + encodeURIComponent("帮我澄清一个新需求") + "&auto=1");
                    }}
                  >
                    <span className="new-menu-icon tone-ink">
                      <Sparkles size={14} />
                    </span>
                    <span className="new-menu-text">
                      <span className="new-menu-title">AI 需求澄清</span>
                      <span className="new-menu-sub">从一句模糊想法开始</span>
                    </span>
                  </button>
                </div>
              )}
            </div>
          </div>
        </header>
        <Outlet />
      </div>
    </div>
  );
}
