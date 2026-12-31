import { lazy, Suspense } from "react";
import { BrowserRouter, Outlet, Route, Routes, useNavigate } from "react-router-dom";
import { ArrowLeft, ShieldAlert } from "lucide-react";
import { Button } from "@openuidev/react-ui/Button";
import { AppProvider, useApp } from "./lib/store";
import { BrandMark } from "./components/Brand";
import { Layout } from "./components/Layout";
import { AppOverlays } from "./components/overlays";
import { LoginPage } from "./pages/LoginPage";

// 页面按路由懒加载：首屏只加载登录页 / 布局所需代码
const DashboardPage = lazy(() => import("./pages/DashboardPage").then((m) => ({ default: m.DashboardPage })));
const ProjectsPage = lazy(() => import("./pages/ProjectsPage").then((m) => ({ default: m.ProjectsPage })));
const ProjectDetailPage = lazy(() => import("./pages/ProjectDetailPage").then((m) => ({ default: m.ProjectDetailPage })));
const RequirementsPage = lazy(() => import("./pages/RequirementsPage").then((m) => ({ default: m.RequirementsPage })));
const TasksPage = lazy(() => import("./pages/TasksPage").then((m) => ({ default: m.TasksPage })));
const BugsPage = lazy(() => import("./pages/BugsPage").then((m) => ({ default: m.BugsPage })));
const AIPage = lazy(() => import("./pages/AIPage").then((m) => ({ default: m.AIPage })));
const UsersPage = lazy(() => import("./pages/UsersPage").then((m) => ({ default: m.UsersPage })));
const AuditLogPage = lazy(() => import("./pages/AuditLogPage").then((m) => ({ default: m.AuditLogPage })));

function BootMark() {
  return (
    <div style={{ width: 44, height: 44, borderRadius: 13, background: "linear-gradient(150deg, #2e6f5b, #1e5b4a)", display: "grid", placeItems: "center", boxShadow: "0 10px 26px rgba(25,47,37,.22)" }}>
      <BrandMark size={25} />
    </div>
  );
}

function BootScreen({ text = "正在加载飞舟 PMS…" }: { text?: string }) {
  return (
    <div style={{ height: "100vh", display: "flex", flexDirection: "column", alignItems: "center", justifyContent: "center", gap: 14, background: "var(--bg)" }}>
      <BootMark />
      <div style={{ fontSize: 13, color: "var(--muted)", display: "flex", alignItems: "center", gap: 8 }}>
        <span className="spinner-dot" /> {text}
      </div>
    </div>
  );
}

function LoadError({ title, message, onRetry, onRelogin }: { title: string; message: string; onRetry: () => void; onRelogin?: () => void }) {
  return (
    <div style={{ height: "100vh", display: "flex", flexDirection: "column", alignItems: "center", justifyContent: "center", gap: 12, background: "var(--bg)", padding: 24 }}>
      <div style={{ width: 42, height: 42, borderRadius: 12, display: "grid", placeItems: "center", background: "var(--red-soft)", color: "var(--red)" }}>
        <ShieldAlert size={20} />
      </div>
      <div style={{ fontSize: 16, fontWeight: 700 }}>{title}</div>
      <div style={{ fontSize: 12.5, color: "var(--muted)", textAlign: "center", maxWidth: 420, lineHeight: 1.6 }}>{message}</div>
      <div style={{ display: "flex", gap: 8 }}>
        <Button variant="primary" size="small" onClick={onRetry}>
          重试
        </Button>
        {onRelogin && (
          <Button variant="secondary" size="small" onClick={onRelogin}>
            重新登录
          </Button>
        )}
      </div>
    </div>
  );
}

/** 登录守卫：未登录显示登录页；已登录但资料/元数据未就绪时显示加载或错误。 */
function AuthGate() {
  const { token, me, authChecked, authError, refreshAuth, logout, meta, metaError, refreshMeta } = useApp();

  if (!authChecked) return <BootScreen text="正在验证登录状态…" />;
  if (!token || (!me && !authError)) return <LoginPage />;
  if (!me) {
    return <LoadError title="登录状态校验失败" message={authError ?? "无法验证登录状态，请检查后端服务是否可用。"} onRetry={refreshAuth} onRelogin={() => void logout()} />;
  }
  if (!meta) {
    if (metaError) {
      return <LoadError title="无法加载站点信息" message={metaError} onRetry={() => void refreshMeta()} />;
    }
    return <BootScreen />;
  }
  return (
    <Suspense fallback={<BootScreen text="正在加载页面…" />}>
      <Outlet />
    </Suspense>
  );
}

function NotFoundPage() {
  const navigate = useNavigate();
  return (
    <div className="page-scroll">
      <div className="page" style={{ display: "flex", flexDirection: "column", alignItems: "center", paddingTop: 110, gap: 10 }}>
        <div className="num" style={{ fontSize: 46, fontWeight: 750, letterSpacing: "-0.04em", color: "var(--ink)" }}>
          404
        </div>
        <div style={{ fontSize: 15, fontWeight: 650 }}>没有找到这个页面</div>
        <div style={{ fontSize: 12.5, color: "var(--muted)", marginBottom: 8 }}>链接可能已经失效，或者页面被移到了别处。</div>
        <Button variant="primary" size="small" iconLeft={<ArrowLeft size={13} />} onClick={() => navigate("/")}>
          回到个人看板
        </Button>
      </div>
    </div>
  );
}

export default function App() {
  return (
    <AppProvider>
      <BrowserRouter>
        <Routes>
          <Route element={<AuthGate />}>
            <Route element={<Layout />}>
              <Route path="/" element={<DashboardPage />} />
              <Route path="/projects" element={<ProjectsPage />} />
              <Route path="/projects/:projectId" element={<ProjectDetailPage />} />
              <Route path="/requirements" element={<RequirementsPage />} />
              <Route path="/tasks" element={<TasksPage />} />
              <Route path="/bugs" element={<BugsPage />} />
              <Route path="/ai" element={<AIPage />} />
              <Route path="/users" element={<UsersPage />} />
              <Route path="/audit-logs" element={<AuditLogPage />} />
              <Route path="*" element={<NotFoundPage />} />
            </Route>
          </Route>
        </Routes>
        <AppOverlays />
      </BrowserRouter>
    </AppProvider>
  );
}
