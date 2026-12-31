import { useEffect, useRef, useState, type FormEvent } from "react";
import { NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import {
  AlertCircle,
  BookOpen,
  Braces,
  Bug as BugIcon,
  ChevronDown,
  FolderKanban,
  FolderPlus,
  LayoutDashboard,
  LogOut,
  Plus,
  ScrollText,
  Search,
  ShieldCheck,
  Sparkles,
  SquareCheckBig,
  UserCog,
  Users,
} from "lucide-react";
import { Button } from "@openuidev/react-ui/Button";
import { Input } from "@openuidev/react-ui/Input";
import { errorMessage, useApp } from "../lib/store";
import { Avatar, Field, Modal } from "./ui";
import { BrandMark } from "./Brand";
import { NotificationBell } from "./NotificationBell";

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
  if (pathname.startsWith("/users")) return "成员管理";
  if (pathname.startsWith("/audit-logs")) return "操作日志";
  return "页面";
}

export function Layout() {
  const { meta, aiStatus, me, isAdmin, setCommandOpen, openForm, logout, toast } = useApp();
  const location = useLocation();
  const navigate = useNavigate();
  const [newOpen, setNewOpen] = useState(false);
  const [userMenuOpen, setUserMenuOpen] = useState(false);
  const [profileOpen, setProfileOpen] = useState(false);
  const [loggingOut, setLoggingOut] = useState(false);
  const newRef = useRef<HTMLDivElement>(null);
  const userTriggerRef = useRef<HTMLButtonElement>(null);
  const userMenuRef = useRef<HTMLDivElement>(null);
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

  // 点击外部 / Esc 关闭用户菜单
  useEffect(() => {
    if (!userMenuOpen) return;
    const onDown = (e: MouseEvent) => {
      const target = e.target as Node;
      if (userTriggerRef.current?.contains(target) || userMenuRef.current?.contains(target)) return;
      setUserMenuOpen(false);
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setUserMenuOpen(false);
    };
    document.addEventListener("mousedown", onDown);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onDown);
      document.removeEventListener("keydown", onKey);
    };
  }, [userMenuOpen]);

  useEffect(() => {
    setNewOpen(false);
    setUserMenuOpen(false);
  }, [location.pathname, location.search]);

  const createEntity = (type: "project" | "requirement" | "task" | "bug") => {
    setNewOpen(false);
    if (type !== "project" && defaultProjectId) openForm(type, { defaults: { project_id: defaultProjectId } });
    else openForm(type);
  };

  const handleLogout = async () => {
    if (loggingOut) return;
    setLoggingOut(true);
    setUserMenuOpen(false);
    try {
      await logout();
    } catch (err) {
      toast(errorMessage(err), "error");
    } finally {
      setLoggingOut(false);
    }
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
            <span className="brand-name">飞舟</span>
            <span className="brand-sub">PMS · 项目管理</span>
          </span>
        </div>

        <div className="workspace-chip">
          <span className="ws-glyph">飞</span>
          <span className="ws-text">
            <span className="ws-name">飞舟工作区</span>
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
          {isAdmin && (
            <>
              <div className="nav-section">管理</div>
              <NavLink to="/users" className={({ isActive }) => `nav-item ${isActive ? "active" : ""}`} title="成员管理（仅管理员）">
                <Users />
                <span>成员管理</span>
                <span className="nav-extra nav-extra-admin">Admin</span>
              </NavLink>
              <NavLink to="/audit-logs" className={({ isActive }) => `nav-item ${isActive ? "active" : ""}`} title="操作日志（仅管理员）">
                <ScrollText />
                <span>操作日志</span>
                <span className="nav-extra nav-extra-admin">Admin</span>
              </NavLink>
            </>
          )}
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

        <button
          ref={userTriggerRef}
          type="button"
          className="sidebar-user sidebar-user-btn"
          onClick={() => setUserMenuOpen((v) => !v)}
          aria-haspopup="menu"
          aria-expanded={userMenuOpen}
          title="账号与个人资料"
        >
          <Avatar user={me} size="md" />
          <div className="sidebar-user-info">
            <span className="sidebar-user-name">
              {me?.name ?? "—"}
              {isAdmin && <ShieldCheck size={11} style={{ color: "#F0BE8B", marginLeft: 4, verticalAlign: -1 }} />}
            </span>
            <span className="sidebar-user-role">
              {me?.role ?? ""}
              {isAdmin ? " · 管理员" : ""}
            </span>
          </div>
          <ChevronDown size={13} className={`sidebar-user-caret ${userMenuOpen ? "open" : ""}`} />
        </button>
      </aside>

      {userMenuOpen && me && (
        <div className="user-menu" ref={userMenuRef} role="menu">
          <div className="user-menu-head">
            <Avatar user={me} size="md" />
            <div className="user-menu-info">
              <div className="user-menu-name">
                {me.name}
                {isAdmin ? (
                  <span className="pill pill-accent">
                    <ShieldCheck size={10} /> 管理员
                  </span>
                ) : (
                  <span className="pill pill-blue">普通成员</span>
                )}
              </div>
              <div className="user-menu-sub">
                {me.phone ?? "未设置手机号"} · {me.role}
              </div>
            </div>
          </div>
          <div className="user-menu-sep" />
          <button
            type="button"
            className="user-menu-item"
            role="menuitem"
            onClick={() => {
              setUserMenuOpen(false);
              setProfileOpen(true);
            }}
          >
            <UserCog size={14} /> 个人资料
          </button>
          <button type="button" className="user-menu-item danger" role="menuitem" onClick={() => void handleLogout()} disabled={loggingOut}>
            <LogOut size={14} /> {loggingOut ? "正在退出…" : "退出登录"}
          </button>
        </div>
      )}

      <div className="main-area">
        <header className="topbar">
          <div className="topbar-left">
            <span>飞舟工作区</span>
            <span className="topbar-crumb-sep">/</span>
            <span className="topbar-crumb-cur">{label}</span>
          </div>
          <div className="topbar-right">
            <button type="button" className="search-trigger" onClick={() => setCommandOpen(true)} aria-label="搜索或询问小舟">
              <Search size={14} />
              <span>搜索项目、需求、任务、BUG…</span>
              <kbd>Ctrl K</kbd>
            </button>
            <NotificationBell />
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

      {profileOpen && me && <ProfileModal onClose={() => setProfileOpen(false)} />}
    </div>
  );
}

