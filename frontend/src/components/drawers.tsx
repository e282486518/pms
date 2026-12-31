import { useCallback, useEffect, useState, type ReactNode } from "react";
import { useNavigate } from "react-router-dom";
import {
  AlertCircle,
  ArrowUpRight,
  AtSign,
  BookOpen,
  Bug as BugIcon,
  CalendarDays,
  CheckCircle2,
  Circle,
  CircleDashed,
  Clock,
  ExternalLink,
  FileText,
  FolderKanban,
  ListChecks,
  MessageSquare,
  Pencil,
  PlayCircle,
  Send,
  Sparkles,
  SquarePen,
  Tag,
  Trash2,
  User as UserIcon,
  X,
} from "lucide-react";
import { Button } from "@openuidev/react-ui/Button";
import { TextArea } from "@openuidev/react-ui/TextArea";
import { api } from "../lib/api";
import { errorMessage, useApp } from "../lib/store";
import { dueInfo, fmtDate, fmtDateTime, labelOf, parseChecklist, stripMarkdown, timeAgo } from "../lib/format";
import type { BugDetail, Comment, RequirementDetail, TaskDetail, User } from "../lib/types";
import { Avatar, DrawerShell, ErrorBlock, InfoRow, PriorityLabel, ProjectTag, Spinner, StatusPill } from "./ui";
import { Markdown } from "./Markdown";
import { MarkdownImageButton } from "./MarkdownImageButton";
import { AttachmentsPanel } from "./AttachmentsPanel";

export function EntityDrawers() {
  const { drawer, closeDrawer } = useApp();
  if (!drawer) return null;
  if (drawer.type === "task") return <TaskDrawer key={drawer.id} id={drawer.id} onClose={closeDrawer} />;
  if (drawer.type === "requirement") return <RequirementDrawer key={drawer.id} id={drawer.id} onClose={closeDrawer} />;
  if (drawer.type === "bug") return <BugDrawer key={drawer.id} id={drawer.id} onClose={closeDrawer} />;
  return null;
}

function DrawerHeader({ code, project, onClose, icon }: { code: string; project: RequirementDetail["project"]; onClose: () => void; icon?: ReactNode }) {
  return (
    <div className="drawer-head">
      <div className="drawer-head-left">
        <span className="code">{code}</span>
        {project && <ProjectTag project={project} showName />}
        {icon}
      </div>
      <button type="button" className="icon-btn sm" onClick={onClose} aria-label="关闭详情">
        <X size={17} />
      </button>
    </div>
  );
}

function DueChip({ date, done }: { date: string | null; done?: boolean }) {
  const info = dueInfo(date);
  if (!date) {
    return (
      <span className="pill pill-gray">
        <CalendarDays size={11} /> 未设置截止
      </span>
    );
  }
  const tone = done ? "pill-gray" : info.tone === "overdue" ? "pill-red" : info.tone === "today" ? "pill-amber" : "pill-outline";
  return (
    <span className={`pill ${tone}`}>
      <CalendarDays size={11} /> {info.tone === "normal" ? fmtDate(date) : info.text}
    </span>
  );
}

/* ============================== 评论 ============================== */

