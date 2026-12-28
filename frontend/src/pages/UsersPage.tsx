import { useCallback, useEffect, useState, type FormEvent } from "react";
import { useNavigate } from "react-router-dom";
import { AlertCircle, ArrowLeft, Check, KeyRound, Pencil, Phone, Search, ShieldAlert, ShieldCheck, Trash2, User as UserIcon, UserPlus, Users } from "lucide-react";
import { Button, Input } from "@openuidev/react-ui";
import { api } from "../lib/api";
import { errorMessage, useApp } from "../lib/store";
import { useDebounced } from "../lib/hooks";
import { fmtDateTime } from "../lib/format";
import type { User } from "../lib/types";
import { Avatar, EmptyState, ErrorBlock, Field, Modal, PageLoading, Pager, SelectField, Spinner } from "../components/ui";

export function UsersPage() {
  const { isAdmin } = useApp();
  if (!isAdmin) return <NoAccess />;
  return <UsersAdmin />;
}

function NoAccess() {
  const navigate = useNavigate();
  return (
    <div className="page-scroll">
      <div className="page">
        <div className="card no-access-card">
          <span className="no-access-icon">
            <ShieldAlert size={24} />
          </span>
          <h1>仅管理员可访问</h1>
          <p>成员管理仅对管理员开放。如需添加成员、调整角色或重置密码，请联系团队管理员。</p>
          <Button variant="primary" size="small" iconLeft={<ArrowLeft size={13} />} onClick={() => navigate("/")}>
            返回个人看板
          </Button>
        </div>
      </div>
    </div>
  );
}

type EditTarget = { mode: "create" } | { mode: "edit"; user: User };

