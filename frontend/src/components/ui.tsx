import { useEffect, type CSSProperties, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { useNavigate } from "react-router-dom";
import { AlertTriangle, ArrowLeft, CheckCircle2, ChevronLeft, ChevronRight, Info, ShieldAlert, X, XCircle } from "lucide-react";
import { Button, MarkDownRenderer, Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@openuidev/react-ui";
import remarkGfm from "remark-gfm";
import { useApp } from "../lib/store";
import { initials, labelOf } from "../lib/format";
import type { Meta, ProjectBrief, User } from "../lib/types";

/* ---------------------------------- 头像 ---------------------------------- */

export function Avatar({
  user,
  size = "sm",
  title,
  className = "",
}: {
  user: User | null | undefined;
  size?: "xs" | "sm" | "md" | "lg";
  title?: string;
  className?: string;
}) {
  if (!user) {
    return (
      <span className={`avatar avatar-${size} ${className}`} style={{ background: "#c9c5b8" }} title="未分配">
        ?
      </span>
    );
  }
  return (
    <span
      className={`avatar avatar-${size} ${user.is_ai ? "avatar-ai" : ""} ${className}`}
      style={user.is_ai ? undefined : { background: user.color }}
      title={title ?? `${user.name}${user.is_ai ? "（AI 执行成员）" : ` · ${user.role}`}`}
    >
      {initials(user.name)}
    </span>
  );
}

/* ---------------------------------- 状态 ---------------------------------- */

const STATUS_TONE: Record<string, Record<string, string>> = {
  task_status: { todo: "pill-gray", doing: "pill-blue", done: "pill-green", cancelled: "pill-gray" },
  requirement_status: { draft: "pill-gray", clarifying: "pill-amber", confirmed: "pill-blue", in_progress: "pill-purple", done: "pill-green", closed: "pill-gray" },
  bug_status: { open: "pill-red", confirmed: "pill-amber", resolved: "pill-green", closed: "pill-gray" },
  project_status: { planning: "pill-blue", active: "pill-green", paused: "pill-amber", done: "pill-gray" },
  bug_severity: { blocker: "pill-solid-red", critical: "pill-red", major: "pill-amber", minor: "pill-gray" },
};

export function StatusPill({ group, value, meta }: { group: string; value: string; meta?: Meta | null }) {
  const ctx = useApp();
  const m = meta ?? ctx.meta;
  const tone = STATUS_TONE[group]?.[value] ?? "pill-gray";
  return (
    <span className={`pill ${tone}`}>
      {tone !== "pill-solid-red" && <span className="pill-dot" />}
      {labelOf(m, group, value)}
    </span>
  );
}

export function PriorityLabel({ priority, meta }: { priority: string; meta?: Meta | null }) {
  const ctx = useApp();
  const m = meta ?? ctx.meta;
  const color = priority === "urgent" ? "var(--red)" : priority === "high" ? "var(--amber-strong)" : priority === "medium" ? "var(--blue)" : "var(--muted-2)";
  return (
    <span className="pri">
      <span className="pri-dot" style={{ background: color }} />
      {labelOf(m, "priority", priority)}
    </span>
  );
}

export function ProjectTag({ project, showName = false }: { project: ProjectBrief | null | undefined; showName?: boolean }) {
  if (!project) return <span className="muted">—</span>;
  return (
    <span className="project-tag">
      <span className="project-dot" style={{ background: project.color }} />
      <span style={{ overflow: "hidden", textOverflow: "ellipsis" }}>{showName ? project.name : project.key}</span>
    </span>
  );
}

/* ---------------------------------- 表单字段 ---------------------------------- */

export function Field({
  label,
  required,
  hint,
  error,
  className = "",
  children,
}: {
  label?: ReactNode;
  required?: boolean;
  hint?: ReactNode;
  error?: ReactNode;
  className?: string;
  children: ReactNode;
}) {
  return (
    <div className={`field ${className}`}>
      {label && (
        <span className="field-label">
          {label}
          {required && <span className="field-req">*</span>}
        </span>
      )}
      {children}
      {hint && !error && <span className="field-hint">{hint}</span>}
      {error && <span className="field-error">{error}</span>}
    </div>
  );
}

export interface SelectOption {
  value: string;
  label: string;
  disabled?: boolean;
}

export function SelectField({
  value,
  onChange,
  options,
  placeholder = "请选择",
  disabled = false,
  id,
  className = "",
}: {
  value: string;
  onChange: (value: string) => void;
  options: SelectOption[];
  placeholder?: string;
  disabled?: boolean;
  id?: string;
  className?: string;
}) {
  return (
    <div className={`select-wrap ${className}`}>
      <Select value={value || undefined} onValueChange={onChange} disabled={disabled}>
        <SelectTrigger id={id} aria-label={placeholder}>
          <SelectValue placeholder={placeholder} />
        </SelectTrigger>
        <SelectContent position="popper" sideOffset={4}>
          {options.map((opt) => (
            <SelectItem key={opt.value} value={opt.value} disabled={opt.disabled}>
              {opt.label}
            </SelectItem>
          ))}
        </SelectContent>
      </Select>
    </div>
  );
}

/* ---------------------------------- Markdown ---------------------------------- */

export function Markdown({ text, className = "" }: { text: string; className?: string }) {
  return (
    <div className={`md-body ${className}`}>
      <MarkDownRenderer textMarkdown={text} variant="clear" options={{ remarkPlugins: [remarkGfm] }} />
    </div>
  );
}

/* ---------------------------------- 分页 ---------------------------------- */

export const PAGE_SIZE_OPTIONS = [20, 50, 100];

function pageNumbers(current: number, pages: number): (number | "ellipsis")[] {
  if (pages <= 7) return Array.from({ length: pages }, (_, i) => i + 1);
  const set = new Set<number>([1, pages, current, current - 1, current + 1]);
  if (current <= 3) [2, 3, 4].forEach((n) => set.add(n));
  if (current >= pages - 2) [pages - 3, pages - 2, pages - 1].forEach((n) => set.add(n));
  const sorted = [...set].filter((n) => n >= 1 && n <= pages).sort((a, b) => a - b);
  const result: (number | "ellipsis")[] = [];
  let prev = 0;
  for (const n of sorted) {
    if (prev && n - prev > 1) result.push("ellipsis");
    result.push(n);
    prev = n;
  }
  return result;
}

export function Pager({
  page,
  pageSize,
  total,
  onPageChange,
  onPageSizeChange,
  itemLabel = "条",
  compact = false,
}: {
  page: number;
  pageSize: number;
  total: number;
  onPageChange: (page: number) => void;
  onPageSizeChange: (size: number) => void;
  itemLabel?: string;
  compact?: boolean;
}) {
  const pages = Math.max(1, Math.ceil(total / pageSize));
  const current = Math.min(Math.max(1, page), pages);
  const numbers = pageNumbers(current, pages);
  return (
    <div className={`pager ${compact ? "pager-compact" : ""}`}>
      {!compact && (
        <div className="pager-info">
          共 <b className="num">{total}</b> {itemLabel} · 第 <b className="num">{current}</b> / <span className="num">{pages}</span> 页
        </div>
      )}
      <div className="pager-controls">
        <SelectField
          className="pager-size"
          value={String(pageSize)}
          onChange={(v) => onPageSizeChange(Number(v))}
          options={PAGE_SIZE_OPTIONS.map((n) => ({ value: String(n), label: `每页 ${n} 条` }))}
        />
        <div className="pager-pages" role="group" aria-label="分页">
          <button type="button" className="pager-btn pager-arrow" disabled={current <= 1} onClick={() => onPageChange(current - 1)} aria-label="上一页" title="上一页">
            <ChevronLeft size={14} />
          </button>
          {numbers.map((n, i) =>
            n === "ellipsis" ? (
              <span key={`e-${i}`} className="pager-ellipsis">
                …
              </span>
            ) : (
              <button
                key={n}
                type="button"
                className={`pager-btn ${n === current ? "active" : ""}`}
                onClick={() => onPageChange(n)}
                aria-current={n === current ? "page" : undefined}
                aria-label={`第 ${n} 页`}
              >
                {n}
              </button>
            ),
          )}
          <button type="button" className="pager-btn pager-arrow" disabled={current >= pages} onClick={() => onPageChange(current + 1)} aria-label="下一页" title="下一页">
            <ChevronRight size={14} />
          </button>
        </div>
      </div>
    </div>
  );
}

/* ---------------------------------- 页面通用 ---------------------------------- */

export function EmptyState({
  icon,
  title,
  description,
  action,
}: {
  icon: ReactNode;
  title: string;
  description?: string;
  action?: ReactNode;
}) {
  return (
    <div className="empty-state">
      <div className="empty-state-icon">{icon}</div>
      <div className="empty-state-title">{title}</div>
      {description && <div className="empty-state-desc">{description}</div>}
      {action && <div className="empty-state-action">{action}</div>}
    </div>
  );
}

export function PageLoading({ rows = 3 }: { rows?: number }) {
  return (
    <div className="page-loading">
      <div className="skeleton skeleton-line" style={{ width: "32%", height: 18 }} />
      <div className="skeleton" style={{ height: 86, borderRadius: 11 }} />
      {Array.from({ length: rows }).map((_, i) => (
        <div key={i} className="skeleton" style={{ height: 52, borderRadius: 11, opacity: 1 - i * 0.15 }} />
      ))}
    </div>
  );
}

export function ErrorBlock({ message, onRetry }: { message: string; onRetry?: () => void }) {
  return (
    <div className="page-error">
      <AlertTriangle size={16} />
      <span style={{ flex: 1 }}>{message}</span>
      {onRetry && (
        <button type="button" className="text-link accent" onClick={onRetry}>
          重试
        </button>
      )}
    </div>
  );
}

export function Spinner({ size = 14 }: { size?: number }) {
  return <span className="spinner-dot" style={{ width: size, height: size }} aria-label="加载中" />;
}

/* ---------------------------------- Modal / Drawer 基础 ---------------------------------- */

function useEscape(onClose: () => void, active: boolean) {
  useEffect(() => {
    if (!active) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        e.stopPropagation();
        onClose();
      }
    };
    window.addEventListener("keydown", onKey);
    const prev = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => {
      window.removeEventListener("keydown", onKey);
      document.body.style.overflow = prev;
    };
  }, [onClose, active]);
}

