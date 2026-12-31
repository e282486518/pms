export type EntityType = "project" | "requirement" | "task" | "bug";
export type Priority = "urgent" | "high" | "medium" | "low";
export type TaskStatus = "todo" | "doing" | "done" | "cancelled";
export type RequirementStatus = "draft" | "clarifying" | "confirmed" | "in_progress" | "done" | "closed";
export type BugStatus = "open" | "confirmed" | "resolved" | "closed";
export type BugSeverity = "blocker" | "critical" | "major" | "minor";
export type ProjectStatus = "planning" | "active" | "paused" | "done";

export interface User {
  id: number;
  name: string;
  phone: string | null;
  role: string;
  color: string;
  is_ai: boolean;
  is_admin: boolean;
  created_at?: string | null;
}

export interface ProjectBrief {
  id: number;
  name: string;
  key: string;
  color: string;
}

export interface ProjectStats {
  requirements_total: number;
  requirements_open: number;
  requirements_done: number;
  tasks_total: number;
  tasks_todo: number;
  tasks_doing: number;
  tasks_done: number;
  bugs_total: number;
  bugs_open: number;
  progress: number;
  done_hours: number;
  estimate_hours: number;
  task_status_counts: Record<string, number>;
  requirement_status_counts: Record<string, number>;
}

export interface Project {
  id: number;
  name: string;
  key: string;
  description: string;
  color: string;
  status: ProjectStatus;
  owner: User | null;
  start_date: string | null;
  due_date: string | null;
  created_at: string;
  updated_at: string;
  stats: ProjectStats;
}

export interface EntityRef {
  id: number;
  title: string;
}

/** 轻量项目选项（/api/projects/options），用于下拉筛选与表单选择 */
export interface ProjectOption {
  id: number;
  name: string;
  key: string;
  color: string;
  status: ProjectStatus;
}

export interface Task {
  id: number;
  title: string;
  project_id: number;
  requirement_id: number | null;
  description: string;
  acceptance_criteria: string;
  status: TaskStatus;
  priority: Priority;
  assignee: User | null;
  creator: User | null;
  project: ProjectBrief | null;
  requirement: EntityRef | null;
  estimate_hours: number;
  consumed_hours: number;
  start_date: string | null;
  due_date: string | null;
  tags: string[];
  completion_note: string;
  created_at: string;
  updated_at: string;
  completed_at: string | null;
}

export interface Comment {
  id: number;
  entity_type: EntityType;
  entity_id: number;
  content: string;
  user: User | null;
  created_at: string;
}

export interface Attachment {
  id: number;
  entity_type: EntityType;
  entity_id: number;
  name: string;
  url: string;
  size: number;
  content_type: string;
  uploader: User | null;
  created_at: string;
}

export interface AttachmentList extends ListResponse<Attachment> {
  items: Attachment[];
}

export interface AppNotification {
  id: number;
  type: "mention" | "comment" | string;
  title: string;
  content: string;
  link: string;
  entity_type: EntityType | "";
  entity_id: number;
  is_read: boolean;
  actor: User | null;
  created_at: string;
}

export interface NotificationListResponse {
  items: AppNotification[];
  total: number;
  unread: number;
}

export interface TaskDetail extends Task {
  comments: Comment[];
}

export interface TaskCard {
  id: number;
  project_id: number;
  requirement_id: number | null;
  title: string;
  status: TaskStatus;
  priority: Priority;
  assignee: User | null;
  due_date: string | null;
  estimate_hours: number;
  consumed_hours: number;
  tags: string[];
  updated_at: string;
}

export interface Requirement {
  id: number;
  title: string;
  project_id: number;
  description: string;
  acceptance_criteria: string;
  status: RequirementStatus;
  priority: Priority;
  category: "feature" | "improvement" | "research" | "other";
  source: string;
  project: ProjectBrief | null;
  assignee: User | null;
  creator: User | null;
  task_total: number;
  task_done: number;
  created_at: string;
  updated_at: string;
}

export interface RequirementDetail extends Requirement {
  tasks: TaskCard[];
  comments: Comment[];
}

