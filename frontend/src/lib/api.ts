import type {
  Activity,
  AISession,
  AISessionDetail,
  AISettings,
  AIStatus,
  APIToken,
  APITokenCreated,
  AppNotification,
  Attachment,
  AttachmentList,
  AuditLog,
  AuditLogQuery,
  Bug,
  BugDetail,
  BugList,
  Comment,
  DashboardData,
  EntityType,
  ImageUploadResult,
  ListResponse,
  Meta,
  NotificationListResponse,
  Project,
  ProjectOption,
  Requirement,
  RequirementDetail,
  SearchItem,
  Task,
  TaskDetail,
  User,
} from "./types";

export class ApiError extends Error {
  status: number;
  constructor(message: string, status = 0) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

/* ---------------------------------- 登录令牌 ---------------------------------- */

let authToken: string | null = null;
let unauthorizedHandler: (() => void) | null = null;

export function setAuthToken(token: string | null): void {
  authToken = token;
}

export function setUnauthorizedHandler(handler: (() => void) | null): void {
  unauthorizedHandler = handler;
}

function authHeaders(): Record<string, string> {
  return authToken ? { Authorization: `Bearer ${authToken}` } : {};
}

function buildQuery(params?: Record<string, unknown>): string {
  if (!params) return "";
  const sp = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) {
    if (v === undefined || v === null || v === "" || v === "all") continue;
    sp.set(k, String(v));
  }
  const s = sp.toString();
  return s ? `?${s}` : "";
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let res: Response;
  try {
    res = await fetch(path, {
      ...init,
      headers: {
        ...(typeof init?.body === "string" ? { "Content-Type": "application/json" } : {}),
        ...authHeaders(),
        ...(init?.headers || {}),
      },
    });
  } catch {
    throw new ApiError("无法连接到后端服务，请确认服务已启动。", 0);
  }
  if (res.status === 401 && path !== "/api/auth/login" && unauthorizedHandler) {
    unauthorizedHandler();
  }
  if (res.status === 204) return undefined as T;
  let data: unknown = null;
  const text = await res.text();
  if (text) {
    try {
      data = JSON.parse(text);
    } catch {
      data = null;
    }
  }
  if (!res.ok) {
    let message = `请求失败（${res.status}）`;
    const detail = (data as { detail?: unknown } | null)?.detail;
    if (typeof detail === "string") message = detail;
    else if (Array.isArray(detail)) {
      message = detail
        .map((d) => (typeof d === "object" && d && "msg" in d ? String((d as { msg: unknown }).msg) : String(d)))
        .join("；");
    }
    throw new ApiError(message, res.status);
  }
  return data as T;
}

export interface ProjectInput {
  name?: string;
  key?: string | null;
  description?: string;
  color?: string;
  status?: string;
  owner_id?: number | null;
  start_date?: string | null;
  due_date?: string | null;
}

export interface UserCreateInput {
  name: string;
  phone: string;
  password: string;
  role?: string;
  color?: string;
  is_admin?: boolean;
}

export interface UserUpdateInput {
  name?: string;
  phone?: string;
  password?: string;
  role?: string;
  color?: string;
  is_admin?: boolean;
}

export interface RequirementInput {
  title?: string;
  project_id?: number;
  description?: string;
  acceptance_criteria?: string;
  priority?: string;
  category?: string;
  status?: string;
  source?: string;
  assignee_id?: number | null;
}

export interface TaskInput {
  title?: string;
  project_id?: number;
  requirement_id?: number | null;
  description?: string;
  acceptance_criteria?: string;
  priority?: string;
  status?: string;
  assignee_id?: number | null;
  estimate_hours?: number;
  consumed_hours?: number;
  start_date?: string | null;
  due_date?: string | null;
  tags?: string[];
  completion_note?: string;
}

export interface BugInput {
  title?: string;
  project_id?: number;
  requirement_id?: number | null;
  task_id?: number | null;
  description?: string;
  steps?: string;
  environment?: string;
  severity?: string;
  priority?: string;
  status?: string;
  assignee_id?: number | null;
  resolution?: string;
}

export interface TaskQuery {
  project_id?: number | string;
  requirement_id?: number | string;
  status?: string;
  priority?: string;
  assignee?: string;
  q?: string;
  due?: string;
  order_by?: string;
  limit?: number;
  offset?: number;
}

export interface RequirementQuery {
  project_id?: number | string;
  status?: string;
  priority?: string;
  category?: string;
  assignee?: string;
  q?: string;
  limit?: number;
  offset?: number;
}