export function Modal({
  title,
  subtitle,
  onClose,
  children,
  footer,
  size = "md",
}: {
  title: ReactNode;
  subtitle?: ReactNode;
  onClose: () => void;
  children: ReactNode;
  footer?: ReactNode;
  size?: "sm" | "md" | "lg";
}) {
  useEscape(onClose, true);
  const sizeClass = size === "sm" ? "modal-sm" : size === "lg" ? "modal-lg" : "";
  return createPortal(
    <div
      className="overlay"
      onMouseDown={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <div className={`modal ${sizeClass}`} role="dialog" aria-modal="true">
        <div className="modal-head">
          <div style={{ minWidth: 0 }}>
            <div className="modal-title">{title}</div>
            {subtitle && <div className="modal-subtitle">{subtitle}</div>}
          </div>
          <button type="button" className="icon-btn sm" onClick={onClose} aria-label="关闭">
            <X size={16} />
          </button>
        </div>
        <div className="modal-body">{children}</div>
        {footer && <div className="modal-foot">{footer}</div>}
      </div>
    </div>,
    document.body,
  );
}

export function DrawerShell({
  onClose,
  children,
  wide = false,
}: {
  onClose: () => void;
  children: ReactNode;
  wide?: boolean;
}) {
  useEscape(onClose, true);
  return createPortal(
    <div
      className="drawer-overlay"
      onMouseDown={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <aside className={`drawer ${wide ? "drawer-wide" : ""}`} role="dialog" aria-modal="true">
        {children}
      </aside>
    </div>,
    document.body,
  );
}

export function InfoRow({ icon, children, style }: { icon?: ReactNode; children: ReactNode; style?: CSSProperties }) {
  return (
    <span className="detail-meta-item" style={style}>
      {icon}
      {children}
    </span>
  );
}

export function ToastIcon({ tone }: { tone: "success" | "error" | "info" }) {
  if (tone === "error") return <XCircle size={16} />;
  if (tone === "info") return <Info size={16} />;
  return <CheckCircle2 size={16} />;
}

/** 管理员专属页面无权限提示（成员管理、操作日志共用） */
export function NoAccessCard({ title = "仅管理员可访问", description }: { title?: string; description: string }) {
  const navigate = useNavigate();
  return (
    <div className="page-scroll">
      <div className="page">
        <div className="card no-access-card">
          <span className="no-access-icon">
            <ShieldAlert size={24} />
          </span>
          <h1>{title}</h1>
          <p>{description}</p>
          <Button variant="primary" size="small" iconLeft={<ArrowLeft size={13} />} onClick={() => navigate("/")}>
            返回个人看板
          </Button>
        </div>
      </div>
    </div>
  );
}