export function CommentSection({
  entityType,
  entityId,
  comments,
  onPosted,
}: {
  entityType: "project" | "requirement" | "task" | "bug";
  entityId: number;
  comments: Comment[];
  onPosted: () => void | Promise<void>;
}) {
  const { meta, invalidate, toast } = useApp();
  const [content, setContent] = useState("");
  const [posting, setPosting] = useState(false);
  const [mentionOpen, setMentionOpen] = useState(false);
  const me = meta?.current_user;
  const mentionCandidates = (meta?.users ?? []).filter((u) => !u.is_ai && u.id !== me?.id);

  const insertMention = (user: User) => {
    setContent((prev) => {
      const base = prev.replace(/\s+$/, "");
      const prefix = base ? `${base} ` : "";
      return `${prefix}@${user.name} `;
    });
    setMentionOpen(false);
  };

  const submit = async () => {
    const text = content.trim();
    if (!text || posting) return;
    setPosting(true);
    try {
      const group =
        entityType === "requirement"
          ? api.requirements
          : entityType === "task"
            ? api.tasks
            : entityType === "bug"
              ? api.bugs
              : api.projects;
      await group.comment(entityId, text);
      setContent("");
      await onPosted();
      invalidate();
    } catch (err) {
      toast(errorMessage(err), "error");
    } finally {
      setPosting(false);
    }
  };

  return (
    <div className="drawer-section">
      <div className="drawer-section-head">
        <div className="drawer-section-title">
          <MessageSquare /> 评论 {comments.length > 0 && <span className="card-count">{comments.length}</span>}
        </div>
      </div>
      {comments.length > 0 ? (
        <div className="comment-list">
          {comments.map((c) => (
            <div key={c.id} className="comment-item">
              <Avatar user={c.user} size="sm" />
              <div className="comment-main">
                <div className="comment-head">
                  <span className="comment-author">{c.user?.name ?? "未知成员"}</span>
                  <span className="comment-time" title={fmtDateTime(c.created_at)}>
                    {timeAgo(c.created_at)}
                  </span>
                </div>
                <div className="comment-bubble comment-bubble-md">
                  <Markdown text={c.content} />
                </div>
              </div>
            </div>
          ))}
        </div>
      ) : (
        <div className="drawer-empty-inline">还没有评论，补充背景、结论或验证结果吧。</div>
      )}
      <div className="comment-form">
        <Avatar user={me} size="sm" />
        <div className="comment-input-wrap">
          <TextArea
            rows={1}
            value={content}
            onChange={(e) => setContent(e.target.value)}
            placeholder="写下评论…（支持 Markdown、图片与 @成员，Ctrl + Enter 发送）"
            onKeyDown={(e) => {
              if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) {
                e.preventDefault();
                void submit();
              }
            }}
          />
          <div className="mention-row">
            <MarkdownImageButton value={content} onChange={setContent} label="插入图片" />
            <button
              type="button"
              className="md-image-btn"
              onClick={() => setMentionOpen((v) => !v)}
              disabled={mentionCandidates.length === 0}
              title="提及成员：对方会收到站内通知"
            >
              <AtSign size={14} /> 提及成员
            </button>
          </div>
          {mentionOpen && mentionCandidates.length > 0 && (
            <div className="mention-picker">
              {mentionCandidates.map((u) => (
                <button key={u.id} type="button" className="mention-option" onClick={() => insertMention(u)}>
                  <Avatar user={u} size="xs" />
                  <span>{u.name}</span>
                </button>
              ))}
            </div>
          )}
        </div>
        <Button
          variant="primary"
          size="small"
          onClick={() => void submit()}
          disabled={posting || !content.trim()}
          iconLeft={posting ? <Spinner size={11} /> : <Send size={13} />}
        >
          发送
        </Button>
      </div>
    </div>
  );
}

/* ============================== 任务详情抽屉 ============================== */