export interface BugQuery {
  project_id?: number | string;
  status?: string;
  severity?: string;
  priority?: string;
  assignee?: string;
  q?: string;
  limit?: number;
  offset?: number;
}

export interface UserQuery {
  q?: string;
  limit?: number;
  offset?: number;
}

export interface ApprovalResult {
  ok: boolean;
  status: "success" | "error" | "cancelled";
  summary: string;
  link?: string | null;
}

export const api = {
  meta: () => request<Meta>("/api/meta"),
  dashboard: () => request<DashboardData>("/api/dashboard"),
  search: (q: string) => request<{ query: string; items: SearchItem[] }>(`/api/search${buildQuery({ q })}`),

  auth: {
    login: (phone: string, password: string) =>
      request<{ token: string; user: User }>("/api/auth/login", { method: "POST", body: JSON.stringify({ phone, password }) }),
    logout: () => request<void>("/api/auth/logout", { method: "POST" }),
    me: () => request<User>("/api/auth/me"),
    updateMe: (data: { name?: string; phone?: string; password?: string }) =>
      request<User>("/api/auth/me", { method: "PATCH", body: JSON.stringify(data) }),
  },

  users: {
    list: (params?: UserQuery) => request<ListResponse<User>>(`/api/users${buildQuery(params as Record<string, unknown>)}`),
    create: (data: UserCreateInput) => request<User>("/api/users", { method: "POST", body: JSON.stringify(data) }),
    update: (id: number, data: UserUpdateInput) => request<User>(`/api/users/${id}`, { method: "PATCH", body: JSON.stringify(data) }),
    remove: (id: number) => request<void>(`/api/users/${id}`, { method: "DELETE" }),
  },

  projects: {
    list: (params?: Record<string, unknown>) => request<ListResponse<Project>>(`/api/projects${buildQuery(params)}`),
    options: () => request<ListResponse<ProjectOption>>("/api/projects/options"),
    get: (id: number) => request<Project>(`/api/projects/${id}`),
    create: (data: ProjectInput) => request<Project>("/api/projects", { method: "POST", body: JSON.stringify(data) }),
    update: (id: number, data: ProjectInput) => request<Project>(`/api/projects/${id}`, { method: "PATCH", body: JSON.stringify(data) }),
    remove: (id: number) => request<void>(`/api/projects/${id}`, { method: "DELETE" }),
    activities: (id: number, limit = 30) => request<Activity[]>(`/api/projects/${id}/activities${buildQuery({ limit })}`),
    comments: (id: number) => request<Comment[]>(`/api/projects/${id}/comments`),
    comment: (id: number, content: string) =>
      request<Comment>(`/api/projects/${id}/comments`, { method: "POST", body: JSON.stringify({ content }) }),
  },

  requirements: {
    list: (params?: RequirementQuery) => request<ListResponse<Requirement>>(`/api/requirements${buildQuery(params as Record<string, unknown>)}`),
    get: (id: number) => request<RequirementDetail>(`/api/requirements/${id}`),
    create: (data: RequirementInput) => request<RequirementDetail>("/api/requirements", { method: "POST", body: JSON.stringify(data) }),
    update: (id: number, data: RequirementInput) => request<RequirementDetail>(`/api/requirements/${id}`, { method: "PATCH", body: JSON.stringify(data) }),
    remove: (id: number) => request<void>(`/api/requirements/${id}`, { method: "DELETE" }),
    comment: (id: number, content: string) =>
      request<Comment>(`/api/requirements/${id}/comments`, { method: "POST", body: JSON.stringify({ content }) }),
  },

  tasks: {
    list: (params?: TaskQuery) => request<ListResponse<Task>>(`/api/tasks${buildQuery(params as Record<string, unknown>)}`),
    get: (id: number) => request<TaskDetail>(`/api/tasks/${id}`),
    create: (data: TaskInput) => request<TaskDetail>("/api/tasks", { method: "POST", body: JSON.stringify(data) }),
    update: (id: number, data: TaskInput) => request<TaskDetail>(`/api/tasks/${id}`, { method: "PATCH", body: JSON.stringify(data) }),
    remove: (id: number) => request<void>(`/api/tasks/${id}`, { method: "DELETE" }),
    comment: (id: number, content: string) =>
      request<Comment>(`/api/tasks/${id}/comments`, { method: "POST", body: JSON.stringify({ content }) }),
  },

  bugs: {
    list: (params?: BugQuery) => request<BugList>(`/api/bugs${buildQuery(params as Record<string, unknown>)}`),
    get: (id: number) => request<BugDetail>(`/api/bugs/${id}`),
    create: (data: BugInput) => request<BugDetail>("/api/bugs", { method: "POST", body: JSON.stringify(data) }),
    update: (id: number, data: BugInput) => request<BugDetail>(`/api/bugs/${id}`, { method: "PATCH", body: JSON.stringify(data) }),
    remove: (id: number) => request<void>(`/api/bugs/${id}`, { method: "DELETE" }),
    comment: (id: number, content: string) =>
      request<Comment>(`/api/bugs/${id}/comments`, { method: "POST", body: JSON.stringify({ content }) }),
  },

  uploads: {
    image: (file: File) => {
      const form = new FormData();
      form.append("file", file);
      return request<ImageUploadResult>("/api/uploads/image", { method: "POST", body: form });
    },
  },

  attachments: {
    list: (entityType: EntityType, entityId: number) =>
      request<AttachmentList>(`/api/attachments${buildQuery({ entity_type: entityType, entity_id: entityId })}`),
    upload: (entityType: EntityType, entityId: number, file: File) => {
      const form = new FormData();
      form.append("entity_type", entityType);
      form.append("entity_id", String(entityId));
      form.append("file", file);
      return request<Attachment>("/api/attachments", { method: "POST", body: form });
    },
    remove: (id: number) => request<void>(`/api/attachments/${id}`, { method: "DELETE" }),
    download: async (id: number, filename: string): Promise<void> => {
      let res: Response;
      try {
        res = await fetch(`/api/attachments/${id}/download`, { headers: authHeaders() });
      } catch {
        throw new ApiError("无法连接到后端服务，请确认服务已启动。", 0);
      }
      if (res.status === 401 && unauthorizedHandler) unauthorizedHandler();
      if (!res.ok) {
        let message = `下载失败（${res.status}）`;
        try {
          const data = (await res.json()) as { detail?: unknown };
          if (typeof data?.detail === "string") message = data.detail;
        } catch {
          /* ignore */
        }
        throw new ApiError(message, res.status);
      }
      const blob = await res.blob();
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = filename || "附件";
      document.body.appendChild(link);
      link.click();
      link.remove();
      window.setTimeout(() => URL.revokeObjectURL(url), 1000);
    },
  },

  auditLogs: {
    list: (params?: AuditLogQuery) => request<ListResponse<AuditLog>>(`/api/audit-logs${buildQuery(params as Record<string, unknown>)}`),
  },

  notifications: {
    list: (params?: { unread_only?: boolean; limit?: number }) =>
      request<NotificationListResponse>(`/api/notifications${buildQuery(params as Record<string, unknown>)}`),
    unreadCount: () => request<{ count: number }>("/api/notifications/unread-count"),
    markRead: (id: number) => request<AppNotification>(`/api/notifications/${id}/read`, { method: "POST" }),
    markAllRead: () => request<{ updated: number }>("/api/notifications/read-all", { method: "POST" }),
  },

  ai: {
    status: () => request<AIStatus>("/api/ai/status"),
    settings: () => request<AISettings>("/api/ai/settings"),
    saveSettings: (data: { base_url?: string; model?: string; reasoning_effort?: string; api_key?: string; clear_api_key?: boolean }) =>
      request<AISettings>("/api/ai/settings", { method: "PUT", body: JSON.stringify(data) }),
    testSettings: (data: { base_url?: string; model?: string; reasoning_effort?: string; api_key?: string }) =>
      request<{ ok: boolean; message: string }>("/api/ai/settings/test", { method: "POST", body: JSON.stringify(data) }),
    sessions: () => request<AISession[]>("/api/ai/sessions"),
    createSession: (title = "新对话") => request<AISession>("/api/ai/sessions", { method: "POST", body: JSON.stringify({ title }) }),
    session: (id: number) => request<AISessionDetail>(`/api/ai/sessions/${id}`),
    renameSession: (id: number, title: string) => request<AISession>(`/api/ai/sessions/${id}`, { method: "PATCH", body: JSON.stringify({ title }) }),
    deleteSession: (id: number) => request<void>(`/api/ai/sessions/${id}`, { method: "DELETE" }),
    tokens: () => request<APIToken[]>("/api/ai/tokens"),
    createToken: (name: string) => request<APITokenCreated>("/api/ai/tokens", { method: "POST", body: JSON.stringify({ name }) }),
    revokeToken: (id: number) => request<void>(`/api/ai/tokens/${id}`, { method: "DELETE" }),
    approveApproval: (sessionId: number, approvalId: string) =>
      request<ApprovalResult>(`/api/ai/approvals/${approvalId}/approve`, { method: "POST", body: JSON.stringify({ session_id: sessionId }) }),
    rejectApproval: (sessionId: number, approvalId: string) =>
      request<ApprovalResult>(`/api/ai/approvals/${approvalId}/reject`, { method: "POST", body: JSON.stringify({ session_id: sessionId }) }),
    runStatus: (runId: string) =>
      request<{ run_id: string; session_id: number; status: "running" | "done" | "cancelled" | "error"; last_seq: number }>(
        `/api/ai/runs/${encodeURIComponent(runId)}`,
      ),
    cancelRun: (runId: string) =>
      request<{ ok: boolean; run_id: string; status: string }>(`/api/ai/runs/${encodeURIComponent(runId)}/cancel`, { method: "POST" }),
  },
};

