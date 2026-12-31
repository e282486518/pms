import { useCallback, useEffect, useMemo, useState, type FormEvent } from "react";
import { AlertCircle, Check, Info, Sparkles } from "lucide-react";
import { Button } from "@openuidev/react-ui/Button";
import { Input } from "@openuidev/react-ui/Input";
import { TextArea } from "@openuidev/react-ui/TextArea";
import { api, type BugInput, type ProjectInput, type RequirementInput, type TaskInput } from "../lib/api";
import { errorMessage, useApp, type FormState } from "../lib/store";
import { labelOf } from "../lib/format";
import type { ProjectOption, Requirement } from "../lib/types";
import { Field, Modal, SelectField, Spinner, type SelectOption } from "./ui";
import { MarkdownImageButton } from "./MarkdownImageButton";

const NONE = "__none__";

export function EntityFormModal() {
  const { form, closeForm } = useApp();
  if (!form) return null;
  return <EntityFormInner key={`${form.type}-${form.mode}-${form.id ?? "new"}`} form={form} onClose={closeForm} />;
}

function EntityFormInner({ form, onClose }: { form: FormState; onClose: () => void }) {
  const { meta, toast, invalidate, openDrawer } = useApp();
  const { type, mode, id, defaults } = form;
  const isEdit = mode === "edit" && !!id;

  const [projects, setProjects] = useState<ProjectOption[]>([]);
  const [reqs, setReqs] = useState<Requirement[]>([]);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  // 公共字段状态
  const [title, setTitle] = useState("");
  const [projectId, setProjectId] = useState("");
  const [description, setDescription] = useState("");
  const [status, setStatus] = useState("");
  const [priority, setPriority] = useState("medium");
  const [assigneeId, setAssigneeId] = useState(NONE);

  // 项目
  const [projectKey, setProjectKey] = useState("");
  const [projectColor, setProjectColor] = useState(meta?.colors?.[0] ?? "#1F5D4C");
  const [startDate, setStartDate] = useState("");
  const [dueDate, setDueDate] = useState("");

  // 需求 / 任务
  const [requirementId, setRequirementId] = useState(NONE);
  const [acceptance, setAcceptance] = useState("");
  const [category, setCategory] = useState("feature");
  const [source, setSource] = useState("");
  const [estimate, setEstimate] = useState("");
  const [consumed, setConsumed] = useState("");
  const [tags, setTags] = useState("");
  const [completionNote, setCompletionNote] = useState("");

  // BUG
  const [severity, setSeverity] = useState("major");
  const [steps, setSteps] = useState("");
  const [environment, setEnvironment] = useState("");
  const [resolution, setResolution] = useState("");

  const users = meta?.users ?? [];
  const currentUser = meta?.current_user;

  useEffect(() => {
    let cancelled = false;
    (async () => {
      setLoading(true);
      setError(null);
      setLoadError(null);
      try {
        const projectList = (await api.projects.options()).items;
        if (cancelled) return;
        setProjects(projectList);

        const preferredProject =
          type === "project"
            ? null
            : (defaults?.project_id as number | undefined) ?? projectList.find((p) => p.status === "active")?.id ?? projectList[0]?.id;

        // 初始值
        if (type === "project") {
          setStatus("planning");
          setProjectColor(meta?.colors?.[projectList.length % (meta?.colors?.length ?? 1)] ?? "#1F5D4C");
          setAssigneeId(String(currentUser?.id ?? NONE));
        } else if (type === "requirement") {
          setStatus((defaults?.status as string) ?? "confirmed");
          setProjectId(String(preferredProject ?? ""));
          setAssigneeId(String((defaults?.assignee_id as number | undefined) ?? currentUser?.id ?? NONE));
        } else if (type === "task") {
          setStatus((defaults?.status as string) ?? "todo");
          setProjectId(String(preferredProject ?? ""));
          setAssigneeId(String((defaults?.assignee_id as number | undefined) ?? currentUser?.id ?? NONE));
          setRequirementId(String((defaults?.requirement_id as number | undefined) ?? NONE));
        } else if (type === "bug") {
          setStatus((defaults?.status as string) ?? "open");
          setProjectId(String(preferredProject ?? ""));
          setAssigneeId(String(currentUser?.id ?? NONE));
        }

        if (isEdit && id) {
          if (type === "project") {
            const p = await api.projects.get(id);
            if (cancelled) return;
            setTitle(p.name);
            setProjectKey(p.key);
            setDescription(p.description);
            setProjectColor(p.color);
            setStatus(p.status);
            setAssigneeId(String(p.owner?.id ?? NONE));
            setStartDate(p.start_date ?? "");
            setDueDate(p.due_date ?? "");
          } else if (type === "requirement") {
            const r = await api.requirements.get(id);
            if (cancelled) return;
            setTitle(r.title);
            setProjectId(String(r.project_id));
            setDescription(r.description);
            setAcceptance(r.acceptance_criteria);
            setStatus(r.status);
            setPriority(r.priority);
            setCategory(r.category);
            setSource(r.source);
            setAssigneeId(String(r.assignee?.id ?? NONE));
          } else if (type === "task") {
            const t = await api.tasks.get(id);
            if (cancelled) return;
            setTitle(t.title);
            setProjectId(String(t.project_id));
            setRequirementId(String(t.requirement_id ?? NONE));
            setDescription(t.description);
            setAcceptance(t.acceptance_criteria);
            setStatus(t.status);
            setPriority(t.priority);
            setAssigneeId(String(t.assignee?.id ?? NONE));
            setEstimate(t.estimate_hours ? String(t.estimate_hours) : "");
            setConsumed(t.consumed_hours ? String(t.consumed_hours) : "");
            setDueDate(t.due_date ?? "");
            setStartDate(t.start_date ?? "");
            setTags((t.tags || []).join(", "));
            setCompletionNote(t.completion_note);
          } else if (type === "bug") {
            const b = await api.bugs.get(id);
            if (cancelled) return;
            setTitle(b.title);
            setProjectId(String(b.project_id));
            setRequirementId(String(b.requirement_id ?? NONE));
            setDescription(b.description);
            setSteps(b.steps);
            setEnvironment(b.environment);
            setSeverity(b.severity);
            setPriority(b.priority);
            setStatus(b.status);
            setAssigneeId(String(b.assignee?.id ?? NONE));
            setResolution(b.resolution);
          }
        }
      } catch (err) {
        if (!cancelled) setLoadError(errorMessage(err));
      } finally {
        if (!cancelled) setLoading(false);
      }
    })();
    return () => {
      cancelled = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // 读取所选项目下的需求（用于任务 / BUG 关联）
  const needReqs = type === "task" || type === "bug";
  useEffect(() => {
    if (!needReqs || !projectId) {
      setReqs([]);
      return;
    }
    let cancelled = false;
    api.requirements
      .list({ project_id: projectId })
      .then((res) => {
        if (cancelled) return;
        setReqs(res.items);
        setRequirementId((prev) => {
          if (prev === NONE) return prev;
          return res.items.some((r) => String(r.id) === prev) ? prev : NONE;
        });
      })
      .catch(() => {
        if (!cancelled) setReqs([]);
      });
    return () => {
      cancelled = true;
    };
  }, [needReqs, projectId]);

  const projectOptions: SelectOption[] = useMemo(() => projects.map((p) => ({ value: String(p.id), label: `${p.name}（${p.key}）` })), [projects]);
  const reqOptions: SelectOption[] = useMemo(
    () => [{ value: NONE, label: "不关联需求" }, ...reqs.map((r) => ({ value: String(r.id), label: `REQ-${r.id} ${r.title}` }))],
    [reqs],
  );
  const userOptions: SelectOption[] = useMemo(
    () => [{ value: NONE, label: "未分配" }, ...users.map((u) => ({ value: String(u.id), label: u.name + (u.is_ai ? "（AI 执行）" : "") }))],
    [users],
  );
  const enumOptions = useCallback(
    (group: string, enumKey: string): SelectOption[] => (meta?.enums?.[enumKey] ?? []).map((v) => ({ value: v, label: labelOf(meta, group, v) })),
    [meta],
  );

  const heading = useMemo(() => {
    const noun = { project: "项目", requirement: "需求", task: "任务", bug: "BUG" }[type];
    const title = type === "bug" ? (isEdit ? "编辑 BUG" : "提交 BUG") : `${isEdit ? "编辑" : "新建"}${noun}`;
    return { title, noun };
  }, [type, isEdit]);

  const submit = async () => {
    setError(null);
    const cleanTitle = title.trim();
    if (!cleanTitle) {
      setError(type === "project" ? "请填写项目名称" : "请填写标题");
      return;
    }
    if (type !== "project" && !projectId) {
      setError("请选择所属项目");
      return;
    }
    setSaving(true);
    try {
      let createdId: number | undefined;
      let createdType: "project" | "requirement" | "task" | "bug" = type;
      if (type === "project") {
        const payload: ProjectInput = {
          name: cleanTitle,
          key: projectKey.trim() ? projectKey.trim().toUpperCase() : null,
          description: description.trim(),
          color: projectColor,
          status: status || "planning",
          owner_id: assigneeId === NONE ? null : Number(assigneeId),
          start_date: startDate || null,
          due_date: dueDate || null,
        };
        const saved = isEdit && id ? await api.projects.update(id, payload) : await api.projects.create(payload);
        createdId = saved.id;
        toast(isEdit ? "项目已更新" : "项目已创建");
      } else if (type === "requirement") {
        const payload: RequirementInput = {
          title: cleanTitle,
          project_id: Number(projectId),
          description: description.trim(),
          acceptance_criteria: acceptance.trim(),
          priority,
          category,
          status: status || "confirmed",
          source: source.trim(),
          assignee_id: assigneeId === NONE ? null : Number(assigneeId),
        };
        const saved = isEdit && id ? await api.requirements.update(id, payload) : await api.requirements.create(payload);
        createdId = saved.id;
        toast(isEdit ? "需求已更新" : "需求已创建");
      } else if (type === "task") {
        const payload: TaskInput = {
          title: cleanTitle,
          project_id: Number(projectId),
          requirement_id: requirementId === NONE ? null : Number(requirementId),
          description: description.trim(),
          acceptance_criteria: acceptance.trim(),
          priority,
          status: status || "todo",
          assignee_id: assigneeId === NONE ? null : Number(assigneeId),
          estimate_hours: estimate.trim() === "" ? 0 : Number(estimate),
          consumed_hours: consumed.trim() === "" ? 0 : Number(consumed),
          start_date: startDate || null,
          due_date: dueDate || null,
          tags: tags.split(/[,，、\s]+/).map((t) => t.trim()).filter(Boolean),
          completion_note: completionNote.trim(),
        };
        if (Number.isNaN(payload.estimate_hours) || (payload.estimate_hours ?? 0) < 0) throw new Error("预估工时需为不小于 0 的数字");
        if (Number.isNaN(payload.consumed_hours) || (payload.consumed_hours ?? 0) < 0) throw new Error("已耗工时需为不小于 0 的数字");
        const saved = isEdit && id ? await api.tasks.update(id, payload) : await api.tasks.create(payload);
        createdId = saved.id;
        toast(isEdit ? "任务已更新" : "任务已创建");
      } else if (type === "bug") {
        const payload: BugInput = {
          title: cleanTitle,
          project_id: Number(projectId),
          requirement_id: requirementId === NONE ? null : Number(requirementId),
          description: description.trim(),
          steps: steps.trim(),
          environment: environment.trim(),
          severity,
          priority,
          status: status || "open",
          assignee_id: assigneeId === NONE ? null : Number(assigneeId),
          resolution: resolution.trim(),
        };
        const saved = isEdit && id ? await api.bugs.update(id, payload) : await api.bugs.create(payload);
        createdId = saved.id;
        toast(isEdit ? "BUG 已更新" : "BUG 已提交");
      }
      invalidate();
      onClose();
      if (!isEdit && createdId && createdType !== "project") openDrawer(createdType, createdId);
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setSaving(false);
    }
  };

  const onSubmit = (e: FormEvent) => {
    e.preventDefault();
    if (!saving) void submit();
  };

  return (
    <Modal
      title={heading.title}
      subtitle={isEdit ? "修改后会立即同步到看板、列表与 AI 工具" : "字段保持精简；AI 相关字段会帮助后续自动执行"}
      onClose={() => {
        if (!saving) onClose();
      }}
      size={type === "project" || type === "task" ? "md" : "md"}
      footer={
        <>
          <Button variant="secondary" size="small" onClick={onClose} disabled={saving}>
            取消
          </Button>
          <Button variant="primary" size="small" type="submit" form="entity-form" disabled={saving || loading}>
            {saving ? (
              <>
                <Spinner size={12} /> 保存中…
              </>
            ) : isEdit ? (
              "保存修改"
            ) : type === "bug" ? (
              "提交 BUG"
            ) : (
              `创建${heading.noun}`
            )}
          </Button>
        </>
      }
    >
      {loading ? (
        <div className="page-loading" style={{ padding: "12px 0 8px" }}>
          <div className="skeleton skeleton-line" style={{ width: "40%" }} />
          <div className="skeleton" style={{ height: 34 }} />
          <div className="skeleton skeleton-line" style={{ width: "30%", marginTop: 8 }} />
          <div className="skeleton" style={{ height: 78 }} />
        </div>
      ) : loadError ? (
        <div className="page-error">
          <AlertCircle size={16} />
          <span>{loadError}</span>
        </div>
      ) : (
        <form id="entity-form" onSubmit={onSubmit} autoComplete="off">
          {loadError == null && null}

          {/* ------------------------------ 项目 ------------------------------ */}
          {type === "project" && (
            <div className="form-grid">
              <Field label="项目名称" required className="span-2">
                <Input value={title} onChange={(e) => setTitle(e.target.value)} placeholder="例如：团队知识库" maxLength={120} autoFocus />
              </Field>
              <Field label="项目标识" hint="2-8 位大写字母或数字，用于卡片与编号展示；留空自动生成">
                <Input
                  value={projectKey}
                  onChange={(e) => setProjectKey(e.target.value.toUpperCase().replace(/[^A-Z0-9]/g, ""))}
                  placeholder="如 QZ、PORTAL"
                  maxLength={8}
                />
              </Field>
              <Field label="状态">
                <SelectField value={status} onChange={setStatus} options={enumOptions("project_status", "project_status")} />
              </Field>
              <Field label="负责人">
                <SelectField value={assigneeId} onChange={setAssigneeId} options={userOptions} />
              </Field>
              <Field label="主题色">
                <div style={{ display: "flex", alignItems: "center", gap: 7, height: 34 }}>
                  {(meta?.colors ?? ["#1F5D4C", "#B7622F", "#3E5C8A", "#7A5A8F", "#9A7B2F"]).map((c) => (
                    <button
                      key={c}
                      type="button"
                      aria-label={`选择颜色 ${c}`}
                      onClick={() => setProjectColor(c)}
                      style={{
                        width: 21,
                        height: 21,
                        borderRadius: 6,
                        background: c,
                        border: projectColor === c ? "2px solid #fff" : "2px solid transparent",
                        boxShadow: projectColor === c ? `0 0 0 1.5px ${c}` : "inset 0 0 0 1px rgba(0,0,0,.08)",
                        display: "grid",
                        placeItems: "center",
                        color: "#fff",
                      }}
                    >
                      {projectColor === c && <Check size={12} strokeWidth={3} />}
                    </button>
                  ))}
                </div>
              </Field>
              <Field label="开始日期">
                <input type="date" className="native-date" value={startDate} onChange={(e) => setStartDate(e.target.value)} />
              </Field>
              <Field label="截止日期">
                <input type="date" className="native-date" value={dueDate} onChange={(e) => setDueDate(e.target.value)} />
              </Field>
              <Field label="项目简介" className="span-2" hint="支持 Markdown，可上传图片并插入到内容中（图片链接以完整地址保存）">
                <div className="md-field">
                  <TextArea value={description} onChange={(e) => setDescription(e.target.value)} rows={4} placeholder="这个项目要解决什么问题、交付什么结果？" />
                  <MarkdownImageButton value={description} onChange={setDescription} />
                </div>
              </Field>
            </div>
          )}

          {/* ------------------------------ 需求 ------------------------------ */}
          {type === "requirement" && (
            <div className="form-grid">
              <Field label="需求标题" required className="span-2">
                <Input value={title} onChange={(e) => setTitle(e.target.value)} placeholder="一句话说明要做什么，例如：支持按标签筛选任务" maxLength={200} autoFocus />
              </Field>
              <Field label="所属项目" required>
                <SelectField value={projectId} onChange={setProjectId} options={projectOptions} placeholder="选择项目" />
              </Field>
              <Field label="负责人">
                <SelectField value={assigneeId} onChange={setAssigneeId} options={userOptions} />
              </Field>
              <Field label="状态">
                <SelectField value={status} onChange={setStatus} options={enumOptions("requirement_status", "requirement_status")} />
              </Field>
              <Field label="优先级">
                <SelectField value={priority} onChange={setPriority} options={enumOptions("priority", "priority")} />
              </Field>
              <Field label="类型">
                <SelectField value={category} onChange={setCategory} options={enumOptions("requirement_category", "requirement_category")} />
              </Field>
              <Field label="来源" hint="如 用户访谈 / 内部规划 / 客户反馈">
                <Input value={source} onChange={(e) => setSource(e.target.value)} placeholder="内部规划" maxLength={80} />
              </Field>
              <Field label="需求描述" className="span-2" hint="支持 Markdown，可上传图片并插入到内容中；也可以把模糊想法交给 AI 助手，通过对话完成澄清">
                <div className="md-field">
                  <TextArea value={description} onChange={(e) => setDescription(e.target.value)} rows={5} placeholder="背景与问题、目标、用户场景、范围边界…" />
                  <MarkdownImageButton value={description} onChange={setDescription} />
                </div>
              </Field>
              <Field label="验收标准" className="span-2" hint="每行一条可验证的标准；AI 澄清与任务拆解都会参考这里">
                <TextArea value={acceptance} onChange={(e) => setAcceptance(e.target.value)} rows={4} placeholder={"每行一条，例如：\n核心流程可端到端完成\n关键操作不超过 3 步"} />
              </Field>
            </div>
          )}

          {/* ------------------------------ 任务 ------------------------------ */}
          {type === "task" && (
            <div className="form-grid">
              <Field label="任务标题" required className="span-2">
                <Input value={title} onChange={(e) => setTitle(e.target.value)} placeholder="以动词开头，例如：补充 Agent API 调用示例" maxLength={200} autoFocus />
              </Field>
              <Field label="所属项目" required>
                <SelectField value={projectId} onChange={setProjectId} options={projectOptions} placeholder="选择项目" />
              </Field>
              <Field label="关联需求" hint={reqs.length === 0 && projectId ? "该项目下还没有需求" : undefined}>
                <SelectField value={requirementId} onChange={setRequirementId} options={reqOptions} />
              </Field>
              <Field label="状态">
                <SelectField value={status} onChange={setStatus} options={enumOptions("task_status", "task_status")} />
              </Field>
              <Field label="优先级">
                <SelectField value={priority} onChange={setPriority} options={enumOptions("priority", "priority")} />
              </Field>
              <Field label="负责人">
                <SelectField value={assigneeId} onChange={setAssigneeId} options={userOptions} />
              </Field>
              <Field label="截止日期">
                <input type="date" className="native-date" value={dueDate} onChange={(e) => setDueDate(e.target.value)} />
              </Field>
              <Field label="预估工时（小时）">
                <Input type="number" min={0} step={0.5} value={estimate} onChange={(e) => setEstimate(e.target.value)} placeholder="如 2" />
              </Field>
              <Field label="已耗工时（小时）">
                <Input type="number" min={0} step={0.5} value={consumed} onChange={(e) => setConsumed(e.target.value)} placeholder="如 1.5" />
              </Field>
              <Field label="标签" className="span-2" hint="用逗号分隔，如：前端, 体验">
                <Input value={tags} onChange={(e) => setTags(e.target.value)} placeholder="前端, 体验" />
              </Field>
              <Field label="任务描述" className="span-2" hint="支持 Markdown，可上传图片并插入到内容中">
                <div className="md-field">
                  <TextArea value={description} onChange={(e) => setDescription(e.target.value)} rows={4} placeholder="具体要做什么、涉及哪些模块、有哪些注意事项？" />
                  <MarkdownImageButton value={description} onChange={setDescription} />
                </div>
              </Field>
              <Field label="完成标准" className="span-2">
                <div style={{ display: "flex", flexDirection: "column", gap: 6 }}>
                  <TextArea value={acceptance} onChange={(e) => setAcceptance(e.target.value)} rows={3} placeholder={"每行一条，例如：\n给出可复制的调用示例\n说明令牌在请求头中的位置"} />
                  <div className="form-note">
                    <Info size={13} />
                    <span>指派给「AI 助手」后，它会在自动执行时依据任务描述与完成标准产出结果，并写入完成说明。</span>
                  </div>
                </div>
              </Field>
              {(status === "done" || completionNote) && (
                <Field label="完成说明" className="span-2" hint="完成时做了什么、产出是什么、如何验证">
                  <TextArea value={completionNote} onChange={(e) => setCompletionNote(e.target.value)} rows={4} placeholder="记录产出与验证方式，便于回顾与追溯" />
                </Field>
              )}
            </div>
          )}

          {/* ------------------------------ BUG ------------------------------ */}
          {type === "bug" && (
            <div className="form-grid">
              <Field label="BUG 标题" required className="span-2">
                <Input value={title} onChange={(e) => setTitle(e.target.value)} placeholder="现象 + 位置，例如：任务看板拖拽后列计数未刷新" maxLength={200} autoFocus />
              </Field>
              <Field label="所属项目" required>
                <SelectField value={projectId} onChange={setProjectId} options={projectOptions} placeholder="选择项目" />
              </Field>
              <Field label="关联需求">
                <SelectField value={requirementId} onChange={setRequirementId} options={reqOptions} />
              </Field>
              <Field label="严重程度">
                <SelectField value={severity} onChange={setSeverity} options={enumOptions("bug_severity", "bug_severity")} />
              </Field>
              <Field label="优先级">
                <SelectField value={priority} onChange={setPriority} options={enumOptions("priority", "priority")} />
              </Field>
              <Field label="状态">
                <SelectField value={status} onChange={setStatus} options={enumOptions("bug_status", "bug_status")} />
              </Field>
              <Field label="负责人">
                <SelectField value={assigneeId} onChange={setAssigneeId} options={userOptions} />
              </Field>
              <Field label="环境 / 版本" className="span-2">
                <Input value={environment} onChange={(e) => setEnvironment(e.target.value)} placeholder="如 Chrome 131 / Windows 11 / v2.0.0" maxLength={200} />
              </Field>
              <Field label="复现步骤" className="span-2" hint="按行编号，越具体越容易定位">
                <TextArea value={steps} onChange={(e) => setSteps(e.target.value)} rows={4} placeholder={"1. 进入任务看板\n2. 拖拽任务到已完成\n3. 观察列头计数"} />
              </Field>
              <Field label="现象描述" className="span-2" hint="支持 Markdown，可上传图片并插入到内容中">
                <div className="md-field">
                  <TextArea value={description} onChange={(e) => setDescription(e.target.value)} rows={3} placeholder="实际表现与预期表现分别是什么？" />
                  <MarkdownImageButton value={description} onChange={setDescription} />
                </div>
              </Field>
              {(status === "resolved" || status === "closed" || resolution) && (
                <Field label="解决方案" className="span-2" hint="记录原因与修复方式，便于回归验证">
                  <TextArea value={resolution} onChange={(e) => setResolution(e.target.value)} rows={3} placeholder="根因、修复方式与验证结果" />
                </Field>
              )}
            </div>
          )}

          {type === "task" && !isEdit && defaults?.requirement_id == null && (
            <div className="form-note" style={{ marginTop: 12 }}>
              <Sparkles size={13} />
              <span>想让 AI 直接完成？把负责人设为「AI 助手」，并在完成标准里写清可验证的产出要求。</span>
            </div>
          )}

          {error && (
            <div className="form-error" role="alert">
              <AlertCircle size={14} />
              <span>{error}</span>
            </div>
          )}
        </form>
      )}
    </Modal>
  );
}
