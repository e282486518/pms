import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { api, ApiError, setAuthToken, setUnauthorizedHandler } from "./api";
import type { AIStatus, EntityType, Meta, User } from "./types";

const TOKEN_KEY = "pms_token";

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
  // 登录状态
  token: string | null;
  me: User | null;
  isAdmin: boolean;
  authChecked: boolean;
  authError: string | null;
  login: (phone: string, password: string) => Promise<void>;
  logout: () => Promise<void>;
  updateProfile: (data: { name?: string; phone?: string; password?: string }) => Promise<User>;
  refreshMe: () => Promise<User | null>;
  refreshAuth: () => void;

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
  const [token, setToken] = useState<string | null>(() => {
    try {
      return window.localStorage.getItem(TOKEN_KEY);
    } catch {
      return null;
    }
  });
  const [me, setMe] = useState<User | null>(null);
  const [authChecked, setAuthChecked] = useState(false);
  const [authError, setAuthError] = useState<string | null>(null);
  const [authNonce, setAuthNonce] = useState(0);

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

  const clearAuth = useCallback(() => {
    try {
      window.localStorage.removeItem(TOKEN_KEY);
    } catch {
      /* ignore */
    }
    setAuthToken(null);
    setToken(null);
    setMe(null);
    setMeta(null);
    setAiStatus(null);
    setMetaError(null);
    setAuthError(null);
    setDrawer(null);
    setForm(null);
    setConfirmState(null);
    setCommandOpen(false);
    setAuthChecked(true);
  }, []);

  // 任意接口返回 401 时自动退出登录
  useEffect(() => {
    setUnauthorizedHandler(() => clearAuth());
    return () => setUnauthorizedHandler(null);
  }, [clearAuth]);

  // 根据 token 初始化：/auth/me + /meta + /ai/status
  useEffect(() => {
    let cancelled = false;
    setAuthToken(token);
    if (!token) {
      setMe(null);
      setMeta(null);
      setAiStatus(null);
      setAuthError(null);
      setAuthChecked(true);
      return;
    }
    setAuthChecked(false);
    setAuthError(null);
    (async () => {
      try {
        const [user, metaData, status] = await Promise.all([api.auth.me(), api.meta(), api.ai.status()]);
        if (cancelled) return;
        setMe(user);
        setMeta(metaData);
        setAiStatus(status);
        setMetaError(null);
      } catch (err) {
        if (cancelled) return;
        if (err instanceof ApiError && err.status === 401) {
          clearAuth();
          return;
        }
        setAuthError(errorMessage(err));
      } finally {
        if (!cancelled) setAuthChecked(true);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [token, authNonce, clearAuth]);

  const login = useCallback(async (phone: string, password: string) => {
    const res = await api.auth.login(phone.trim(), password);
    try {
      window.localStorage.setItem(TOKEN_KEY, res.token);
    } catch {
      /* ignore */
    }
    setAuthToken(res.token);
    setMe(res.user);
    setAuthError(null);
    setAuthChecked(false);
    setToken(res.token);
  }, []);

  const logout = useCallback(async () => {
    try {
      await api.auth.logout();
    } catch {
      /* 即使请求失败也清理本地登录态 */
    }
    clearAuth();
  }, [clearAuth]);

  const updateProfile = useCallback(async (data: { name?: string; phone?: string; password?: string }) => {
    const updated = await api.auth.updateMe(data);
    setMe(updated);
    setMeta((prev) =>
      prev
        ? { ...prev, current_user: updated, users: prev.users.map((u) => (u.id === updated.id ? updated : u)) }
        : prev,
    );
    return updated;
  }, []);

  const refreshMe = useCallback(async () => {
    try {
      const updated = await api.auth.me();
      setMe(updated);
      setMeta((prev) =>
        prev ? { ...prev, current_user: updated, users: prev.users.map((u) => (u.id === updated.id ? updated : u)) } : prev,
      );
      return updated;
    } catch {
      return null;
    }
  }, []);

  const refreshAuth = useCallback(() => {
    setAuthNonce((n) => n + 1);
  }, []);

  const refreshMeta = useCallback(async () => {
    if (!token) return;
    try {
      const data = await api.meta();
      setMeta(data);
      setMetaError(null);
    } catch (err) {
      if (!(err instanceof ApiError && err.status === 401)) {
        setMetaError(errorMessage(err));
      }
    }
  }, [token]);

  const refreshAiStatus = useCallback(async () => {
    if (!token) return;
    try {
      setAiStatus(await api.ai.status());
    } catch {
      /* 忽略状态栏错误 */
    }
  }, [token]);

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

  const isAdmin = Boolean(me?.is_admin);

  const value = useMemo<AppContextValue>(
    () => ({
      token,
      me,
      isAdmin,
      authChecked,
      authError,
      login,
      logout,
      updateProfile,
      refreshMe,
      refreshAuth,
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
    [
      token,
      me,
      isAdmin,
      authChecked,
      authError,
      login,
      logout,
      updateProfile,
      refreshMe,
      refreshAuth,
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
    ],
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