export interface Bug {
  id: number;
  title: string;
  project_id: number;
  requirement_id: number | null;
  task_id: number | null;
  description: string;
  steps: string;
  environment: string;
  severity: BugSeverity;
  priority: Priority;
  status: BugStatus;
  reporter: User | null;
  assignee: User | null;
  project: ProjectBrief | null;
  requirement: EntityRef | null;
  resolution: string;
  created_at: string;
  updated_at: string;
  resolved_at: string | null;
}

export interface BugDetail extends Bug {
  comments: Comment[];
}

export interface BugStats {
  total: number;
  open: number;
  critical: number;
  resolved: number;
  closed: number;
}

export interface BugList extends ListResponse<Bug> {
  stats: BugStats;
}

export interface Activity {
  id: number;
  entity_type: EntityType;
  entity_id: number;
  project_id: number | null;
  actor: User | null;
  action: string;
  detail: string;
  created_at: string;
}

export interface Briefing {
  title: string;
  points: string[];
  suggestion: string;
  prompts: string[];
}

export interface MyTasks {
  todo: Task[];
  doing: Task[];
  done: Task[];
  counts: { todo: number; doing: number; done: number };
}

export interface DashboardData {
  user: User;
  date: string;
  stats: {
    my_todo: number;
    my_doing: number;
    my_done_week: number;
    due_today: number;
    overdue: number;
    open_bugs: number;
    my_requirements: number;
    active_projects: number;
  };
  tasks: MyTasks;
  bugs: Bug[];
  activities: Activity[];
  projects: Project[];
  briefing: Briefing;
}

export interface SearchItem {
  type: EntityType;
  id: number;
  title: string;
  subtitle: string;
  status: string;
  url: string;
}

export interface Meta {
  app_name: string;
  current_user: User;
  users: User[];
  labels: Record<string, Record<string, string>>;
  entity_labels: Record<string, string>;
  enums: Record<string, string[]>;
  colors: string[];
  audit_categories?: Record<string, string>;
}

export interface AIStatus {
  mode: "llm" | "local";
  model: string;
  provider: string;
  label: string;
}

export type ReasoningEffort = "" | "none" | "low" | "medium" | "high" | "max";

export interface AISettings {
  base_url: string;
  model: string;
  reasoning_effort: ReasoningEffort;
  api_key_masked: string;
  has_api_key: boolean;
  key_source: "settings" | "env" | "none";
  mode: "llm" | "local";
  provider_label: string;
}

export interface AISession {
  id: number;
  title: string;
  created_at: string;
  updated_at: string;
  message_count: number;
}

export interface ToolTrace {
  id: string;
  name: string;
  label: string;
  arguments?: Record<string, unknown>;
  status: "running" | "success" | "error" | "pending" | "cancelled";
  summary: string;
  link?: string | null;
  approval_id?: string;
}

export interface AIMessage {
  id: number;
  session_id: number;
  role: "user" | "assistant";
  content: string;
  reasoning_content?: string;
  tool_trace: ToolTrace[];
  status?: "completed" | "cancelled" | "error" | string;
  created_at: string;
}

export interface AISessionDetail extends AISession {
  messages: AIMessage[];
}

export interface APIToken {
  id: number;
  name: string;
  prefix: string;
  created_at: string;
  last_used_at: string | null;
  revoked: boolean;
}

export interface APITokenCreated extends APIToken {
  token: string;
}

export interface ListResponse<T> {
  items: T[];
  total: number;
}

export interface ImageUploadResult {
  url: string;
  key: string;
  name: string;
  size: number;
}

export interface AuditLog {
  id: number;
  created_at: string;
  user_id: number | null;
  user_name: string;
  category: string;
  action: string;
  detail: string;
  entity_type: string;
  entity_id: number;
  method: string;
  path: string;
  status_code: number;
  ip: string;
  request_id: string;
}

export interface AuditLogQuery {
  q?: string;
  category?: string;
  user_id?: number;
  limit?: number;
  offset?: number;
}
