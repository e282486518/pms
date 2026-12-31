import { useCallback, useEffect, useMemo, useRef, useState, type KeyboardEvent } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import {
  AlertTriangle,
  ArrowLeft,
  ArrowUp,
  ArrowUpRight,
  Bot,
  Brain,
  CalendarClock,
  Check,
  CheckCircle2,
  ChevronDown,
  ListChecks,
  ListTree,
  MessageSquareText,
  MessageSquarePlus,
  Plus,
  Settings,
  Sparkles,
  Square,
  SquarePen,
  Terminal,
  Trash2,
  XCircle,
} from "lucide-react";
import { Button } from "@openuidev/react-ui/Button";
import { api, ApiError, streamChat, streamRun, type StreamEventName, type StreamEventHandler } from "../lib/api";
import { errorMessage, useApp } from "../lib/store";
import { copyText, fmtDateTime, groupSessions, timeAgo } from "../lib/format";
import type { AIMessage, AISession, ToolTrace } from "../lib/types";
import { ApiPanel, SettingsPanel, type LatestToken } from "../components/AiPanels";
import { Avatar, Spinner } from "../components/ui";
import { Markdown } from "../components/Markdown";

type View = "chat" | "settings" | "api";

interface UIMessage extends Omit<AIMessage, "id"> {
  id: number | string;
  streaming?: boolean;
  error?: string;
}

const STARTERS = [
  { title: "澄清一个需求", desc: "从一句模糊想法开始，5 个问题变成可执行的需求与验收标准", prompt: "我想做一个团队知识库，支持文档沉淀和 AI 问答", icon: MessageSquareText, tone: "tone-accent" },
  { title: "拆解需求为任务", desc: "把已有需求拆成 4-7 个可执行、可验收的任务，并关联负责人与工时", prompt: "把需求 #3 拆解为任务", icon: ListTree, tone: "tone-blue" },
  { title: "读取并自动完成任务", desc: "让 AI 认领「AI 助手」的待办任务，产出内容并写入完成说明", prompt: "读取分配给 AI 的任务并自动完成", icon: Bot, tone: "tone-amber" },
  { title: "安排今天的工作", desc: "结合到期、逾期与进行中的任务，给出今天的处理顺序", prompt: "今天做什么", icon: CalendarClock, tone: "tone-purple" },
];

const QUICK_PROMPTS = ["查看我的任务", "列出待澄清需求", "查看未关闭 BUG", "新建任务：整理项目周报，项目：飞舟 PMS，负责人：AI 助手"];

const ACTIVE_RUN_KEY = "pms.ai.activeRun";

function readStoredActiveRun(): { runId: string; sessionId: number } | null {
  try {
    const raw = window.localStorage.getItem(ACTIVE_RUN_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw) as { runId?: unknown; sessionId?: unknown };
    if (typeof parsed.runId === "string" && typeof parsed.sessionId === "number" && Number.isFinite(parsed.sessionId)) {
      return { runId: parsed.runId, sessionId: parsed.sessionId };
    }
  } catch {
    /* ignore */
  }
  return null;
}

function storeActiveRun(data: { runId: string; sessionId: number } | null): void {
  try {
    if (data) window.localStorage.setItem(ACTIVE_RUN_KEY, JSON.stringify(data));
    else window.localStorage.removeItem(ACTIVE_RUN_KEY);
  } catch {
    /* ignore */
  }
}

