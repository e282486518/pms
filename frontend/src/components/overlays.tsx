import { lazy, Suspense, useEffect, useMemo, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { AlertTriangle, BookOpen, Bug as BugIcon, CheckCircle2, CornerDownLeft, FileSearch, FolderKanban, FolderPlus, Info, Search, Sparkles, SquareCheckBig, Users, X, XCircle } from "lucide-react";
import { Button } from "@openuidev/react-ui/Button";
import { Input } from "@openuidev/react-ui/Input";
import { api } from "../lib/api";
import { errorMessage, useApp } from "../lib/store";
import { displayCode, labelOf, stripMarkdown } from "../lib/format";
import type { EntityType, SearchItem } from "../lib/types";
import { Modal, Spinner } from "./ui";

// 详情抽屉与表单弹层按需加载（仅在打开时才请求对应模块）
const EntityDrawers = lazy(() => import("./drawers").then((m) => ({ default: m.EntityDrawers })));
const EntityFormModal = lazy(() => import("./forms").then((m) => ({ default: m.EntityFormModal })));

/* ============================== Toast ============================== */

export function ToastStack() {
  const { toasts, dismissToast } = useApp();
  if (toasts.length === 0) return null;
  return (
    <div className="toast-stack" role="status" aria-live="polite">
      {toasts.map((t) => (
        <div key={t.id} className={`toast ${t.tone}`}>
          {t.tone === "error" ? <XCircle size={16} /> : t.tone === "info" ? <Info size={16} /> : <CheckCircle2 size={16} />}
          <span style={{ flex: 1 }}>{t.message}</span>
          <button type="button" className="toast-close" onClick={() => dismissToast(t.id)} aria-label="关闭提示">
            <X size={13} />
          </button>
        </div>
      ))}
    </div>
  );
}

/* ============================== 确认框 ============================== */

export function ConfirmHost() {
  const { confirmState, closeConfirm, toast } = useApp();
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    setBusy(false);
  }, [confirmState]);

  if (!confirmState) return null;
  const { title, description, confirmText = "确认", cancelText = "取消", danger = false, onConfirm } = confirmState;

  const run = async () => {
    if (busy) return;
    setBusy(true);
    try {
      await onConfirm();
      closeConfirm();
    } catch (err) {
      toast(errorMessage(err), "error");
      setBusy(false);
    }
  };

  return (
    <Modal
      title={title}
      onClose={() => {
        if (!busy) closeConfirm();
      }}
      size="sm"
      footer={
        <>
          <Button variant="secondary" size="small" onClick={closeConfirm} disabled={busy}>
            {cancelText}
          </Button>
          <Button variant={danger ? "secondary" : "primary"} size="small" buttonType={danger ? "destructive" : "normal"} onClick={() => void run()} disabled={busy}>
            {busy ? <Spinner size={12} /> : null}
            {confirmText}
          </Button>
        </>
      }
    >
      <div className="confirm-body" style={{ padding: "2px 0 6px" }}>
        <div className={`confirm-icon ${danger ? "" : "info"}`}>
          {danger ? <AlertTriangle size={17} /> : <Info size={17} />}
        </div>
        <div className="confirm-text">{description ?? "确认执行此操作吗？"}</div>
      </div>
    </Modal>
  );
}

/* ============================== 命令面板 ============================== */

interface CmdItem {
  key: string;
  group: string;
  icon: React.ReactNode;
  title: string;
  subtitle?: string;
  hint?: string;
  tone?: string;
  run: () => void;
}

const TYPE_ICON: Record<EntityType, React.ReactNode> = {
  project: <FolderKanban size={14} />,
  requirement: <BookOpen size={14} />,
  task: <SquareCheckBig size={14} />,
  bug: <BugIcon size={14} />,
};

const TYPE_LABEL: Record<EntityType, string> = { project: "项目", requirement: "需求", task: "任务", bug: "BUG" };

const STATUS_GROUP: Record<EntityType, string> = { project: "project_status", requirement: "requirement_status", task: "task_status", bug: "bug_status" };