export type StreamEventName =
  | "session"
  | "delta"
  | "reasoning_delta"
  | "tool_start"
  | "tool_result"
  | "approval_required"
  | "suggestions"
  | "error"
  | "cancelled"
  | "done";

export type StreamEventHandler = (event: StreamEventName, data: Record<string, unknown>, seq?: number) => void;

async function consumeSse(res: Response, onEvent: StreamEventHandler): Promise<void> {
  if (!res.body) return;
  const reader = res.body.getReader();
  const decoder = new TextDecoder("utf-8");
  let buffer = "";
  const handleBlock = (block: string) => {
    let eventName = "message";
    let eventId: number | undefined;
    const dataLines: string[] = [];
    for (const line of block.split("\n")) {
      if (line.startsWith("id:")) {
        const raw = line.slice(3).trim();
        if (/^\d+$/.test(raw)) eventId = Number(raw);
      } else if (line.startsWith("event:")) eventName = line.slice(6).trim();
      else if (line.startsWith("data:")) dataLines.push(line.slice(5).trimStart());
    }
    if (!dataLines.length) return;
    try {
      const data = JSON.parse(dataLines.join("\n")) as Record<string, unknown>;
      onEvent(eventName as StreamEventName, data, eventId);
    } catch {
      /* ignore malformed event */
    }
  };
  try {
    for (;;) {
      const { done, value } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true }).replace(/\r\n/g, "\n");
      let idx = buffer.indexOf("\n\n");
      while (idx !== -1) {
        const block = buffer.slice(0, idx);
        buffer = buffer.slice(idx + 2);
        if (block.trim()) handleBlock(block);
        idx = buffer.indexOf("\n\n");
      }
    }
    if (buffer.trim()) handleBlock(buffer);
  } catch (err) {
    if ((err as Error).name !== "AbortError") throw err;
  }
}