export function AIPage() {
  const { toast, invalidate, askConfirm, aiStatus, meta, isAdmin } = useApp();
  const navigate = useNavigate();
  const [searchParams, setSearchParams] = useSearchParams();

  const [view, setView] = useState<View>("chat");
  const [sessions, setSessions] = useState<AISession[]>([]);
  const [activeSessionId, setActiveSessionId] = useState<number | null>(null);
  const [messages, setMessages] = useState<UIMessage[]>([]);
  const [loadingSession, setLoadingSession] = useState(false);
  const [streaming, setStreaming] = useState(false);
  const [input, setInput] = useState("");
  const [suggestions, setSuggestions] = useState<string[]>([]);
  const [latestToken, setLatestToken] = useState<LatestToken | null>(null);
  const [copied, setCopied] = useState(false);

  const abortRef = useRef<AbortController | null>(null);
  const activeRunRef = useRef<{ runId: string; sessionId: number | null; lastSeq: number } | null>(null);
  const scrollRef = useRef<HTMLDivElement>(null);
  const textareaRef = useRef<HTMLTextAreaElement>(null);
  const handledPromptRef = useRef("");
  const activeSessionRef = useRef<number | null>(null);
  activeSessionRef.current = activeSessionId;

  const refreshSessions = useCallback(async () => {
    try {
      setSessions(await api.ai.sessions());
    } catch {
      /* 会话列表加载失败不阻断对话 */
    }
  }, []);

  const focusInput = () => window.setTimeout(() => textareaRef.current?.focus(), 50);

  const openSession = useCallback(
    async (id: number) => {
      if (abortRef.current) abortRef.current.abort();
      activeRunRef.current = null;
      storeActiveRun(null);
      setView("chat");
      setLoadingSession(true);
      setActiveSessionId(id);
      setSuggestions([]);
      try {
        const detail = await api.ai.session(id);
        setMessages(detail.messages.map((m) => ({ ...m, streaming: false })));
      } catch (err) {
        toast(errorMessage(err), "error");
        setActiveSessionId(null);
        setMessages([]);
      } finally {
        setLoadingSession(false);
      }
    },
    [toast],
  );

  const newChat = useCallback(() => {
    if (abortRef.current) abortRef.current.abort();
    activeRunRef.current = null;
    storeActiveRun(null);
    setView("chat");
    setActiveSessionId(null);
    setMessages([]);
    setSuggestions([]);
    setInput("");
    setLoadingSession(false);
    setStreaming(false);
    focusInput();
  }, []);

  const applyStreamEvent = (tempAiId: string, event: StreamEventName, data: Record<string, unknown>, seq?: number) => {
    if (seq !== undefined && activeRunRef.current) {
      activeRunRef.current = { ...activeRunRef.current, lastSeq: Math.max(activeRunRef.current.lastSeq, seq) };
    }
    if (event === "session") {
      const newSid = Number(data.session_id);
      const runId = typeof data.run_id === "string" ? data.run_id : "";
      const resolvedSid = Number.isFinite(newSid) ? newSid : activeSessionRef.current;
      if (Number.isFinite(newSid)) {
        setActiveSessionId(newSid);
        activeSessionRef.current = newSid;
        if (typeof data.title === "string") {
          const title = data.title;
          const createdIso = new Date().toISOString();
          setSessions((prev) => {
            if (prev.some((s) => s.id === newSid)) return prev;
            return [{ id: newSid, title, created_at: createdIso, updated_at: createdIso, message_count: 0 }, ...prev];
          });
        }
      }
      if (runId && resolvedSid) {
        activeRunRef.current = { runId, sessionId: resolvedSid, lastSeq: seq ?? 0 };
        storeActiveRun({ runId, sessionId: resolvedSid });
      }
      return;
    }
    if (event === "delta") {
      const chunk = String(data.text ?? "");
      if (chunk) setMessages((prev) => prev.map((m) => (m.id === tempAiId ? { ...m, content: m.content + chunk } : m)));
    } else if (event === "reasoning_delta") {
      const chunk = String(data.text ?? "");
      if (chunk) {
        setMessages((prev) =>
          prev.map((m) => (m.id === tempAiId ? { ...m, reasoning_content: (m.reasoning_content || "") + chunk } : m)),
        );
      }
    } else if (event === "tool_start") {
      const tr: ToolTrace = {
        id: String(data.id ?? `t_${Date.now()}`),
        name: String(data.name ?? ""),
        label: String(data.label ?? data.name ?? "工具调用"),
        arguments: (data.arguments as Record<string, unknown>) ?? {},
        status: "running",
        summary: "",
      };
      setMessages((prev) => prev.map((m) => (m.id === tempAiId ? { ...m, tool_trace: [...m.tool_trace, tr] } : m)));
    } else if (event === "tool_result") {
      const id = String(data.id ?? "");
      const ok = Boolean(data.ok);
      const summary = String(data.summary ?? "");
      const link = (data.link as string | null | undefined) ?? null;
      const label = String(data.label ?? data.name ?? "工具调用");
      const name = String(data.name ?? "");
      setMessages((prev) =>
        prev.map((m) => {
          if (m.id !== tempAiId) return m;
          const exists = m.tool_trace.some((t) => t.id === id);
          const trace = exists
            ? m.tool_trace.map((t) => (t.id === id ? { ...t, status: ok ? ("success" as const) : ("error" as const), summary, link } : t))
            : [...m.tool_trace, { id, name, label, status: ok ? ("success" as const) : ("error" as const), summary, link }];
          return { ...m, tool_trace: trace };
        }),
      );
      // 任何写操作完成后刷新页面数据（列表、看板、抽屉等）
      invalidate();
    } else if (event === "approval_required") {
      const id = String(data.id ?? "");
      const approvalId = String(data.approval_id ?? "");
      const summary = String(data.preview ?? "");
      const label = String(data.label ?? data.name ?? "工具调用");
      const name = String(data.name ?? "");
      const args = (data.arguments as Record<string, unknown>) ?? {};
      setMessages((prev) =>
        prev.map((m) => {
          if (m.id !== tempAiId) return m;
          const exists = m.tool_trace.some((t) => t.id === id);
          const trace: ToolTrace[] = exists
            ? m.tool_trace.map((t) => (t.id === id ? { ...t, status: "pending" as const, summary, approval_id: approvalId, arguments: args } : t))
            : [...m.tool_trace, { id, name, label, status: "pending" as const, summary, approval_id: approvalId, arguments: args }];
          return { ...m, tool_trace: trace };
        }),
      );
    } else if (event === "suggestions") {
      const items = Array.isArray(data.items) ? (data.items as unknown[]).map(String) : [];
      setSuggestions(items);
    } else if (event === "error") {
      const message = String(data.message ?? "AI 服务暂时不可用");
      setMessages((prev) => prev.map((m) => (m.id === tempAiId ? { ...m, error: message } : m)));
    } else if (event === "cancelled" || event === "done") {
      const msg = data.message as AIMessage | undefined;
      if (msg) {
        setMessages((prev) =>
          prev.map((m) =>
            m.id === tempAiId
              ? {
                  ...msg,
                  tool_trace: msg.tool_trace && msg.tool_trace.length > 0 ? msg.tool_trace : m.tool_trace,
                  streaming: false,
                  error: m.error,
                }
              : m,
          ),
        );
      } else if (event === "cancelled") {
        setMessages((prev) => prev.map((m) => (m.id === tempAiId ? { ...m, streaming: false, status: "cancelled" } : m)));
      }
    }
  };

  const sendMessage = async (textArg?: string, options?: { sessionId?: number | null }) => {
    const text = (textArg ?? input).trim();
    if (!text || streaming) return;
    const sid = options?.sessionId === undefined ? activeSessionRef.current : options.sessionId;
    const isCurrentThread = sid === activeSessionRef.current && options?.sessionId === undefined;
    const nowIso = new Date().toISOString();
    const tempUserId = `u_${Date.now()}`;
    const tempAiId = `a_${Date.now() + 1}`;
    const userMsg: UIMessage = { id: tempUserId, session_id: sid ?? 0, role: "user", content: text, tool_trace: [], created_at: nowIso, streaming: false };
    const aiMsg: UIMessage = {
      id: tempAiId,
      session_id: sid ?? 0,
      role: "assistant",
      content: "",
      reasoning_content: "",
      tool_trace: [],
      created_at: nowIso,
      streaming: true,
      status: "completed",
    };

    setMessages((prev) => [...(isCurrentThread ? prev : []), userMsg, aiMsg]);
    setInput("");
    setSuggestions([]);
    setStreaming(true);
    setView("chat");

    const controller = new AbortController();
    abortRef.current = controller;
    activeRunRef.current = null;

    let finished = false;
    const onEvent: StreamEventHandler = (event, data, seq) => {
      if (event === "done" || event === "cancelled") finished = true;
      applyStreamEvent(tempAiId, event, data, seq);
    };

    try {
      await streamChat(
        { session_id: options?.sessionId === undefined ? (sid ?? undefined) : (options?.sessionId ?? undefined), message: text },
        onEvent,
        controller.signal,
      );
      // 断线自动重连：连接中断但未收到最终事件时，用 run_id + 已接收序号续传（最多 3 次）
      const getActiveRun = () =>
        activeRunRef.current as { runId: string; sessionId: number | null; lastSeq: number } | null;
      let attempts = 0;
      while (!finished && getActiveRun() && !controller.signal.aborted && attempts < 3) {
        attempts += 1;
        await new Promise((resolve) => window.setTimeout(resolve, 700 * attempts));
        const run = getActiveRun();
        if (!run) break;
        try {
          await streamRun(run.runId, run.lastSeq, onEvent, controller.signal);
        } catch (err) {
          if (err instanceof ApiError && err.status === 404) {
            finished = true;
            break;
          }
        }
      }
      const pendingRun = getActiveRun();
      if (!finished && pendingRun && !controller.signal.aborted) {
        // 重连失败：回退到会话详情（后台任务可能已完成并落库）
        const reloadId = pendingRun.sessionId ?? activeSessionRef.current;
        if (reloadId) {
          try {
            const detail = await api.ai.session(reloadId);
            setMessages(detail.messages.map((m) => ({ ...m, streaming: false })));
            finished = true;
          } catch {
            /* ignore */
          }
        }
      }
    } catch (err) {
      const message = errorMessage(err);
      setMessages((prev) => prev.map((m) => (m.id === tempAiId ? { ...m, streaming: false, error: message } : m)));
    } finally {
      setMessages((prev) =>
        prev.map((m) => {
          if (m.id !== tempAiId || !m.streaming) return m;
          const content =
            m.content ||
            (m.status === "cancelled"
              ? "（已取消生成）"
              : m.error
                ? `抱歉，AI 服务暂时不可用：${m.error}`
                : "（未收到回复，请重试）");
          return { ...m, content, streaming: false };
        }),
      );
      setStreaming(false);
      abortRef.current = null;
      if (finished) {
        activeRunRef.current = null;
        storeActiveRun(null);
      }
      void refreshSessions();
      invalidate();
      focusInput();
    }
  };

  /** 刷新 / 重新进入页面后恢复正在进行的 AI 回复（断线重连）。 */
  const resumeActiveRun = async (): Promise<boolean> => {
    const stored = readStoredActiveRun();
    if (!stored) return false;
    try {
      const info = await api.ai.runStatus(stored.runId);
      const detail = await api.ai.session(stored.sessionId);
      setView("chat");
      setActiveSessionId(stored.sessionId);
      activeSessionRef.current = stored.sessionId;
      if (info.status !== "running") {
        setMessages(detail.messages.map((m) => ({ ...m, streaming: false })));
        activeRunRef.current = null;
        storeActiveRun(null);
        return true;
      }
      const tempAiId = `a_resume_${Date.now()}`;
      const placeholder: UIMessage = {
        id: tempAiId,
        session_id: stored.sessionId,
        role: "assistant",
        content: "",
        reasoning_content: "",
        tool_trace: [],
        created_at: new Date().toISOString(),
        streaming: true,
        status: "completed",
      };
      setMessages([...detail.messages.map((m) => ({ ...m, streaming: false })), placeholder]);
      setStreaming(true);
      setLoadingSession(false);
      activeRunRef.current = { runId: stored.runId, sessionId: stored.sessionId, lastSeq: 0 };
      const controller = new AbortController();
      abortRef.current = controller;
      let finished = false;
      const onEvent: StreamEventHandler = (event, data, seq) => {
        if (event === "done" || event === "cancelled") finished = true;
        applyStreamEvent(tempAiId, event, data, seq);
      };
      try {
        await streamRun(stored.runId, 0, onEvent, controller.signal);
        let attempts = 0;
        while (!finished && !controller.signal.aborted && attempts < 3) {
          attempts += 1;
          await new Promise((resolve) => window.setTimeout(resolve, 700 * attempts));
          const run = activeRunRef.current;
          if (!run) break;
          try {
            await streamRun(run.runId, run.lastSeq, onEvent, controller.signal);
          } catch (err) {
            if (err instanceof ApiError && err.status === 404) {
              finished = true;
              break;
            }
          }
        }
      } catch (err) {
        if (err instanceof ApiError && err.status === 404) {
          try {
            const latest = await api.ai.session(stored.sessionId);
            setMessages(latest.messages.map((m) => ({ ...m, streaming: false })));
            finished = true;
          } catch {
            /* ignore */
          }
        }
      } finally {
        setMessages((prev) =>
          prev.map((m) => {
            if (m.id !== tempAiId || !m.streaming) return m;
            const content =
              m.content ||
              (m.status === "cancelled" ? "（已取消生成）" : "（连接已中断，回复可能已在后台完成，请刷新会话）");
            return { ...m, content, streaming: false };
          }),
        );
        setStreaming(false);
        abortRef.current = null;
        if (finished) {
          activeRunRef.current = null;
          storeActiveRun(null);
        }
        void refreshSessions();
        invalidate();
      }
      return true;
    } catch {
      activeRunRef.current = null;
      storeActiveRun(null);
      return false;
    }
  };

  // 首次进入：加载会话列表；优先恢复未完成的运行（断线重连），否则支持 ?session=ID 打开历史会话
  useEffect(() => {
    void refreshSessions();
    void (async () => {
      const resumed = await resumeActiveRun();
      if (resumed) return;
      const sid = searchParams.get("session");
      if (sid && /^\d+$/.test(sid) && !searchParams.get("prompt")) {
        void openSession(Number(sid));
      }
    })();
    return () => {
      abortRef.current?.abort();
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // 支持从其他页面通过 ?prompt=...&auto=1 直接发起对话
  useEffect(() => {
    const prompt = searchParams.get("prompt");
    if (!prompt) {
      handledPromptRef.current = "";
      return;
    }
    const auto = searchParams.get("auto") === "1";
    const key = `${prompt}|${auto ? "1" : "0"}`;
    if (handledPromptRef.current === key) return;
    handledPromptRef.current = key;
    const next = new URLSearchParams(searchParams);
    next.delete("prompt");
    next.delete("auto");
    next.delete("session");
    setSearchParams(next, { replace: true });
    if (auto) {
      setView("chat");
      setMessages([]);
      setSuggestions([]);
      void sendMessage(prompt, { sessionId: null });
    } else {
      setView("chat");
      setActiveSessionId(null);
      setMessages([]);
      setSuggestions([]);
      setInput(prompt);
      focusInput();
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [searchParams]);

  // 自动滚动到最新消息
  useEffect(() => {
    const el = scrollRef.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, [messages, suggestions, streaming, loadingSession]);

  // 输入框自适应高度
  useEffect(() => {
    const el = textareaRef.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${Math.min(el.scrollHeight, 150)}px`;
  }, [input]);

  const stop = () => {
    const run = activeRunRef.current;
    if (run?.runId) {
      // 通知后端取消后台生成：保留已生成内容并写入取消记录；事件流会收到 cancelled 事件
      void api.ai.cancelRun(run.runId).catch(() => abortRef.current?.abort());
      return;
    }
    abortRef.current?.abort();
  };

  const handleApproval = useCallback(
    async (messageId: number | string, traceId: string, approvalId: string, decision: "approve" | "reject") => {
      const sid = activeSessionRef.current;
      if (!sid) {
        toast("会话尚未建立，请刷新后重试", "error");
        return;
      }
      try {
        const res = decision === "approve" ? await api.ai.approveApproval(sid, approvalId) : await api.ai.rejectApproval(sid, approvalId);
        setMessages((prev) =>
          prev.map((m) => {
            if (m.id !== messageId) return m;
            return {
              ...m,
              tool_trace: m.tool_trace.map((t) =>
                t.id === traceId ? { ...t, status: res.status, summary: res.summary || t.summary, link: res.link ?? t.link } : t,
              ),
            };
          }),
        );
        toast(res.status === "cancelled" ? "已取消，未执行任何操作" : res.ok ? "已确认执行" : "执行失败，请查看原因");
        invalidate();
      } catch (err) {
        toast(errorMessage(err), "error");
      }
    },
    [invalidate, toast],
  );

  const onComposerKeyDown = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
      e.preventDefault();
      if (!streaming) void sendMessage();
    }
  };

  const deleteSession = (s: AISession) => {
    askConfirm({
      title: `删除会话「${s.title}」？`,
      description: "会话中的全部消息与工具调用记录会被删除，且无法恢复。",
      confirmText: "删除会话",
      danger: true,
      onConfirm: async () => {
        await api.ai.deleteSession(s.id);
        if (activeSessionRef.current === s.id) {
          if (abortRef.current) abortRef.current.abort();
          setActiveSessionId(null);
          setMessages([]);
          setSuggestions([]);
        }
        await refreshSessions();
        toast("会话已删除");
      },
    });
  };

  const grouped = useMemo(() => groupSessions(sessions), [sessions]);
  const activeSession = sessions.find((s) => s.id === activeSessionId) ?? null;
  // 模型配置仅管理员可见；普通成员即使内部状态误切到 settings 也会回落到对话
  const activeView: View = view === "settings" && !isAdmin ? "chat" : view;
  const title = activeView === "settings" ? "模型设置" : activeView === "api" ? "API 接入" : activeSession?.title || (messages[0]?.role === "user" ? messages[0].content.slice(0, 22) : "新对话");
  const me = meta?.current_user;

  return (
    <div className="page-scroll" style={{ overflow: "hidden", display: "flex" }}>
      <div className="page page-ai">
        <div className="ai-shell">
          {/* 左侧会话栏 */}
          <aside className="ai-side">
            <Button variant="primary" size="small" iconLeft={<Plus size={14} />} onClick={newChat} className="ai-side-new">
              新对话
            </Button>
            <div className="ai-side-label">会话记录</div>
            <div className="ai-sessions">
              {sessions.length === 0 ? (
                <div className="ai-side-empty">还没有历史会话。问小舟一个问题开始吧。</div>
              ) : (
                grouped.map((g) => (
                  <div key={g.label}>
                    <div className="ai-session-group">{g.label}</div>
                    {g.items.map((s) => (
                      <div
                        key={s.id}
                        className={`ai-session ${activeSessionId === s.id && view === "chat" ? "active" : ""}`}
                        onClick={() => void openSession(s.id)}
                        role="button"
                        tabIndex={0}
                        onKeyDown={(e) => {
                          if (e.key === "Enter") void openSession(s.id);
                        }}
                        title={`${s.title} · ${timeAgo(s.updated_at)}`}
                      >
                        <span className="ai-session-icon">
                          <MessageSquareText size={13} />
                        </span>
                        <span className="ai-session-title">{s.title}</span>
                        <button
                          type="button"
                          className="ai-session-del"
                          aria-label={`删除会话 ${s.title}`}
                          title="删除会话"
                          onClick={(e) => {
                            e.stopPropagation();
                            deleteSession(s);
                          }}
                        >
                          <Trash2 size={12} />
                        </button>
                      </div>
                    ))}
                  </div>
                ))
              )}
            </div>
            <div className="ai-side-foot">
              {isAdmin && (
                <button type="button" className={`ai-side-link ${activeView === "settings" ? "active" : ""}`} onClick={() => setView("settings")}>
                  <Settings size={15} />
                  模型设置
                  <span className={`ai-side-link-badge ${aiStatus?.mode === "llm" ? "llm" : "local"}`}>{aiStatus?.mode === "llm" ? "已连接" : "本地模式"}</span>
                </button>
              )}
              <button type="button" className={`ai-side-link ${activeView === "api" ? "active" : ""}`} onClick={() => setView("api")}>
                <Terminal size={15} />
                API 接入
                <span className="ai-side-link-badge">Agent</span>
              </button>
            </div>
          </aside>

          {/* 右侧主区域 */}
          <section className="ai-main">
            <div className="ai-top">
              <div className="ai-top-left">
                <span className="ai-avatar">
                  <Sparkles size={14} />
                </span>
                <span className="ai-top-title">{title}</span>
                {activeView === "chat" &&
                  (isAdmin ? (
                    <button type="button" className={`ai-mode-pill ${aiStatus?.mode === "llm" ? "llm" : ""}`} onClick={() => setView("settings")} title="查看或修改模型设置">
                      <span className="status-dot" />
                      {aiStatus?.mode === "llm" ? `${aiStatus.model}` : "本地模式"}
                    </button>
                  ) : (
                    <span className={`ai-mode-pill ${aiStatus?.mode === "llm" ? "llm" : ""}`} title="模型由管理员统一配置，所有成员共用">
                      <span className="status-dot" />
                      {aiStatus?.mode === "llm" ? `${aiStatus.model}` : "本地模式"}
                    </span>
                  ))}
              </div>
              <div className="ai-top-actions">
                {activeView !== "chat" ? (
                  <Button variant="secondary" size="small" iconLeft={<ArrowLeft size={13} />} onClick={() => setView("chat")}>
                    返回对话
                  </Button>
                ) : (
                  <>
                    {activeSession && (
                      <button type="button" className="icon-btn sm" title="删除当前会话" aria-label="删除当前会话" onClick={() => deleteSession(activeSession)}>
                        <Trash2 size={14} />
                      </button>
                    )}
                    <button type="button" className="icon-btn sm" title="新对话" aria-label="新对话" onClick={newChat}>
                      <SquarePen size={15} />
                    </button>
                  </>
                )}
              </div>
            </div>

            {activeView === "settings" ? (
              <SettingsPanel onBack={() => setView("chat")} />
            ) : activeView === "api" ? (
              <ApiPanel latestToken={latestToken} setLatestToken={setLatestToken} onBack={() => setView("chat")} />
            ) : loadingSession ? (
              <div className="ai-messages">
                <div style={{ display: "flex", justifyContent: "center", paddingTop: 60, color: "var(--muted)", gap: 8, fontSize: 12.5 }}>
                  <Spinner size={15} /> 正在加载会话…
                </div>
              </div>
            ) : messages.length === 0 ? (
              <div className="ai-welcome">
                <div className="ai-welcome-inner">
                  <span className="ai-welcome-mark">
                    <Sparkles size={22} />
                  </span>
                  <h2>今天想让小舟帮你做什么？</h2>
                  <p className="ai-welcome-sub">从一句模糊的想法开始，或者直接把重复的管理动作交给它——查看看板、澄清需求、拆解任务、写入完成说明，都可以在一个对话框里完成。</p>
                  <div className="ai-starters">
                    {STARTERS.map((s) => {
                      const Icon = s.icon;
                      return (
                        <button key={s.title} type="button" className="ai-starter" onClick={() => void sendMessage(s.prompt)}>
                          <span className={`ai-starter-icon ${s.tone}`}>
                            <Icon size={15} />
                          </span>
                          <span className="ai-starter-body">
                            <span className="ai-starter-title">{s.title}</span>
                            <span className="ai-starter-desc">{s.desc}</span>
                          </span>
                          <ArrowUpRight size={14} className="ai-starter-arrow" />
                        </button>
                      );
                    })}
                  </div>
                  <div className="ai-welcome-prompts">
                    <span className="ai-welcome-prompts-label">也可以试试</span>
                    {QUICK_PROMPTS.map((p) => (
                      <button key={p} type="button" className="ai-suggest-chip muted" onClick={() => void sendMessage(p)}>
                        {p}
                      </button>
                    ))}
                  </div>
                  <div className="ai-welcome-mode">
                    <span className={`status-dot ${aiStatus?.mode === "llm" ? "" : "local"}`} />
                    {aiStatus?.mode === "llm"
                      ? `已连接 ${aiStatus.model}（${aiStatus.provider}）${isAdmin ? "，工具调用已开启" : "，所有成员统一使用（由管理员配置）"}`
                      : isAdmin
                        ? "当前为本地模式，无需 API Key 即可完成查询、澄清、拆解与自动执行"
                        : "当前为本地模式（模型由管理员统一配置），仍可完成查询、澄清、拆解与自动执行"}
                    {isAdmin && (
                      <button type="button" className="text-link accent" style={{ marginLeft: 4 }} onClick={() => setView("settings")}>
                        切换模型
                      </button>
                    )}
                  </div>
                </div>
              </div>
            ) : (
              <div className="ai-messages" ref={scrollRef}>
                <div className="ai-thread">
                  {messages.map((m) => (
                    <MessageItem key={m.id} message={m} me={me} onApproval={handleApproval} />
                  ))}
                </div>
              </div>
            )}

            {view === "chat" && (
              <div className="ai-composer-wrap">
                {suggestions.length > 0 && (
                  <div className="ai-suggest-row">
                    {suggestions.map((s, i) => (
                      <button key={s + i} type="button" className={`ai-suggest-chip ${i === 0 ? "" : "muted"}`} onClick={() => void sendMessage(s)} disabled={streaming}>
                        {i === 0 && <Sparkles size={12} />}
                        {s}
                      </button>
                    ))}
                  </div>
                )}
                <div className="ai-composer">
                  <textarea
                    ref={textareaRef}
                    className="ai-textarea"
                    rows={1}
                    value={input}
                    onChange={(e) => setInput(e.target.value)}
                    onKeyDown={onComposerKeyDown}
                    placeholder={aiStatus?.mode === "llm" ? "描述你的想法或指令，例如：帮我把需求 #3 拆解为任务…" : "输入指令，例如：把需求 #3 拆解为任务 / 查看我的任务 / 帮我澄清一个新需求…"}
                    aria-label="给 AI 助手的消息"
                  />
                  <div className="ai-composer-foot">
                    <div className="ai-composer-hint">
                      <kbd>Enter</kbd> 发送
                      <span className="dot-sep">·</span>
                      <kbd>Shift</kbd>+<kbd>Enter</kbd> 换行
                      {streaming && (
                        <>
                          <span className="dot-sep">·</span>
                          <span style={{ color: "var(--accent)" }}>小舟正在处理…</span>
                        </>
                      )}
                    </div>
                    <div className="ai-composer-actions">
                      {streaming ? (
                        <button type="button" className="ai-send stop" onClick={stop} title="停止生成" aria-label="停止生成">
                          <Square size={13} fill="currentColor" />
                        </button>
                      ) : (
                        <button type="button" className="ai-send" onClick={() => void sendMessage()} disabled={!input.trim()} title="发送（Enter）" aria-label="发送">
                          <ArrowUp size={17} strokeWidth={2.4} />
                        </button>
                      )}
                    </div>
                  </div>
                </div>
                <div className="ai-composer-note">小舟会通过工具调用读写站点数据，重要变更请核对结果 · 删除与批量拆解等高风险操作会先弹出审批卡片，确认后才会执行</div>
              </div>
            )}
          </section>
        </div>
      </div>
    </div>
  );
}

/* ============================== 工具时间线 ============================== */

type ApprovalHandler = (messageId: number | string, traceId: string, approvalId: string, decision: "approve" | "reject") => Promise<void>;

function ToolTraceBlock({
  trace,
  live,
  messageId,
  onApproval,
}: {
  trace: ToolTrace[];
  live: boolean;
  messageId: number | string;
  onApproval: ApprovalHandler;
}) {
  const navigate = useNavigate();
  const [open, setOpen] = useState(live || trace.some((t) => t.status === "pending"));
  const [expanded, setExpanded] = useState<string | null>(null);
  const [busyId, setBusyId] = useState<string | null>(null);

  useEffect(() => {
    if (live) setOpen(true);
  }, [live]);

  if (trace.length === 0) return null;
  const running = trace.some((t) => t.status === "running");
  const pendingCount = trace.filter((t) => t.status === "pending").length;
  const errorCount = trace.filter((t) => t.status === "error").length;
  const runningItem = trace.find((t) => t.status === "running");
  const headText = running
    ? `正在执行：${runningItem?.label ?? "工具调用"}…`
    : pendingCount > 0
      ? `有 ${pendingCount} 个操作等待确认`
      : `执行了 ${trace.length} 个操作${errorCount > 0 ? ` · ${errorCount} 个失败` : ""}`;

  const decide = async (t: ToolTrace, decision: "approve" | "reject") => {
    if (!t.approval_id || busyId) return;
    setBusyId(t.id);
    try {
      await onApproval(messageId, t.id, t.approval_id, decision);
    } finally {
      setBusyId(null);
    }
  };

  const statusFallback = (status: ToolTrace["status"]) =>
    status === "error" ? "执行失败" : status === "pending" ? "等待确认" : status === "cancelled" ? "已取消" : "已完成";

  return (
    <div className={`trace ${open ? "open" : ""}`}>
      <button type="button" className="trace-head" onClick={() => setOpen((v) => !v)} aria-expanded={open}>
        <span className="trace-head-icon">
          {running ? (
            <Spinner size={12} />
          ) : pendingCount > 0 ? (
            <AlertTriangle size={13} style={{ color: "var(--amber-strong)" }} />
          ) : errorCount > 0 ? (
            <AlertTriangle size={13} style={{ color: "var(--red)" }} />
          ) : (
            <ListChecks size={14} />
          )}
        </span>
        <span className="trace-head-text">{headText}</span>
        <span className="trace-head-meta">
          {trace.length} 步 · {open ? "收起" : "展开"}
        </span>
        <ChevronDown size={14} className="trace-chevron" />
      </button>
      {open && (
        <div className="trace-items">
          {trace.map((t, idx) => {
            const key = `${t.id}-${idx}`;
            const isExpanded = expanded === key;
            const busy = busyId === t.id;
            return (
              <div
                key={key}
                className={`trace-item ${t.status === "running" ? "running" : ""} ${t.status === "pending" ? "pending" : ""} ${isExpanded ? "expanded" : ""}`}
                onClick={() => setExpanded(isExpanded ? null : key)}
                title="点击展开或收起摘要"
              >
                <span className={`trace-status ${t.status}`}>
                  {t.status === "running" ? (
                    <Spinner size={11} />
                  ) : t.status === "success" ? (
                    <CheckCircle2 size={13} />
                  ) : t.status === "pending" ? (
                    <AlertTriangle size={13} />
                  ) : (
                    <XCircle size={13} />
                  )}
                </span>
                <span className="trace-label">{t.label}</span>
                <span className="trace-summary">{t.status === "running" ? "执行中…" : t.summary || statusFallback(t.status)}</span>
                {t.status === "pending" && t.approval_id && (
                  <span className="trace-approval" onClick={(e) => e.stopPropagation()}>
                    <button type="button" className="trace-approval-btn danger" disabled={busy} onClick={() => void decide(t, "approve")}>
                      {busy ? "执行中…" : "确认执行"}
                    </button>
                    <button type="button" className="trace-approval-btn" disabled={busy} onClick={() => void decide(t, "reject")}>
                      取消
                    </button>
                  </span>
                )}
                {t.link && t.status !== "running" && t.status !== "pending" && (
                  <button
                    type="button"
                    className="trace-link"
                    onClick={(e) => {
                      e.stopPropagation();
                      navigate(t.link!);
                    }}
                  >
                    查看 <ArrowUpRight size={11} />
                  </button>
                )}
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}

/* ============================== 思考过程 ============================== */

function ThinkingBlock({ text, live }: { text: string; live: boolean }) {
  const [open, setOpen] = useState(false);
  const content = text.trim();
  if (!content) return null;
  return (
    <div className={`thinking-block ${open ? "open" : ""}`}>
      <button
        type="button"
        className="thinking-head"
        onClick={() => setOpen((v) => !v)}
        aria-expanded={open}
        title={open ? "收起思考过程" : "展开思考过程"}
      >
        <span className="thinking-head-icon">
          <Brain size={13} />
        </span>
        <span className="thinking-head-text">{live ? "正在思考…" : "思考过程"}</span>
        <span className="thinking-head-meta">{open ? "收起" : "展开"}</span>
        <ChevronDown size={14} className="thinking-chevron" />
      </button>
      {open && <div className="thinking-body">{content}</div>}
    </div>
  );
}

/* ============================== 消息 ============================== */

function MessageItem({
  message,
  me,
  onApproval,
}: {
  message: UIMessage;
  me: { name: string; color: string; is_ai: boolean } | null | undefined;
  onApproval: ApprovalHandler;
}) {
  if (message.role === "user") {
    return (
      <div className="msg user">
        <div className="msg-user-bubble">{message.content}</div>
      </div>
    );
  }
  const hasContent = message.content.trim().length > 0;
  const reasoning = (message.reasoning_content || "").trim();
  return (
    <div className="msg">
      <span className="msg-avatar">
        <Sparkles size={13} />
      </span>
      <div className="msg-body">
        <div className="msg-name-row">
          <span className="msg-name">小舟</span>
          <span className="msg-time" style={message.status === "cancelled" ? { color: "var(--red)" } : undefined}>
            {message.streaming ? "正在回复…" : message.status === "cancelled" ? "已取消" : fmtDateTime(message.created_at)}
          </span>
        </div>
        <ThinkingBlock text={reasoning} live={Boolean(message.streaming) && !hasContent} />
        <ToolTraceBlock trace={message.tool_trace} live={Boolean(message.streaming)} messageId={message.id} onApproval={onApproval} />
        {message.error && (
          <div className="ai-error-box">
            <AlertTriangle size={13} />
            <span>{message.error}</span>
          </div>
        )}
        {hasContent ? (
          <div className={`msg-content ${message.streaming ? "streaming" : ""}`}>
            <Markdown text={message.content} />
          </div>
        ) : message.status === "cancelled" ? (
          <div className="muted" style={{ fontSize: 12 }}>
            已取消生成，未产生回复内容。
          </div>
        ) : message.streaming && !reasoning ? (
          <div className="thinking-dots" aria-label="小舟正在思考">
            <span />
            <span />
            <span />
          </div>
        ) : null}
      </div>
    </div>
  );
}
