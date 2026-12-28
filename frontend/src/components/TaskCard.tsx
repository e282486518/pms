import type { DragEvent } from "react";
import { ArrowUpRight, CheckCircle2, Clock3 } from "lucide-react";
import { dueInfo, fmtDate, priorityColor, timeAgo } from "../lib/format";
import type { Task } from "../lib/types";
import { Avatar, PriorityLabel } from "./ui";

export function TaskCard({
  task,
  draggable,
  dragging,
  onDragStart,
  onDragEnd,
  onClick,
}: {
  task: Task;
  draggable?: boolean;
  dragging?: boolean;
  onDragStart?: (e: DragEvent<HTMLDivElement>) => void;
  onDragEnd?: () => void;
  onClick: () => void;
}) {
  const due = dueInfo(task.due_date);
  const done = task.status === "done" || task.status === "cancelled";
  const dueClass = done || !task.due_date ? "" : due.tone === "overdue" ? "overdue" : due.tone === "today" ? "today" : due.tone === "soon" ? "soon" : "";
  return (
    <div
      className={`task-card ${dragging ? "dragging" : ""} ${task.status === "done" ? "is-done" : ""}`}
      style={{ ["--pri-color" as string]: priorityColor(task.priority) }}
      draggable={draggable}
      onDragStart={onDragStart}
      onDragEnd={onDragEnd}
      onClick={onClick}
      role="button"
      tabIndex={0}
      onKeyDown={(e) => {
        if (e.key === "Enter") onClick();
      }}
    >
      <div className="task-card-top">
        <span className="task-card-project">
          <span className="project-dot" style={{ background: task.project?.color ?? "#ccc" }} />
          {task.project?.key ?? "—"} · {task.project?.name ?? ""}
        </span>
        <span className={`task-card-due ${dueClass}`}>
          {task.due_date ? (done ? fmtDate(task.due_date) : due.tone === "normal" ? fmtDate(task.due_date) : due.text) : "未设截止"}
        </span>
      </div>
      <div className="task-card-title">{task.title}</div>
      <div className="task-card-foot">
        <div className="task-card-meta">
          {task.requirement ? (
            <span className="task-card-req" title={`关联需求：${task.requirement.title}`}>
              <ArrowUpRight size={11} /> REQ-{task.requirement.id}
            </span>
          ) : task.status === "done" && task.completed_at ? (
            <span className="task-card-done-mark">
              <CheckCircle2 size={12} /> {timeAgo(task.completed_at)}
            </span>
          ) : (
            <PriorityLabel priority={task.priority} />
          )}
          {task.estimate_hours > 0 && (
            <span className="task-card-req">
              <Clock3 size={11} /> {task.estimate_hours}h
            </span>
          )}
        </div>
        <Avatar user={task.assignee} size="xs" />
      </div>
    </div>
  );
}