export function CommandPalette() {
  const { commandOpen, setCommandOpen, openForm, openDrawer, meta, isAdmin } = useApp();
  const navigate = useNavigate();
  const [query, setQuery] = useState("");
  const [results, setResults] = useState<SearchItem[]>([]);
  const [loading, setLoading] = useState(false);
  const [active, setActive] = useState(0);
  const inputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    if (commandOpen) {
      setQuery("");
      setResults([]);
      setActive(0);
      setLoading(false);
      window.setTimeout(() => inputRef.current?.focus(), 30);
    }
  }, [commandOpen]);

  useEffect(() => {
    if (!commandOpen) return;
    const q = query.trim();
    if (!q) {
      setResults([]);
      setLoading(false);
      return;
    }
    setLoading(true);
    let cancelled = false;
    const timer = window.setTimeout(async () => {
      try {
        const res = await api.search(q);
        if (!cancelled) {
          setResults(res.items);
          setActive(0);
        }
      } catch {
        if (!cancelled) setResults([]);
      } finally {
        if (!cancelled) setLoading(false);
      }
    }, 180);
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [query, commandOpen]);

  const close = () => setCommandOpen(false);

  const items = useMemo<CmdItem[]>(() => {
    const q = query.trim();
    if (!q) {
      return [
        { key: "new-req", group: "快速操作", icon: <BookOpen size={14} />, title: "新建需求", subtitle: "记录需求并关联项目", tone: "tone-accent", hint: "REQ", run: () => { close(); openForm("requirement"); } },
        { key: "new-task", group: "快速操作", icon: <SquareCheckBig size={14} />, title: "新建任务", subtitle: "拆出可执行、可验收的任务", tone: "tone-blue", hint: "TASK", run: () => { close(); openForm("task"); } },
        { key: "new-bug", group: "快速操作", icon: <BugIcon size={14} />, title: "提交 BUG", subtitle: "记录现象、复现步骤与环境", tone: "tone-red", hint: "BUG", run: () => { close(); openForm("bug"); } },
        { key: "new-project", group: "快速操作", icon: <FolderPlus size={14} />, title: "新建项目", subtitle: "开启一个新的工作空间", tone: "tone-amber", hint: "PRJ", run: () => { close(); openForm("project"); } },
        ...(isAdmin
          ? [{ key: "users", group: "管理（仅管理员）", icon: <Users size={14} />, title: "成员管理", subtitle: "添加成员、设置管理员与重置密码", tone: "tone-amber", hint: "Admin", run: () => { close(); navigate("/users"); } }]
          : []),
        { key: "ai-clarify", group: "AI 助手", icon: <Sparkles size={14} />, title: "帮我澄清一个新需求", subtitle: "从一个模糊想法开始，5 个问题变成可执行需求", tone: "tone-ink", hint: "小舟", run: () => { close(); navigate("/ai?prompt=" + encodeURIComponent("帮我澄清一个新需求") + "&auto=1"); } },
        { key: "ai-auto", group: "AI 助手", icon: <Sparkles size={14} />, title: "读取并自动完成 AI 任务", subtitle: "认领 AI 助手待办并写入完成说明", tone: "tone-ink", hint: "小舟", run: () => { close(); navigate("/ai?prompt=" + encodeURIComponent("读取分配给 AI 的任务并自动完成") + "&auto=1"); } },
      ];
    }
    const list: CmdItem[] = results.map((r) => ({
      key: `${r.type}-${r.id}`,
      group: "搜索结果",
      icon: TYPE_ICON[r.type],
      title: r.title,
      subtitle: [displayCode(r.type, r.id), r.subtitle, labelOf(meta, STATUS_GROUP[r.type], r.status)].filter(Boolean).join(" · "),
      hint: TYPE_LABEL[r.type],
      run: () => {
        close();
        if (r.type === "project") navigate(`/projects/${r.id}`);
        else {
          navigate(r.url);
          // 已经在该页面时，主动打开抽屉
          if (window.location.pathname + window.location.search === r.url || window.location.pathname === r.url.split("?")[0]) {
            openDrawer(r.type, r.id);
          }
        }
      },
    }));
    list.push({
      key: "ai-ask",
      group: "AI 助手",
      icon: <Sparkles size={14} />,
      title: `问小舟：${stripMarkdown(q, 28)}`,
      subtitle: "把这句话交给 AI 助手处理",
      tone: "tone-ink",
      hint: "Enter",
      run: () => {
        close();
        navigate("/ai?prompt=" + encodeURIComponent(q) + "&auto=1");
      },
    });
    return list;
  }, [query, results, navigate, openForm, openDrawer, setCommandOpen, meta, isAdmin]);

  useEffect(() => {
    if (active >= items.length) setActive(0);
  }, [items.length, active]);

  if (!commandOpen) return null;

  const onKeyDown = (e: React.KeyboardEvent) => {
    if (e.key === "Escape") {
      e.preventDefault();
      close();
    } else if (e.key === "ArrowDown") {
      e.preventDefault();
      setActive((i) => (items.length ? (i + 1) % items.length : 0));
    } else if (e.key === "ArrowUp") {
      e.preventDefault();
      setActive((i) => (items.length ? (i - 1 + items.length) % items.length : 0));
    } else if (e.key === "Enter") {
      e.preventDefault();
      if (items[active] && !(loading && query.trim())) items[active].run();
      else if (items[0]) items[0].run();
    }
  };

  return (
    <div
      className="cmd-overlay"
      onMouseDown={(e) => {
        if (e.target === e.currentTarget) close();
      }}
      onKeyDown={onKeyDown}
    >
      <div className="cmd-panel" role="dialog" aria-modal="true" aria-label="全局搜索">
        <div className="cmd-input-row">
          <Search size={17} />
          <Input ref={inputRef} value={query} onChange={(e) => setQuery(e.target.value)} placeholder="搜索项目、需求、任务、BUG，或直接问小舟…" aria-label="搜索" />
          {loading ? <Spinner size={14} /> : <kbd>ESC</kbd>}
        </div>
        <div className="cmd-list">
          {query.trim() && !loading && results.length === 0 && (
            <div style={{ padding: "14px 10px 4px", fontSize: 12, color: "var(--muted)" }}>
              <FileSearch size={14} style={{ verticalAlign: -2, marginRight: 5 }} />
              没有直接匹配的条目，可以把这句话交给小舟试试。
            </div>
          )}
          {items.map((item, idx) => {
            const prev = items[idx - 1];
            const showGroup = !prev || prev.group !== item.group;
            return (
              <div key={item.key}>
                {showGroup && <div className="cmd-group-label">{item.group}</div>}
                <button
                  type="button"
                  className={`cmd-item ${idx === active ? "active" : ""}`}
                  onMouseEnter={() => setActive(idx)}
                  onClick={item.run}
                >
                  <span className={`cmd-item-icon ${item.tone ?? ""}`}>{item.icon}</span>
                  <span className="cmd-item-body">
                    <span className="cmd-item-title">{item.title}</span>
                    {item.subtitle && <span className="cmd-item-sub">{item.subtitle}</span>}
                  </span>
                  {item.hint && <span className="cmd-item-hint">{item.hint}</span>}
                  {idx === active && <CornerDownLeft size={13} style={{ color: "var(--muted-2)", flexShrink: 0 }} />}
                </button>
              </div>
            );
          })}
        </div>
        <div className="cmd-footer">
          <span>
            <kbd>↑</kbd>
            <kbd>↓</kbd> 选择
          </span>
          <span>
            <kbd>↵</kbd> 打开
          </span>
          <span>
            <kbd>Esc</kbd> 关闭
          </span>
          <span style={{ marginLeft: "auto", color: "var(--muted-2)" }}>输入任意内容可交给 AI 助手</span>
        </div>
      </div>
    </div>
  );
}

/* ============================== 全局浮层宿主 ============================== */

export function AppOverlays() {
  const { drawer, form } = useApp();
  return (
    <>
      {drawer && (
        <Suspense fallback={null}>
          <EntityDrawers />
        </Suspense>
      )}
      {form && (
        <Suspense fallback={null}>
          <EntityFormModal />
        </Suspense>
      )}
      <ConfirmHost />
      <CommandPalette />
      <ToastStack />
    </>
  );
}
