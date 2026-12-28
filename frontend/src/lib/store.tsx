import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { api } from "./api";
import type { AIStatus, EntityType, Meta } from "./types";

export interface FormState {
  type: EntityType;
  mode: "create" | "edit";
  id?: number;
  defaults?: Record<string, unknown>;
}

export interface DrawerState {
  type: EntityType;
  id: number;
}

export interface ToastItem {
  id: number;
  message: string;
  tone: "success" | "error" | "info";
}

export interface ConfirmOptions {
  title: string;
  description?: string;
  confirmText?: string;
  cancelText?: string;
  danger?: boolean;
  onConfirm: () => void | Promise<void>;
}

interface AppContextValue {
  meta: Meta | null;
  metaError: string | null;
  aiStatus: AIStatus | null;
  version: number;
  invalidate: () => void;
  refreshMeta: () => Promise<void>;
  refreshAiStatus: () => Promise<void>;
  toasts: ToastItem[];
  toast: (message: string, tone?: ToastItem["tone"]) => void;
  dismissToast: (id: number) => void;
  drawer: DrawerState | null;
  openDrawer: (type: EntityType, id: number) => void;
  closeDrawer: () => void;
  form: FormState | null;
  openForm: (type: EntityType, options?: { mode?: "create" | "edit"; id?: number; defaults?: Record<string, unknown> }) => void;
  closeForm: () => void;
  confirmState: ConfirmOptions | null;
  askConfirm: (options: ConfirmOptions) => void;
  closeConfirm: () => void;
  commandOpen: boolean;
  setCommandOpen: (open: boolean) => void;
}

const AppContext = createContext<AppContextValue | null>(null);

export function AppProvider({ children }: { children: ReactNode }) {
  const [meta, setMeta] = useState<Meta | null>(null);
  const [metaError, setMetaError] = useState<string | null>(null);
  const [aiStatus, setAiStatus] = useState<AIStatus | null>(null);
  const [version, setVersion] = useState(0);
  const [toasts, setToasts] = useState<ToastItem[]>([]);
  const [drawer, setDrawer] = useState<DrawerState | null>(null);
  const [form, setForm] = useState<FormState | null>(null);
  const [confirmState, setConfirmState] = useState<ConfirmOptions | null>(null);
  const [commandOpen, setCommandOpen] = useState(false);
  const toastSeq = useRef(0);

  const refreshMeta = useCallback(async () => {
    try {
      const data = await api.meta();
      setMeta(data);
      setMetaError(null);
    } catch (err) {
      setMetaError(err instanceof Error ? err.message : "加载站点信息失败");
    }
  }, []);

  const refreshAiStatus = useCallback(async () => {
    try {
      setAiStatus(await api.ai.status());
    } catch {
      /* 忽略状态栏错误 */
    }
  }, []);

  useEffect(() => {
    void refreshMeta();
    void refreshAiStatus();
  }, [refreshMeta, refreshAiStatus]);

  useEffect(() => {
    document.title = meta?.app_name ? `${meta.app_name} · 项目管理` : "轻舟 PMS · 项目管理";
  }, [meta?.app_name]);

  const dismissToast = useCallback((id: number) => {
    setToasts((prev) => prev.filter((t) => t.id !== id));
  }, []);

  const toast = useCallback(
    (message: string, tone: ToastItem["tone"] = "success") => {
      toastSeq.current += 1;
      const id = toastSeq.current;
      setToasts((prev) => [...prev.slice(-3), { id, message, tone }]);
      window.setTimeout(() => dismissToast(id), tone === "error" ? 5000 : 3200);
    },
    [dismissToast],
  );

  const invalidate = useCallback(() => setVersion((v) => v + 1), []);
  const openDrawer = useCallback((type: EntityType, id: number) => setDrawer({ type, id }), []);
  const closeDrawer = useCallback(() => setDrawer(null), []);
  const openForm = useCallback((type: EntityType, options?: { mode?: "create" | "edit"; id?: number; defaults?: Record<string, unknown> }) => {
    setForm({ type, mode: options?.mode ?? "create", id: options?.id, defaults: options?.defaults });
  }, []);
  const closeForm = useCallback(() => setForm(null), []);
  const askConfirm = useCallback((options: ConfirmOptions) => setConfirmState(options), []);
  const closeConfirm = useCallback(() => setConfirmState(null), []);

  const value = useMemo<AppContextValue>(
    () => ({
      meta,
      metaError,
      aiStatus,
      version,
      invalidate,
      refreshMeta,
      refreshAiStatus,
      toasts,
      toast,
      dismissToast,
      drawer,
      openDrawer,
      closeDrawer,
      form,
      openForm,
      closeForm,
      confirmState,
      askConfirm,
      closeConfirm,
      commandOpen,
      setCommandOpen,
    }),
    [meta, metaError, aiStatus, version, invalidate, refreshMeta, refreshAiStatus, toasts, toast, dismissToast, drawer, openDrawer, closeDrawer, form, openForm, closeForm, confirmState, askConfirm, closeConfirm, commandOpen],
  );

  return <AppContext.Provider value={value}>{children}</AppContext.Provider>;
}

export function useApp(): AppContextValue {
  const ctx = useContext(AppContext);
  if (!ctx) throw new Error("useApp must be used within AppProvider");
  return ctx;
}

export function errorMessage(err: unknown): string {
  if (err instanceof Error) return err.message;
  return "操作失败，请稍后重试";
}
