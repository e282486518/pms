import type { AISession, Meta, Priority } from "./types";

export const FALLBACK_LABELS: Record<string, Record<string, string>> = {
  priority: { urgent: "紧急", high: "高", medium: "中", low: "低" },
  requirement_status: { draft: "草稿", clarifying: "澄清中", confirmed: "已确认", in_progress: "进行中", done: "已完成", closed: "已关闭" },
  requirement_category: { feature: "新功能", improvement: "体验优化", research: "调研", other: "其他" },
  task_status: { todo: "待处理", doing: "进行中", done: "已完成", cancelled: "已取消" },
  bug_status: { open: "激活", confirmed: "已确认", resolved: "已解决", closed: "已关闭" },
  bug_severity: { blocker: "致命", critical: "严重", major: "一般", minor: "轻微" },
  project_status: { planning: "规划中", active: "进行中", paused: "已暂停", done: "已完成" },
};

export function labelOf(meta: Meta | null, group: string, value: string | null | undefined): string {
  if (!value) return "—";
  return meta?.labels?.[group]?.[value] ?? FALLBACK_LABELS[group]?.[value] ?? value;
}

export const PRIORITY_ORDER: Record<Priority, number> = { urgent: 0, high: 1, medium: 2, low: 3 };

export function priorityColor(p: Priority | string): string {
  switch (p) {
    case "urgent":
      return "var(--red)";
    case "high":
      return "var(--amber-strong)";
    case "medium":
      return "var(--blue)";
    default:
      return "var(--muted-2)";
  }
}

export function greeting(name: string): string {
  const h = new Date().getHours();
  const part = h < 6 ? "夜深了" : h < 11 ? "早上好" : h < 13 ? "中午好" : h < 18 ? "下午好" : "晚上好";
  return `${part}，${name}`;
}

const WEEKDAYS = ["周日", "周一", "周二", "周三", "周四", "周五", "周六"];

export function localDateStr(d = new Date()): string {
  const y = d.getFullYear();
  const m = String(d.getMonth() + 1).padStart(2, "0");
  const day = String(d.getDate()).padStart(2, "0");
  return `${y}-${m}-${day}`;
}

export function parseDateOnly(s: string): Date {
  const [y, m, d] = s.slice(0, 10).split("-").map(Number);
  return new Date(y, (m || 1) - 1, d || 1);
}

export function todayHeader(): string {
  const d = new Date();
  return `${d.getMonth() + 1} 月 ${d.getDate()} 日 · ${WEEKDAYS[d.getDay()]}`;
}

export function dayDiff(dateStr: string): number {
  const target = parseDateOnly(dateStr);
  const today = new Date();
  const start = new Date(today.getFullYear(), today.getMonth(), today.getDate());
  return Math.round((target.getTime() - start.getTime()) / 86400000);
}

export function fmtDate(dateStr: string | null | undefined, alwaysYear = false): string {
  if (!dateStr) return "—";
  const d = parseDateOnly(dateStr);
  const now = new Date();
  const md = `${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
  if (alwaysYear || d.getFullYear() !== now.getFullYear()) return `${d.getFullYear()}-${md}`;
  return md;
}

export function fmtDateFull(dateStr: string | null | undefined): string {
  return dateStr ? dateStr.slice(0, 10) : "—";
}

export interface DueInfo {
  text: string;
  tone: "overdue" | "today" | "soon" | "normal" | "none";
  diff: number | null;
}

export function dueInfo(dateStr: string | null | undefined): DueInfo {
  if (!dateStr) return { text: "未设置", tone: "none", diff: null };
  const diff = dayDiff(dateStr);
  if (diff < 0) return { text: `逾期 ${Math.abs(diff)} 天`, tone: "overdue", diff };
  if (diff === 0) return { text: "今天", tone: "today", diff };
  if (diff === 1) return { text: "明天", tone: "soon", diff };
  if (diff <= 6) return { text: `${WEEKDAYS[parseDateOnly(dateStr).getDay()]}`, tone: "soon", diff };
  return { text: fmtDate(dateStr), tone: "normal", diff };
}

export function fmtRange(start: string | null | undefined, due: string | null | undefined): string {
  if (!start && !due) return "未设置周期";
  return `${start ? fmtDate(start, true) : "未定"} → ${due ? fmtDate(due, true) : "未定"}`;
}

function pad(n: number): string {
  return String(n).padStart(2, "0");
}

export function fmtDateTime(iso: string | null | undefined, withTime = true): string {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  const base = `${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
  return withTime ? `${base} ${pad(d.getHours())}:${pad(d.getMinutes())}` : base;
}

export function timeAgo(iso: string | null | undefined): string {
  if (!iso) return "—";
  const d = new Date(iso);
  const diffMs = Date.now() - d.getTime();
  if (Number.isNaN(diffMs)) return "";
  const mins = Math.floor(diffMs / 60000);
  if (mins < 1) return "刚刚";
  if (mins < 60) return `${mins} 分钟前`;
  const hours = Math.floor(mins / 60);
  if (hours < 24) return `${hours} 小时前`;
  const days = Math.floor(hours / 24);
  if (days === 1) return "昨天";
  if (days < 7) return `${days} 天前`;
  return fmtDate(localDateStr(d));
}

export function parseChecklist(text: string | null | undefined): string[] {
  if (!text) return [];
  return text
    .split(/\r?\n/)
    .map((line) => line.replace(/^\s*(?:[-*•]|\d+[.、)])\s*(?:\[[ xX]\]\s*)?/, "").trim())
    .filter(Boolean);
}

export function stripMarkdown(text: string, limit = 80): string {
  const plain = (text || "")
    .replace(/```[\s\S]*?```/g, " ")
    .replace(/[#>*_`~\-]+/g, " ")
    .replace(/\s+/g, " ")
    .trim();
  return plain.length > limit ? `${plain.slice(0, limit)}…` : plain;
}

export function initials(name: string): string {
  const n = (name || "").trim();
  if (!n) return "?";
  if (n.toLowerCase().startsWith("ai")) return "AI";
  return n.slice(0, 1);
}

export function percent(done: number, total: number): number {
  if (!total) return 0;
  return Math.round((done / total) * 100);
}

export function displayCode(type: string, id: number): string {
  const prefix = type === "requirement" ? "REQ" : type === "task" ? "TASK" : type === "bug" ? "BUG" : "PRJ";
  return `${prefix}-${id}`;
}

export function groupSessions(sessions: AISession[]): { label: string; items: AISession[] }[] {
  const today = localDateStr();
  const yesterday = localDateStr(new Date(Date.now() - 86400000));
  const groups: Record<string, AISession[]> = { 今天: [], 昨天: [], 更早: [] };
  for (const s of sessions) {
    const day = localDateStr(new Date(s.updated_at));
    if (day === today) groups["今天"].push(s);
    else if (day === yesterday) groups["昨天"].push(s);
    else groups["更早"].push(s);
  }
  return Object.entries(groups)
    .filter(([, items]) => items.length > 0)
    .map(([label, items]) => ({ label, items }));
}

export function copyText(text: string): Promise<boolean> {
  if (navigator.clipboard?.writeText) {
    return navigator.clipboard.writeText(text).then(() => true).catch(() => fallbackCopy(text));
  }
  return Promise.resolve(fallbackCopy(text));
}

function fallbackCopy(text: string): boolean {
  try {
    const el = document.createElement("textarea");
    el.value = text;
    el.style.position = "fixed";
    el.style.opacity = "0";
    document.body.appendChild(el);
    el.select();
    document.execCommand("copy");
    document.body.removeChild(el);
    return true;
  } catch {
    return false;
  }
}