function UsersAdmin() {
  const { version, meta, me, refreshMe, refreshMeta, toast, askConfirm, invalidate } = useApp();
  const [items, setItems] = useState<User[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [fetching, setFetching] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [query, setQuery] = useState("");
  const debouncedQuery = useDebounced(query, 240);
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(20);
  const [editing, setEditing] = useState<EditTarget | null>(null);

  const load = useCallback(async () => {
    setFetching(true);
    try {
      const res = await api.users.list({ q: debouncedQuery.trim() || undefined, limit: pageSize, offset: (page - 1) * pageSize });
      setItems(res.items);
      setTotal(res.total);
      setError(null);
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setLoading(false);
      setFetching(false);
    }
  }, [debouncedQuery, page, pageSize]);

  useEffect(() => {
    void load();
  }, [load, version]);

  const pages = Math.max(1, Math.ceil(total / pageSize));
  useEffect(() => {
    if (page > pages) setPage(pages);
  }, [page, pages]);

  const refreshAll = async (saved?: User) => {
    await refreshMeta();
    if (saved && me && saved.id === me.id) await refreshMe();
    invalidate();
  };

  const handleSaved = async (saved: User, mode: "create" | "edit") => {
    setEditing(null);
    await refreshAll(mode === "edit" ? saved : undefined);
    toast(mode === "create" ? `已添加成员「${saved.name}」，可用手机号与初始密码登录` : `已保存成员「${saved.name}」的修改`);
  };

  const removeUser = (u: User) => {
    askConfirm({
      title: `删除成员「${u.name}」？`,
      description: "删除后该成员将无法再登录，其登录会话立即失效。其负责的项目、需求、任务与 BUG 会保留并变为「未分配」，历史评论与动态仍保留。",
      confirmText: "删除成员",
      danger: true,
      onConfirm: async () => {
        await api.users.remove(u.id);
        await refreshAll();
        toast(`成员「${u.name}」已删除`);
      },
    });
  };

  return (
    <div className="page-scroll">
      <div className="page">
        <div className="page-header">
          <div className="page-header-main">
            <h1 className="page-title">成员管理</h1>
            <p className="page-subtitle">添加团队成员、设置管理员权限或重置密码。系统不开放自助注册；成员管理仅管理员可见与操作。</p>
          </div>
          <div className="page-actions">
            <Button variant="primary" size="small" iconLeft={<UserPlus size={14} />} onClick={() => setEditing({ mode: "create" })}>
              添加成员
            </Button>
          </div>
        </div>

        <div className="toolbar">
          <div className="toolbar-left">
            <span className="muted" style={{ fontSize: 12 }}>
              管理员可查看全部功能；普通成员仅能使用业务功能，看不到成员管理与模型配置。
            </span>
          </div>
          <div className="toolbar-right">
            {fetching && <Spinner size={13} />}
            <div className="toolbar-search">
              <Search size={14} />
              <Input
                value={query}
                onChange={(e) => {
                  setQuery(e.target.value);
                  setPage(1);
                }}
                placeholder="搜索姓名、手机号、职位…"
                aria-label="搜索成员"
              />
            </div>
          </div>
        </div>

        {loading ? (
          <PageLoading rows={4} />
        ) : error ? (
          <ErrorBlock message={error} onRetry={() => void load()} />
        ) : (
          <div className="table-card">
            {items.length === 0 ? (
              <EmptyState
                icon={<Users size={20} />}
                title={query.trim() ? "没有找到匹配的成员" : "还没有成员"}
                description={query.trim() ? "换一个姓名或手机号关键词试试。" : "点击「添加成员」创建第一个可登录的成员账号。"}
                action={
                  query.trim() ? (
                    <Button variant="secondary" size="small" onClick={() => { setQuery(""); setPage(1); }}>
                      清除搜索
                    </Button>
                  ) : (
                    <Button variant="primary" size="small" iconLeft={<UserPlus size={14} />} onClick={() => setEditing({ mode: "create" })}>
                      添加成员
                    </Button>
                  )
                }
              />
            ) : (
              <>
                <div className="table-scroll">
                  <table className="data-table" style={{ minWidth: 860 }}>
                    <thead>
                      <tr>
                        <th>成员</th>
                        <th style={{ width: 138 }}>手机号（登录账号）</th>
                        <th style={{ width: 140 }}>职位 / 角色</th>
                        <th style={{ width: 124 }}>权限</th>
                        <th style={{ width: 120 }}>创建时间</th>
                        <th style={{ width: 96 }}>操作</th>
                      </tr>
                    </thead>
                    <tbody>
                      {items.map((u) => {
                        const isSelf = me?.id === u.id;
                        return (
                          <tr key={u.id} style={{ cursor: "default" }}>
                            <td>
                              <div className="row" style={{ gap: 8 }}>
                                <Avatar user={u} size="md" />
                                <div className="cell-main">
                                  <span className="cell-title">
                                    {u.name}
                                    {isSelf && <span className="tag" style={{ marginLeft: 6, background: "var(--accent-soft)", color: "var(--accent-600)" }}>我</span>}
                                    {u.is_ai && <span className="tag" style={{ marginLeft: 6 }}>AI 执行成员</span>}
                                  </span>
                                  <span className="cell-sub">{u.is_ai ? "系统内置 · 用于 AI 自动执行与任务指派" : u.is_admin ? "可管理成员、配置全局模型" : "可使用全部业务模块与 AI 助手"}</span>
                                </div>
                              </div>
                            </td>
                            <td>
                              {u.is_ai ? (
                                <span className="muted">内置账号</span>
                              ) : (
                                <span className="num" style={{ color: "var(--ink)", fontWeight: 600, fontSize: 12.5 }}>{u.phone ?? "—"}</span>
                              )}
                            </td>
                            <td>
                              <span style={{ color: "var(--ink-2)" }}>{u.role}</span>
                            </td>
                            <td>
                              {u.is_ai ? (
                                <span className="pill pill-gray"><span className="pill-dot" /> 系统内置</span>
                              ) : u.is_admin ? (
                                <span className="pill pill-accent"><ShieldCheck size={11} /> 管理员</span>
                              ) : (
                                <span className="pill pill-blue"><UserIcon size={11} /> 普通成员</span>
                              )}
                            </td>
                            <td>
                              <span className="muted" style={{ fontSize: 11.5 }}>{fmtDateTime(u.created_at, false)}</span>
                            </td>
                            <td>
                              {u.is_ai ? (
                                <span className="muted" style={{ fontSize: 11.5 }}>不可编辑</span>
                              ) : (
                                <div className="row" style={{ gap: 4 }}>
                                  <button type="button" className="icon-btn sm bordered" title="编辑成员" aria-label={`编辑成员 ${u.name}`} onClick={() => setEditing({ mode: "edit", user: u })}>
                                    <Pencil size={13} />
                                  </button>
                                  <button
                                    type="button"
                                    className="icon-btn sm"
                                    title={isSelf ? "不能删除当前登录的账号" : "删除成员"}
                                    aria-label={`删除成员 ${u.name}`}
                                    disabled={isSelf}
                                    style={isSelf ? { opacity: 0.35, cursor: "not-allowed" } : undefined}
                                    onClick={() => {
                                      if (!isSelf) removeUser(u);
                                    }}
                                  >
                                    <Trash2 size={13} />
                                  </button>
                                </div>
                              )}
                            </td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </div>
                <Pager page={page} pageSize={pageSize} total={total} itemLabel="位成员" onPageChange={setPage} onPageSizeChange={(n) => { setPageSize(n); setPage(1); }} />
              </>
            )}
          </div>
        )}
      </div>

      {editing && <UserFormModal editing={editing} onClose={() => setEditing(null)} onSaved={handleSaved} />}
    </div>
  );
}

function UserFormModal({
  editing,
  onClose,
  onSaved,
}: {
  editing: EditTarget;
  onClose: () => void;
  onSaved: (user: User, mode: "create" | "edit") => Promise<void>;
}) {
  const { meta } = useApp();
  const isEdit = editing.mode === "edit";
  const target = isEdit ? editing.user : null;

  const [name, setName] = useState(target?.name ?? "");
  const [phone, setPhone] = useState(target?.phone ?? "");
  const [role, setRole] = useState(target?.role ?? "");
  const [password, setPassword] = useState("");
  const [isAdmin, setIsAdmin] = useState(target?.is_admin ?? false);
  const palette = meta?.colors ?? ["#1F5D4C", "#B7622F", "#3E5C8A", "#7A5A8F", "#9A7B2F"];
  const [color, setColor] = useState(target?.color ?? palette[(meta?.users.length ?? 0) % palette.length]);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const submit = async (e?: FormEvent) => {
    e?.preventDefault();
    if (saving) return;
    setError(null);
    const cleanName = name.trim();
    const cleanPhone = phone.replace(/[\s-]/g, "");
    if (!cleanName) {
      setError("请填写成员姓名");
      return;
    }
    if (!/^\+?\d{6,20}$/.test(cleanPhone)) {
      setError("请输入有效的手机号（6-20 位数字）");
      return;
    }
    if (!isEdit && password.length < 4) {
      setError("请设置至少 4 位的初始密码");
      return;
    }
    if (isEdit && password && password.length < 4) {
      setError("新密码至少 4 位；留空表示不修改密码");
      return;
    }
    setSaving(true);
    try {
      let saved: User;
      if (isEdit && target) {
        const payload: { name: string; phone: string; role: string; is_admin: boolean; color: string; password?: string } = {
          name: cleanName,
          phone: cleanPhone,
          role: role.trim() || "成员",
          is_admin: isAdmin,
          color,
        };
        if (password) payload.password = password;
        saved = await api.users.update(target.id, payload);
      } else {
        saved = await api.users.create({ name: cleanName, phone: cleanPhone, password, role: role.trim() || "成员", color, is_admin: isAdmin });
      }
      await onSaved(saved, editing.mode);
    } catch (err) {
      setError(errorMessage(err));
      setSaving(false);
    }
  };

  const previewUser: User = {
    id: target?.id ?? 0,
    name: name.trim() || "新成员",
    phone: phone || null,
    role: role || "成员",
    color,
    is_ai: false,
    is_admin: isAdmin,
    created_at: null,
  };

  return (
    <Modal
      title={isEdit ? `编辑成员「${target?.name}」` : "添加成员"}
      subtitle={isEdit ? "修改资料、权限，或重置密码（密码留空则不修改）" : "创建后成员即可用手机号与初始密码登录；不开放自助注册"}
      onClose={() => {
        if (!saving) onClose();
      }}
      footer={
        <>
          <Button variant="secondary" size="small" onClick={onClose} disabled={saving}>
            取消
          </Button>
          <Button variant="primary" size="small" type="submit" form="user-form" disabled={saving}>
            {saving ? (
              <>
                <Spinner size={12} /> 保存中…
              </>
            ) : isEdit ? (
              "保存修改"
            ) : (
              "创建成员"
            )}
          </Button>
        </>
      }
    >
      <form id="user-form" onSubmit={submit} autoComplete="off">
        <div className="form-grid">
          <Field label="姓名" required>
            <Input value={name} onChange={(e) => setName(e.target.value)} placeholder="成员姓名" maxLength={40} autoFocus />
          </Field>
          <Field label="手机号（登录账号）" required hint={isEdit ? "修改手机号后，该成员需使用新手机号登录" : "6-20 位数字，不能与其他成员重复"}>
            <Input value={phone} onChange={(e) => setPhone(e.target.value.replace(/[^\d+\-\s]/g, ""))} placeholder="13800000000" inputMode="tel" maxLength={20} />
          </Field>
          <Field label="职位 / 角色说明">
            <Input value={role} onChange={(e) => setRole(e.target.value)} placeholder="如 前端工程师 / 产品经理" maxLength={40} />
          </Field>
          <Field label={isEdit ? "重置密码" : "初始密码"} required={!isEdit} hint={isEdit ? "留空则不修改；重置后该成员的其他登录会话会失效" : "至少 4 位；按约定明文保存，可由管理员随时重置"}>
            <Input type="password" value={password} onChange={(e) => setPassword(e.target.value)} placeholder={isEdit ? "留空不修改密码" : "至少 4 位"} autoComplete="new-password" maxLength={64} />
          </Field>

          <div className="span-2">
            <div className="role-choice-label">权限角色</div>
            <div className="role-choice-grid">
              <button type="button" className={`role-choice ${!isAdmin ? "active" : ""}`} onClick={() => setIsAdmin(false)} aria-pressed={!isAdmin}>
                <span className="role-choice-icon tone-blue">
                  <UserIcon size={15} />
                </span>
                <span className="role-choice-body">
                  <span className="role-choice-title">普通成员</span>
                  <span className="role-choice-desc">可使用全部业务模块与 AI 助手；看不到成员管理与模型配置</span>
                </span>
                {!isAdmin && <Check size={15} className="role-choice-check" />}
              </button>
              <button type="button" className={`role-choice ${isAdmin ? "active" : ""}`} onClick={() => setIsAdmin(true)} aria-pressed={isAdmin}>
                <span className="role-choice-icon tone-accent">
                  <ShieldCheck size={15} />
                </span>
                <span className="role-choice-body">
                  <span className="role-choice-title">管理员</span>
                  <span className="role-choice-desc">可以使用全部操作，并管理成员、配置全局模型</span>
                </span>
                {isAdmin && <Check size={15} className="role-choice-check" />}
              </button>
            </div>
          </div>

          <Field label="头像颜色" className="span-2">
            <div className="row" style={{ gap: 8 }}>
              <Avatar user={previewUser} size="md" />
              <div style={{ display: "flex", alignItems: "center", gap: 7 }}>
                {palette.map((c) => (
                  <button
                    key={c}
                    type="button"
                    aria-label={`选择颜色 ${c}`}
                    onClick={() => setColor(c)}
                    style={{
                      width: 21,
                      height: 21,
                      borderRadius: 6,
                      background: c,
                      border: color === c ? "2px solid #fff" : "2px solid transparent",
                      boxShadow: color === c ? `0 0 0 1.5px ${c}` : "inset 0 0 0 1px rgba(0,0,0,.08)",
                      display: "grid",
                      placeItems: "center",
                      color: "#fff",
                    }}
                  >
                    {color === c && <Check size={12} strokeWidth={3} />}
                  </button>
                ))}
              </div>
            </div>
          </Field>
        </div>

        <div className="form-note" style={{ marginTop: 12 }}>
          {isEdit && target?.is_admin && (
            <>
              <AlertCircle size={13} />
              <span>这是管理员账号：取消管理员身份前请确认团队中还有其他管理员；系统至少保留一位管理员。</span>
            </>
          )}
          {!(isEdit && target?.is_admin) && (
            <>
              <KeyRound size={13} />
              <span>小团队内部工具，密码按约定明文保存在数据库中；成员登录后可在「个人资料」中自行修改姓名、手机号与密码。</span>
            </>
          )}
        </div>

        {!isEdit && (
          <div className="form-note" style={{ marginTop: 8, background: "var(--surface-2)", borderColor: "var(--line-soft)", color: "var(--muted)" }}>
            <Phone size={13} />
            <span>请把手机号与初始密码线下告知成员。系统没有注册入口，只有管理员可以添加成员。</span>
          </div>
        )}

        {error && (
          <div className="form-error" role="alert">
            <AlertCircle size={14} />
            <span>{error}</span>
          </div>
        )}
      </form>
    </Modal>
  );
}
