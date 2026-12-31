import { useCallback, useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { Bell, CheckCheck } from "lucide-react";
import { api } from "../lib/api";
import { errorMessage, useApp } from "../lib/store";
import { timeAgo } from "../lib/format";
import type { AppNotification } from "../lib/types";
import { Avatar, Spinner } from "./ui";

/** 顶栏站内通知：未读角标、通知面板、点击跳转并标记已读、全部已读；每 30 秒轮询一次。 */
export function NotificationBell() {
  const navigate = useNavigate();
  const { toast } = useApp();
  const [open, setOpen] = useState(false);
  const [items, setItems] = useState<AppNotification[]>([]);
  const [unread, setUnread] = useState(0);
  const [loading, setLoading] = useState(false);
  const [markingAll, setMarkingAll] = useState(false);
  const wrapRef = useRef<HTMLDivElement>(null);

  const load = useCallback(async (silent = true) => {
    if (!silent) setLoading(true);
    try {
      const res = await api.notifications.list({ limit: 20 });
      setItems(res.items);
      setUnread(res.unread);
    } catch {
      /* 通知轮询失败不打断主流程 */
    } finally {
      if (!silent) setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
    const timer = window.setInterval(() => void load(), 30000);
    return () => window.clearInterval(timer);
  }, [load]);

  useEffect(() => {
    if (!open) return;
    void load(false);
    const onDown = (e: MouseEvent) => {
      if (wrapRef.current && !wrapRef.current.contains(e.target as Node)) setOpen(false);
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setOpen(false);
    };
    document.addEventListener("mousedown", onDown);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onDown);
      document.removeEventListener("keydown", onKey);
    };
  }, [open, load]);

  const openItem = async (n: AppNotification) => {
    setOpen(false);
    if (!n.is_read) {
      try {
        await api.notifications.markRead(n.id);
        setUnread((count) => Math.max(0, count - 1));
        setItems((prev) => prev.map((item) => (item.id === n.id ? { ...item, is_read: true } : item)));
      } catch {
        /* 标记失败不影响跳转 */
      }
    }
    if (n.link) navigate(n.link);
  };

  const markAll = async () => {
    if (markingAll || unread === 0) return;
    setMarkingAll(true);
    try {
      await api.notifications.markAllRead();
      setUnread(0);
      setItems((prev) => prev.map((item) => ({ ...item, is_read: true })));
    } catch (err) {
      toast(errorMessage(err), "error");
    } finally {
      setMarkingAll(false);
    }
  };

  return (
    <div className="notif-wrap" ref={wrapRef}>
      <button
        type="button"
        className={`topbar-icon-link notif-bell ${open ? "active" : ""}`}
        onClick={() => setOpen((v) => !v)}
        aria-label={`通知${unread > 0 ? `，${unread} 条未读` : ""}`}
        aria-expanded={open}
        title="站内通知"
      >
        <Bell size={16} />
        {unread > 0 && <span className="notif-badge">{unread > 99 ? "99+" : unread}</span>}
      </button>
      {open && (
        <div className="notif-panel" role="dialog" aria-label="站内通知">
          <div className="notif-head">
            <div className="notif-head-title">
              通知 {unread > 0 && <span className="card-count">{unread}</span>}
            </div>
            <button type="button" className="text-link accent" onClick={() => void markAll()} disabled={unread === 0 || markingAll}>
              <CheckCheck size={13} /> {markingAll ? "处理中…" : "全部已读"}
            </button>
          </div>
          <div className="notif-list">
            {loading ? (
              <div className="notif-empty">
                <Spinner size={13} /> 正在加载…
              </div>
            ) : items.length === 0 ? (
              <div className="notif-empty">暂无通知。评论中 @成员 可提醒对方查看。</div>
            ) : (
              items.map((n) => (
                <button key={n.id} type="button" className={`notif-item ${n.is_read ? "read" : ""}`} onClick={() => void openItem(n)}>
                  <span className="notif-avatar">
                    <Avatar user={n.actor} size="sm" />
                  </span>
                  <span className="notif-body">
                    <span className="notif-title">
                      {!n.is_read && <span className="notif-dot" />}
                      {n.title}
                    </span>
                    {n.content && <span className="notif-content">{n.content}</span>}
                    <span className="notif-meta">
                      {n.type === "mention" ? "提及" : "评论"} · {timeAgo(n.created_at)}
                    </span>
                  </span>
                </button>
              ))
            )}
          </div>
        </div>
      )}
    </div>
  );
}