export async function streamChat(
  payload: { session_id?: number | null; message: string; context?: { entity_type?: string; entity_id?: number } },
  onEvent: StreamEventHandler,
  signal?: AbortSignal,
): Promise<void> {
  let res: Response;
  try {
    res = await fetch("/api/ai/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json", ...authHeaders() },
      body: JSON.stringify(payload),
      signal,
    });
  } catch (err) {
    if ((err as Error).name === "AbortError") return;
    throw new ApiError("无法连接到后端服务，请确认服务已启动。", 0);
  }
  if (res.status === 401 && unauthorizedHandler) unauthorizedHandler();
  if (!res.ok || !res.body) {
    let message = `对话请求失败（${res.status}）`;
    try {
      const data = await res.json();
      if (typeof data?.detail === "string") message = data.detail;
    } catch {
      /* ignore */
    }
    throw new ApiError(message, res.status);
  }
  await consumeSse(res, onEvent);
}

/** 断线重连：从 after 序号之后重新订阅运行事件（后台生成不被中断）。 */
export async function streamRun(runId: string, after: number, onEvent: StreamEventHandler, signal?: AbortSignal): Promise<void> {
  let res: Response;
  try {
    res = await fetch(`/api/ai/runs/${encodeURIComponent(runId)}/stream?after=${Math.max(0, Math.floor(after))}`, {
      headers: { ...authHeaders() },
      signal,
    });
  } catch (err) {
    if ((err as Error).name === "AbortError") return;
    throw new ApiError("无法连接到后端服务，请确认服务已启动。", 0);
  }
  if (res.status === 401 && unauthorizedHandler) unauthorizedHandler();
  if (!res.ok || !res.body) {
    let message = `重连对话失败（${res.status}）`;
    try {
      const data = await res.json();
      if (typeof data?.detail === "string") message = data.detail;
    } catch {
      /* ignore */
    }
    throw new ApiError(message, res.status);
  }
  await consumeSse(res, onEvent);
}