function TaskDrawer({ id, onClose }: { id: number; onClose: () => void }) {
  const { version, invalidate, openForm, openDrawer, askConfirm, toast } = useApp();
  const navigate = useNavigate();
  const [task, setTask] = useState<TaskDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    try {
      const data = await api.tasks.get(id);
      setTask(data);
      setError(null);
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setLoading(false);
    }
  }, [id]);

  useEffect(() => {
    void load();
  }, [load, version]);

  if (loading && !task) {
    return (
      <DrawerShell onClose={onClose}>
        <div className="drawer-head">
          <span className="skeleton skeleton-line" style={{ width: 120 }} />
          <button type="button" className="icon-btn sm" onClick={onClose}><X size={17} /></button>
        </div>
        <div className="drawer-body">
          <div className="skeleton" style={{ height: 26, width: "70%", marginBottom: 14 }} />
          <div className="skeleton skeleton-line" style={{ width: "40%" }} />
          <div className="skeleton" style={{ height: 110, marginTop: 18, borderRadius: 10 }} />
        </div>
      </DrawerShell>
    );
  }

  if (error || !task) {
    return (
      <DrawerShell onClose={onClose}>
        <div className="drawer-head">
          <span className="code">TASK</span>
          <button type="button" className="icon-btn sm" onClick={onClose}><X size={17} /></button>
        </div>
        <div className="drawer-body">
          <ErrorBlock message={error ?? "任务不存在"} onRetry={() => void load()} />
        </div>
      </DrawerShell>
    );
  }

  const checklist = parseChecklist(task.acceptance_criteria);
  const due = dueInfo(task.due_date);
  const me = task.assignee;

  const changeStatus = async (status: string, label: string) => {
    if (busy) return;
    setBusy(true);
    try {
      const updated = await api.tasks.update(task.id, { status });
      setTask(updated);
      toast(label);
      invalidate();
    } catch (err) {
      toast(errorMessage(err), "error");
    } finally {
      setBusy(false);
    }
  };

  const remove = () => {
    askConfirm({
      title: `删除任务 TASK-${task.id}？`,
      description: "删除后，任务的评论与动态会一并移除，且无法恢复。关联 BUG 会保留并解除关联。",
      confirmText: "删除任务",
      danger: true,
      onConfirm: async () => {
        await api.tasks.remove(task.id);
        toast("任务已删除");
        onClose();
        invalidate();
      },
    });
  };

  const askAi = () => {
    onClose();
    navigate(`/ai?prompt=${encodeURIComponent(`读取任务 TASK-${task.id} 并自动完成`)}&auto=1`);
  };

  return (
    <DrawerShell onClose={onClose}>
      <DrawerHeader code={`TASK-${task.id}`} project={task.project} onClose={onClose} />
      <div className="drawer-body">
        <div className="drawer-title-row">
          <h2 className="drawer-title">{task.title}</h2>
          <div className="drawer-title-actions">
            <button type="button" className="icon-btn sm bordered" title="编辑任务" onClick={() => openForm("task", { mode: "edit", id: task.id })}>
              <Pencil size={14} />
            </button>
            <button type="button" className="icon-btn sm" title="删除任务" onClick={remove}>
              <Trash2 size={14} />
            </button>
          </div>
        </div>
        <div className="drawer-meta-row">
          <StatusPill group="task_status" value={task.status} />
          <PriorityLabel priority={task.priority} />
          <DueChip date={task.due_date} done={task.status === "done" || task.status === "cancelled"} />
        </div>

        <div className="quick-actions">
          {task.status === "todo" && (
            <>
              <Button variant="primary" size="small" iconLeft={<PlayCircle size={14} />} disabled={busy} onClick={() => void changeStatus("doing", "已开始处理，任务移至进行中")}>
                开始处理
              </Button>
              <Button variant="secondary" size="small" iconLeft={<CheckCircle2 size={14} />} disabled={busy} onClick={() => void changeStatus("done", "任务已完成")}>
                标记完成
              </Button>
            </>
          )}
          {task.status === "doing" && (
            <>
              <Button variant="primary" size="small" iconLeft={<CheckCircle2 size={14} />} disabled={busy} onClick={() => void changeStatus("done", "任务已完成")}>
                标记完成
              </Button>
              <Button variant="secondary" size="small" iconLeft={<CircleDashed size={14} />} disabled={busy} onClick={() => void changeStatus("todo", "已退回待处理")}>
                退回待处理
              </Button>
            </>
          )}
          {task.status === "done" && (
            <Button variant="secondary" size="small" iconLeft={<PlayCircle size={14} />} disabled={busy} onClick={() => void changeStatus("doing", "已重新打开，任务回到进行中")}>
              重新打开
            </Button>
          )}
          {task.status === "cancelled" && (
            <Button variant="secondary" size="small" iconLeft={<CircleDashed size={14} />} disabled={busy} onClick={() => void changeStatus("todo", "任务已恢复为待处理")}>
              恢复为待处理
            </Button>
          )}
          {(task.status === "todo" || task.status === "doing") && (
            <button type="button" className="chip accent" onClick={askAi} title="跳转到 AI 助手，读取该任务并自动完成">
              <Sparkles size={13} /> 让 AI 完成
            </button>
          )}
        </div>

        <div className="drawer-section">
          <div className="prop-grid">
            <div className="prop-item">
              <span className="prop-label">所属项目</span>
              <span className="prop-value">
                {task.project ? (
                  <button type="button" className="text-link" style={{ color: "var(--ink)", fontWeight: 550 }} onClick={() => { onClose(); navigate(`/projects/${task.project_id}`); }}>
                    <ProjectTag project={task.project} showName />
                  </button>
                ) : (
                  "—"
                )}
              </span>
            </div>
            <div className="prop-item">
              <span className="prop-label">关联需求</span>
              <span className="prop-value">
                {task.requirement ? (
                  <button type="button" className="text-link accent" style={{ fontWeight: 560 }} onClick={() => openDrawer("requirement", task.requirement_id!)}>
                    <BookOpen size={12} /> REQ-{task.requirement.id} {stripMarkdown(task.requirement.title, 16)}
                  </button>
                ) : (
                  <span className="muted">未关联</span>
                )}
              </span>
            </div>
            <div className="prop-item">
              <span className="prop-label">负责人</span>
              <span className="prop-value">
                {me ? (
                  <>
                    <Avatar user={me} size="xs" /> {me.name}
                    {me.is_ai && <span className="tag" style={{ background: "var(--accent-soft)", color: "var(--accent-600)" }}>AI 可执行</span>}
                  </>
                ) : (
                  <span className="muted">未分配</span>
                )}
              </span>
            </div>
            <div className="prop-item">
              <span className="prop-label">截止日期</span>
              <span className="prop-value">
                <span className={task.due_date && due.tone === "overdue" && !["done", "cancelled"].includes(task.status) ? "cell-due-overdue" : ""}>
                  {task.due_date ? `${fmtDate(task.due_date, true)}${["todo", "doing"].includes(task.status) && due.tone !== "normal" && due.tone !== "none" ? `（${due.text}）` : ""}` : "未设置"}
                </span>
              </span>
            </div>
            <div className="prop-item">
              <span className="prop-label">工时</span>
              <span className="prop-value num">
                {task.consumed_hours || 0}h <span className="muted" style={{ fontWeight: 400 }}>/ 预估 {task.estimate_hours || 0}h</span>
              </span>
            </div>
            <div className="prop-item">
              <span className="prop-label">创建人 / 创建时间</span>
              <span className="prop-value">
                {task.creator?.name ?? "—"} <span className="muted">· {fmtDateTime(task.created_at, false)}</span>
              </span>
            </div>
            {task.completed_at && (
              <div className="prop-item">
                <span className="prop-label">完成时间</span>
                <span className="prop-value">{fmtDateTime(task.completed_at)}</span>
              </div>
            )}
            <div className="prop-item span-2">
              <span className="prop-label">标签</span>
              <span className="prop-value">
                {task.tags.length > 0 ? task.tags.map((t) => <span key={t} className="tag">#{t}</span>) : <span className="muted">无标签</span>}
              </span>
            </div>
          </div>
        </div>

        <div className="drawer-section">
          <div className="drawer-section-head">
            <div className="drawer-section-title">
              <FileText /> 任务描述
            </div>
          </div>
          {task.description ? <Markdown text={task.description} /> : <div className="drawer-empty-inline">还没有任务描述，点击右上角编辑补充背景与范围。</div>}
        </div>

        <div className="drawer-section">
          <div className="drawer-section-head">
            <div className="drawer-section-title">
              <ListChecks /> 完成标准
            </div>
          </div>
          {checklist.length > 0 ? (
            <div className="check-list">
              {checklist.map((item, i) => (
                <div key={i} className={`check-item ${task.status === "done" ? "done" : ""}`}>
                  {task.status === "done" ? <CheckCircle2 /> : <Circle />}
                  <span>{item}</span>
                </div>
              ))}
            </div>
          ) : (
            <div className="drawer-empty-inline">尚未填写完成标准。加上可验证的标准，AI 执行时会更有依据。</div>
          )}
        </div>

        {task.completion_note && (
          <div className="drawer-section">
            <div className="drawer-section-head">
              <div className="drawer-section-title">
                <CheckCircle2 /> 完成说明
              </div>
              {task.status === "done" && <span className="pill pill-green">已完成</span>}
            </div>
            <div className="completion-box">
              <Markdown text={task.completion_note} />
            </div>
          </div>
        )}

        <AttachmentsPanel entityType="task" entityId={task.id} />

        <CommentSection entityType="task" entityId={task.id} comments={task.comments} onPosted={load} />
      </div>
    </DrawerShell>
  );
}

/* ============================== 需求详情抽屉 ============================== */

function RequirementDrawer({ id, onClose }: { id: number; onClose: () => void }) {
  const { version, invalidate, openForm, openDrawer, askConfirm, toast } = useApp();
  const navigate = useNavigate();
  const [req, setReq] = useState<RequirementDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    try {
      const data = await api.requirements.get(id);
      setReq(data);
      setError(null);
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setLoading(false);
    }
  }, [id]);

  useEffect(() => {
    void load();
  }, [load, version]);

  if (loading && !req) {
    return (
      <DrawerShell onClose={onClose}>
        <div className="drawer-head">
          <span className="skeleton skeleton-line" style={{ width: 120 }} />
          <button type="button" className="icon-btn sm" onClick={onClose}><X size={17} /></button>
        </div>
        <div className="drawer-body">
          <div className="skeleton" style={{ height: 26, width: "72%", marginBottom: 14 }} />
          <div className="skeleton" style={{ height: 120, borderRadius: 10 }} />
        </div>
      </DrawerShell>
    );
  }
  if (error || !req) {
    return (
      <DrawerShell onClose={onClose}>
        <div className="drawer-head">
          <span className="code">REQ</span>
          <button type="button" className="icon-btn sm" onClick={onClose}><X size={17} /></button>
        </div>
        <div className="drawer-body">
          <ErrorBlock message={error ?? "需求不存在"} onRetry={() => void load()} />
        </div>
      </DrawerShell>
    );
  }

  const checklist = parseChecklist(req.acceptance_criteria);
  const progressPct = req.task_total ? Math.round((req.task_done / req.task_total) * 100) : 0;

  const quickStatus = async (status: string, msg: string) => {
    setBusy(true);
    try {
      const updated = await api.requirements.update(req.id, { status });
      setReq(updated);
      toast(msg);
      invalidate();
    } catch (err) {
      toast(errorMessage(err), "error");
    } finally {
      setBusy(false);
    }
  };

  const askAi = (prompt: string) => {
    onClose();
    navigate(`/ai?prompt=${encodeURIComponent(prompt)}&auto=1`);
  };

  const remove = () => {
    askConfirm({
      title: `删除需求 REQ-${req.id}？`,
      description: "关联的任务与 BUG 会保留并解除关联，需求的评论与动态会被删除，且无法恢复。",
      confirmText: "删除需求",
      danger: true,
      onConfirm: async () => {
        await api.requirements.remove(req.id);
        toast("需求已删除");
        onClose();
        invalidate();
      },
    });
  };

  let nextAction: { status: string; label: string; msg: string } | null = null;
  if (req.status === "clarifying" || req.status === "draft") nextAction = { status: "confirmed", label: "确认需求", msg: "需求已确认，可以开始拆解任务" };
  else if (req.status === "confirmed") nextAction = { status: "in_progress", label: "开始开发", msg: "需求已进入开发中" };
  else if (req.status === "in_progress") nextAction = { status: "done", label: "标记完成", msg: "需求已完成" };

  return (
    <DrawerShell onClose={onClose} wide>
      <DrawerHeader code={`REQ-${req.id}`} project={req.project} onClose={onClose} />
      <div className="drawer-body">
        <div className="drawer-title-row">
          <h2 className="drawer-title">{req.title}</h2>
          <div className="drawer-title-actions">
            <button type="button" className="icon-btn sm bordered" title="编辑需求" onClick={() => openForm("requirement", { mode: "edit", id: req.id })}>
              <Pencil size={14} />
            </button>
            <button type="button" className="icon-btn sm" title="删除需求" onClick={remove}>
              <Trash2 size={14} />
            </button>
          </div>
        </div>
        <div className="drawer-meta-row">
          <StatusPill group="requirement_status" value={req.status} />
          <PriorityLabel priority={req.priority} />
          <span className="pill pill-outline">
            <Tag size={11} /> {labelOf(null, "requirement_category", req.category)}
          </span>
          {req.source && <span className="pill pill-outline">来源 · {req.source}</span>}
        </div>

        <div className="quick-actions">
          <Button variant="primary" size="small" iconLeft={<Sparkles size={14} />} onClick={() => askAi(`帮我澄清需求 #${req.id}`)}>
            AI 澄清
          </Button>
          <Button variant="secondary" size="small" iconLeft={<ListChecks size={14} />} onClick={() => askAi(`把需求 #${req.id} 拆解为任务`)}>
            拆解为任务
          </Button>
          {nextAction && (
            <Button variant="secondary" size="small" disabled={busy} onClick={() => void quickStatus(nextAction!.status, nextAction!.msg)}>
              {nextAction.label}
            </Button>
          )}
        </div>

        <div className="drawer-section">
          <div className="prop-grid">
            <div className="prop-item">
              <span className="prop-label">所属项目</span>
              <span className="prop-value">
                <button type="button" className="text-link" style={{ color: "var(--ink)", fontWeight: 550 }} onClick={() => { onClose(); navigate(`/projects/${req.project_id}`); }}>
                  <ProjectTag project={req.project} showName />
                </button>
              </span>
            </div>
            <div className="prop-item">
              <span className="prop-label">负责人</span>
              <span className="prop-value">
                {req.assignee ? (
                  <>
                    <Avatar user={req.assignee} size="xs" /> {req.assignee.name}
                  </>
                ) : (
                  <span className="muted">未分配</span>
                )}
              </span>
            </div>
            <div className="prop-item">
              <span className="prop-label">创建人 / 更新时间</span>
              <span className="prop-value">
                {req.creator?.name ?? "—"} <span className="muted">· {timeAgo(req.updated_at)}</span>
              </span>
            </div>
            <div className="prop-item">
              <span className="prop-label">关联任务进度</span>
              <span className="prop-value">
                {req.task_total > 0 ? (
                  <>
                    <span className="num" style={{ fontWeight: 650 }}>
                      {req.task_done}/{req.task_total}
                    </span>
                    <span className="muted" style={{ fontWeight: 400 }}>· {progressPct}%</span>
                  </>
                ) : (
                  <span className="muted">尚未拆解任务</span>
                )}
              </span>
              {req.task_total > 0 && (
                <div className="progress" style={{ marginTop: 4 }}>
                  <div className="progress-bar" style={{ width: `${progressPct}%` }} />
                </div>
              )}
            </div>
          </div>
        </div>

        <div className="drawer-section">
          <div className="drawer-section-head">
            <div className="drawer-section-title">
              <FileText /> 需求描述
            </div>
          </div>
          {req.description ? <Markdown text={req.description} /> : <div className="drawer-empty-inline">还没有描述。可以让 AI 助手通过几个问题帮你澄清。</div>}
        </div>

        <div className="drawer-section">
          <div className="drawer-section-head">
            <div className="drawer-section-title">
              <ListChecks /> 验收标准 {checklist.length > 0 && <span className="card-count">{checklist.length}</span>}
            </div>
          </div>
          {checklist.length > 0 ? (
            <div className="check-list">
              {checklist.map((item, i) => (
                <div key={i} className="check-item">
                  <Circle />
                  <span>{item}</span>
                </div>
              ))}
            </div>
          ) : (
            <div className="drawer-empty-inline">尚未填写验收标准，点击「AI 澄清」补齐可验证的标准。</div>
          )}
        </div>

        <div className="drawer-section">
          <div className="drawer-section-head">
            <div className="drawer-section-title">
              <ListChecks /> 关联任务 {req.tasks.length > 0 && <span className="card-count">{req.tasks.length}</span>}
            </div>
            <button type="button" className="text-link accent" onClick={() => openForm("task", { mode: "create", defaults: { project_id: req.project_id, requirement_id: req.id } })}>
              + 新建任务
            </button>
          </div>
          {req.tasks.length > 0 ? (
            <div className="related-list">
              {req.tasks.map((t) => (
                <button key={t.id} type="button" className="related-item" onClick={() => openDrawer("task", t.id)}>
                  {t.status === "done" ? (
                    <CheckCircle2 className="done-status-icon" style={{ color: "var(--green)" }} />
                  ) : t.status === "doing" ? (
                    <PlayCircle className="done-status-icon" style={{ color: "var(--blue)" }} />
                  ) : (
                    <CircleDashed className="done-status-icon" style={{ color: "var(--muted-2)" }} />
                  )}
                  <span className="code code-light">TASK-{t.id}</span>
                  <span className="related-title">{t.title}</span>
                  {t.assignee && <Avatar user={t.assignee} size="xs" />}
                  <span className="code code-light">{labelOf(null, "task_status", t.status)}</span>
                </button>
              ))}
            </div>
          ) : (
            <div className="drawer-empty-inline">还没有关联任务。可以点击「拆解为任务」让 AI 生成 4-7 个可执行任务。</div>
          )}
        </div>

        <AttachmentsPanel entityType="requirement" entityId={req.id} />

        <CommentSection entityType="requirement" entityId={req.id} comments={req.comments} onPosted={load} />
      </div>
    </DrawerShell>
  );
}

