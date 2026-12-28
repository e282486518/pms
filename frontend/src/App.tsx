import { BrowserRouter, Navigate, Outlet, Route, Routes, useNavigate } from "react-router-dom";
import { ArrowLeft } from "lucide-react";
import { Button } from "@openuidev/react-ui";
import { AppProvider, useApp } from "./lib/store";
import { Layout } from "./components/Layout";
import { AppOverlays } from "./components/overlays";
import { DashboardPage } from "./pages/DashboardPage";
import { ProjectsPage } from "./pages/ProjectsPage";
import { ProjectDetailPage } from "./pages/ProjectDetailPage";
import { RequirementsPage } from "./pages/RequirementsPage";
import { TasksPage } from "./pages/TasksPage";
import { BugsPage } from "./pages/BugsPage";
import { AIPage } from "./pages/AIPage";

function BootScreen() {
  return (
    <div style={{ height: "100vh", display: "flex", flexDirection: "column", alignItems: "center", justifyContent: "center", gap: 14, background: "var(--bg)" }}>
      <div style={{ width: 44, height: 44, borderRadius: 13, background: "linear-gradient(150deg, #2e6f5b, #1e5b4a)", display: "grid", placeItems: "center", boxShadow: "0 10px 26px rgba(25,47,37,.22)" }}>
        <svg width="25" height="25" viewBox="0 0 64 64" fill="none" aria-hidden="true">
          <path d="M13 39.5c7.5-1.2 13.8-4.2 19-9 5.2-4.8 9-11 11.5-18.5 1.3 8.6.3 15.7-3 21.5 4.2 1.2 7.5 3.3 10 6.3-8.7-.6-15.9.3-21.6 2.7-3.5-1.4-8.1-2.4-13.9-3z" fill="#F5F2E9" />
          <path d="M22 48.5c7-.5 12.8-1.8 17.5-4" stroke="#E8A86B" strokeWidth="3.4" strokeLinecap="round" />
        </svg>
      </div>
      <div style={{ fontSize: 13, color: "var(--muted)", display: "flex", alignItems: "center", gap: 8 }}>
        <span className="spinner-dot" /> 正在加载轻舟 PMS…
      </div>
    </div>
  );
}

function Shell() {
  const { meta, metaError, refreshMeta } = useApp();
  if (metaError && !meta) {
    return (
      <div style={{ height: "100vh", display: "flex", flexDirection: "column", alignItems: "center", justifyContent: "center", gap: 12, background: "var(--bg)", padding: 24 }}>
        <div style={{ fontSize: 16, fontWeight: 700 }}>无法加载站点信息</div>
        <div style={{ fontSize: 12.5, color: "var(--muted)", textAlign: "center", maxWidth: 420, lineHeight: 1.6 }}>{metaError}</div>
        <Button variant="primary" size="small" onClick={() => void refreshMeta()}>
          重试
        </Button>
      </div>
    );
  }
  if (!meta) return <BootScreen />;
  return <Layout />;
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
          <Route element={<Shell />}>
            <Route path="/" element={<DashboardPage />} />
            <Route path="/projects" element={<ProjectsPage />} />
            <Route path="/projects/:projectId" element={<ProjectDetailPage />} />
            <Route path="/requirements" element={<RequirementsPage />} />
            <Route path="/tasks" element={<TasksPage />} />
            <Route path="/bugs" element={<BugsPage />} />
            <Route path="/ai" element={<AIPage />} />
            <Route path="/404" element={<NotFoundPage />} />
            <Route path="*" element={<NotFoundPage />} />
          </Route>
        </Routes>
        <AppOverlays />
      </BrowserRouter>
    </AppProvider>
  );
}