function ProfileModal({ onClose }: { onClose: () => void }) {
  const { me, updateProfile, toast } = useApp();
  const [name, setName] = useState(me?.name ?? "");
  const [phone, setPhone] = useState(me?.phone ?? "");
  const [password, setPassword] = useState("");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const submit = async (e?: FormEvent) => {
    e?.preventDefault();
    if (saving || !me) return;
    setError(null);
    const cleanName = name.trim();
    const cleanPhone = phone.replace(/[\s-]/g, "");
    if (!cleanName) {
      setError("请填写姓名");
      return;
    }
    if (!/^\+?\d{6,20}$/.test(cleanPhone)) {
      setError("请输入有效的手机号（6-20 位数字）");
      return;
    }
    if (password && password.length < 4) {
      setError("新密码至少 4 位；留空表示不修改密码");
      return;
    }
    setSaving(true);
    try {
      const payload: { name: string; phone: string; password?: string } = { name: cleanName, phone: cleanPhone };
      if (password) payload.password = password;
      await updateProfile(payload);
      toast("个人资料已更新");
      onClose();
    } catch (err) {
      setError(errorMessage(err));
      setSaving(false);
    }
  };

  return (
    <Modal
      title="个人资料"
      subtitle="修改姓名、手机号或登录密码；手机号同时也是登录账号"
      onClose={() => {
        if (!saving) onClose();
      }}
      footer={
        <>
          <Button variant="secondary" size="small" onClick={onClose} disabled={saving}>
            取消
          </Button>
          <Button variant="primary" size="small" type="submit" form="profile-form" disabled={saving}>
            {saving ? "保存中…" : "保存修改"}
          </Button>
        </>
      }
    >
      <form id="profile-form" onSubmit={submit} autoComplete="off">
        <div className="profile-head">
          <Avatar user={me} size="lg" />
          <div>
            <div className="profile-name">
              {me?.name}
              {me?.is_admin ? (
                <span className="pill pill-accent">
                  <ShieldCheck size={10} /> 管理员
                </span>
              ) : (
                <span className="pill pill-blue">普通成员</span>
              )}
            </div>
            <div className="profile-sub">
              {me?.role} · 权限角色由管理员在「成员管理」中调整
            </div>
          </div>
        </div>
        <div className="form-grid">
          <Field label="姓名" required>
            <Input value={name} onChange={(e) => setName(e.target.value)} placeholder="姓名" maxLength={40} autoFocus />
          </Field>
          <Field label="手机号（登录账号）" required hint="修改后请使用新手机号登录，当前登录状态保持有效">
            <Input value={phone} onChange={(e) => setPhone(e.target.value.replace(/[^\d+\-\s]/g, ""))} placeholder="13800000000" inputMode="tel" maxLength={20} />
          </Field>
          <Field label="新密码" className="span-2" hint="留空表示不修改密码；如需修改，至少 4 位">
            <Input type="password" value={password} onChange={(e) => setPassword(e.target.value)} placeholder="留空不修改密码" autoComplete="new-password" maxLength={64} />
          </Field>
        </div>
        {error && (
          <div className="form-error" role="alert">
            <AlertCircle size={14} />
            <span>{error}</span>
          </div>
        )}
      </form>
    </Modal>
  );
}