/* ============================== BUG 详情抽屉 ============================== */

function BugDrawer({ id, onClose }: { id: number; onClose: () => void }) {
  const { version, invalidate, openForm, openDrawer, askConfirm, toast } = useApp();
  const navigate = useNavigate();
  const [bug, setBug] = useState<BugDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    try {
      const data = await api.bugs.get(id);
      setBug(data);
      setError(null);
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setLoading(false);
    }
  }, [id]);

  useEffect(() => {
    void load();
  }, [load, version]);

  if (loading && !bug) {
    return (
      <DrawerShell onClose={onClose}>
        <div className="drawer-head">
          <span className="skeleton skeleton-line" style={{ width: 120 }} />
          <button type="button" className="icon-btn sm" onClick={onClose}><X size={17} /></button>
        </div>
        <div className="drawer-body">
          <div className="skeleton" style={{ height: 26, width: "72%", marginBottom: 14 }} />
          <div className="skeleton" style={{ height: 110, borderRadius: 10 }} />
        </div>
      </DrawerShell>
    );
  }
  if (error || !bug) {
    return (
      <DrawerShell onClose={onClose}>
        <div className="drawer-head">
          <span className="code">BUG</span>
          <button type="button" className="icon-btn sm" onClick={onClose}><X size={17} /></button>
        </div>
        <div className="drawer-body">
          <ErrorBlock message={error ?? "BUG 不存在"} onRetry={() => void load()} />
        </div>
      </DrawerShell>
    );
  }

  const changeStatus = async (status: string, msg: string) => {
    if (busy) return;
    setBusy(true);
    try {
      const updated = await api.bugs.update(bug.id, { status });
      setBug(updated);
      toast(msg);
      invalidate();
    } catch (err) {
      toast(errorMessage(err), "error");
    } finally {
      setBusy(false);
    }
  };

  const remove = () => {
    askConfirm({
      title: `删除 BUG-${bug.id}？`,
      description: "删除后 BUG 的评论与动态会一并移除，且无法恢复。",
      confirmText: "删除 BUG",
      danger: true,
      onConfirm: async () => {
        await api.bugs.remove(bug.id);
        toast("BUG 已删除");
        onClose();
        invalidate();
      },
    });
  };

  const steps = (bug.steps || "").split(/\r?\n/).filter((l) => l.trim());

  return (
    <DrawerShell onClose={onClose}>
      <DrawerHeader code={`BUG-${bug.id}`} project={bug.project} onClose={onClose} icon={<BugIcon size={13} />} />
      <div className="drawer-body">
        <div className="drawer-title-row">
          <h2 className="drawer-title">{bug.title}</h2>
          <div className="drawer-title-actions">
            <button type="button" className="icon-btn sm bordered" title="编辑 BUG" onClick={() => openForm("bug", { mode: "edit", id: bug.id })}>
              <Pencil size={14} />
            </button>
            <button type="button" className="icon-btn sm" title="删除 BUG" onClick={remove}>
              <Trash2 size={14} />
            </button>
          </div>
        </div>
        <div className="drawer-meta-row">
          <StatusPill group="bug_severity" value={bug.severity} />
          <StatusPill group="bug_status" value={bug.status} />
          <PriorityLabel priority={bug.priority} />
        </div>

        <div className="quick-actions">
          {bug.status === "open" && (
            <Button variant="secondary" size="small" disabled={busy} onClick={() => void changeStatus("confirmed", "BUG 已确认")}>
              确认 BUG
            </Button>
          )}
          {(bug.status === "open" || bug.status === "confirmed") && (
            <Button variant="primary" size="small" iconLeft={<CheckCircle2 size={14} />} disabled={busy} onClick={() => void changeStatus("resolved", "BUG 已标记为解决")}>
              标记已解决
            </Button>
          )}
          {bug.status === "resolved" && (
            <>
              <Button variant="primary" size="small" iconLeft={<CheckCircle2 size={14} />} disabled={busy} onClick={() => void changeStatus("closed", "BUG 已关闭")}>
                关闭 BUG
              </Button>
              <Button variant="secondary" size="small" disabled={busy} onClick={() => void changeStatus("open", "BUG 已重新激活")}>
                重新激活
              </Button>
            </>
          )}
          {bug.status === "closed" && (
            <Button variant="secondary" size="small" disabled={busy} onClick={() => void changeStatus("open", "BUG 已重新激活")}>
              重新激活
            </Button>
          )}
        </div>

        <div className="drawer-section">
          <div className="prop-grid">
            <div className="prop-item">
              <span className="prop-label">所属项目</span>
              <span className="prop-value">
                <button type="button" className="text-link" style={{ color: "var(--ink)", fontWeight: 550 }} onClick={() => { onClose(); navigate(`/projects/${bug.project_id}`); }}>
                  <ProjectTag project={bug.project} showName />
                </button>
              </span>
            </div>
            <div className="prop-item">
              <span className="prop-label">关联需求</span>
              <span className="prop-value">
                {bug.requirement ? (
                  <button type="button" className="text-link accent" style={{ fontWeight: 560 }} onClick={() => openDrawer("requirement", bug.requirement_id!)}>
                    <BookOpen size={12} /> REQ-{bug.requirement.id} {stripMarkdown(bug.requirement.title, 16)}
                  </button>
                ) : (
                  <span className="muted">未关联</span>
                )}
              </span>
            </div>
            <div className="prop-item">
              <span className="prop-label">负责人</span>
              <span className="prop-value">
                {bug.assignee ? (
                  <>
                    <Avatar user={bug.assignee} size="xs" /> {bug.assignee.name}
                  </>
                ) : (
                  <span className="muted">未分配</span>
                )}
              </span>
            </div>
            <div className="prop-item">
              <span className="prop-label">提交人</span>
              <span className="prop-value">
                {bug.reporter ? (
                  <>
                    <Avatar user={bug.reporter} size="xs" /> {bug.reporter.name}
                  </>
                ) : (
                  "—"
                )}
              </span>
            </div>
            <div className="prop-item">
              <span className="prop-label">环境 / 版本</span>
              <span className="prop-value" style={{ fontWeight: 500 }}>
                {bug.environment || <span className="muted">未填写</span>}
              </span>
            </div>
            <div className="prop-item">
              <span className="prop-label">提交时间</span>
              <span className="prop-value">
                {fmtDateTime(bug.created_at)} <span className="muted">· {timeAgo(bug.created_at)}</span>
              </span>
            </div>
            {bug.resolved_at && (
              <div className="prop-item">
                <span className="prop-label">解决时间</span>
                <span className="prop-value">{fmtDateTime(bug.resolved_at)}</span>
              </div>
            )}
          </div>
        </div>

        <div className="drawer-section">
          <div className="drawer-section-head">
            <div className="drawer-section-title">
              <FileText /> 现象描述
            </div>
          </div>
          {bug.description ? <Markdown text={bug.description} /> : <div className="drawer-empty-inline">还没有补充现象描述。</div>}
        </div>

        <div className="drawer-section">
          <div className="drawer-section-head">
            <div className="drawer-section-title">
              <ListChecks /> 复现步骤
            </div>
          </div>
          {steps.length > 0 ? (
            <div className="repro-box">
              {steps.map((line, i) => (
                <div key={i} className="repro-step">
                  <span className="repro-num num">{i + 1}</span>
                  <span>{line.replace(/^\s*\d+[.、)]\s*/, "")}</span>
                </div>
              ))}
            </div>
          ) : (
            <div className="drawer-empty-inline">未填写复现步骤。补充后可显著降低定位成本。</div>
          )}
        </div>

        {bug.resolution && (
          <div className="drawer-section">
            <div className="drawer-section-head">
              <div className="drawer-section-title">
                <CheckCircle2 /> 解决方案
              </div>
            </div>
            <div className="completion-box">
              <Markdown text={bug.resolution} />
            </div>
          </div>
        )}

        <AttachmentsPanel entityType="bug" entityId={bug.id} />

        <CommentSection entityType="bug" entityId={bug.id} comments={bug.comments} onPosted={load} />
      </div>
    </DrawerShell>
  );
}
