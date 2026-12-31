import { useCallback, useEffect, useMemo, useState } from "react";
import {
  AlertTriangle,
  ArrowLeft,
  ArrowUpRight,
  BookOpen,
  Check,
  CheckCircle2,
  ChevronRight,
  Copy,
  Cpu,
  ExternalLink,
  Info,
  KeyRound,
  Plus,
  ShieldCheck,
  Sparkles,
  Terminal,
  Trash2,
} from "lucide-react";
import { Button } from "@openuidev/react-ui/Button";
import { Input } from "@openuidev/react-ui/Input";
import { api } from "../lib/api";
import { errorMessage, useApp } from "../lib/store";
import { copyText, fmtDateTime, timeAgo } from "../lib/format";
import type { AISettings, APIToken } from "../lib/types";
import { SelectField, Spinner } from "./ui";

/* ============================== 模型设置 ============================== */

const PRESETS = [
  { key: "deepseek", label: "DeepSeek", base_url: "https://api.deepseek.com", model: "deepseek-chat" },
  { key: "openai", label: "OpenAI", base_url: "https://api.openai.com/v1", model: "gpt-4o-mini" },
  { key: "qwen", label: "通义千问", base_url: "https://dashscope.aliyuncs.com/compatible-mode/v1", model: "qwen-plus" },
  { key: "custom", label: "自定义", base_url: "", model: "" },
];

const REASONING_EFFORT_OPTIONS = [
  { value: "default", label: "默认（由模型决定）" },
  { value: "none", label: "关闭 · 不思考" },
  { value: "low", label: "低 · 更快" },
  { value: "medium", label: "中 · 均衡" },
  { value: "high", label: "高 · 更深入" },
  { value: "max", label: "最高 · 最深入" },
];

const REASONING_EFFORT_LABELS: Record<string, string> = { none: "关闭", low: "低", medium: "中", high: "高", max: "最高" };

function detectPreset(baseUrl: string, model: string): string {
  const normalized = baseUrl.trim().replace(/\/+$/, "").toLowerCase();
  for (const p of PRESETS) {
    if (p.key !== "custom" && normalized === p.base_url.toLowerCase() && model.trim() === p.model) return p.key;
  }
  for (const p of PRESETS) {
    if (p.key !== "custom" && normalized === p.base_url.toLowerCase()) return p.key;
  }
  return "custom";
}

export function SettingsPanel({ onBack }: { onBack: () => void }) {
  const { toast, refreshAiStatus, askConfirm } = useApp();
  const [saved, setSaved] = useState<AISettings | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [baseUrl, setBaseUrl] = useState("");
  const [model, setModel] = useState("");
  const [reasoningEffort, setReasoningEffort] = useState("");
  const [apiKey, setApiKey] = useState("");
  const [preset, setPreset] = useState("deepseek");
  const [saving, setSaving] = useState(false);
  const [testing, setTesting] = useState(false);
  const [clearing, setClearing] = useState(false);
  const [result, setResult] = useState<{ ok: boolean; message: string } | null>(null);

  const applySaved = (s: AISettings) => {
    setSaved(s);
    setBaseUrl(s.base_url);
    setModel(s.model);
    setReasoningEffort(s.reasoning_effort || "");
    setPreset(detectPreset(s.base_url, s.model));
    setApiKey("");
  };

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const s = await api.ai.settings();
      applySaved(s);
      setLoadError(null);
    } catch (err) {
      setLoadError(errorMessage(err));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const choosePreset = (key: string) => {
    setPreset(key);
    const p = PRESETS.find((x) => x.key === key);
    if (p && p.key !== "custom") {
      setBaseUrl(p.base_url);
      setModel(p.model);
    }
    setResult(null);
  };

  const validate = (): string | null => {
    if (!baseUrl.trim()) return "请填写 Base URL";
    if (!/^https?:\/\//i.test(baseUrl.trim())) return "Base URL 需以 http:// 或 https:// 开头";
    if (!model.trim()) return "请填写模型名称";
    return null;
  };

  const save = async () => {
    const msg = validate();
    if (msg) {
      setResult({ ok: false, message: msg });
      return;
    }
    setSaving(true);
    setResult(null);
    try {
      const payload: { base_url: string; model: string; reasoning_effort: string; api_key?: string } = {
        base_url: baseUrl.trim().replace(/\/+$/, ""),
        model: model.trim(),
        reasoning_effort: reasoningEffort,
      };
      if (apiKey.trim()) payload.api_key = apiKey.trim();
      const res = await api.ai.saveSettings(payload);
      applySaved(res);
      const effortText = res.reasoning_effort ? ` · 思考强度 ${REASONING_EFFORT_LABELS[res.reasoning_effort] ?? res.reasoning_effort}` : "";
      setResult({ ok: true, message: res.mode === "llm" ? `设置已保存，当前使用 ${res.model} · ${res.provider_label}${effortText}。` : "设置已保存，当前为本地模式；填写 API Key 后即可启用模型。" });
      toast("模型设置已保存");
      await refreshAiStatus();
    } catch (err) {
      setResult({ ok: false, message: errorMessage(err) });
    } finally {
      setSaving(false);
    }
  };

  const test = async () => {
    const msg = validate();
    if (msg) {
      setResult({ ok: false, message: msg });
      return;
    }
    if (!apiKey.trim() && !saved?.has_api_key) {
      setResult({ ok: false, message: "尚未填写 API Key，无法测试连接。可以先输入 Key，或直接保存后切换到本地模式。" });
      return;
    }
    setTesting(true);
    setResult(null);
    try {
      const res = await api.ai.testSettings({ base_url: baseUrl.trim().replace(/\/+$/, ""), model: model.trim(), reasoning_effort: reasoningEffort, api_key: apiKey.trim() || undefined });
      setResult({ ok: res.ok, message: res.message });
    } catch (err) {
      setResult({ ok: false, message: errorMessage(err) });
    } finally {
      setTesting(false);
    }
  };

  const clearKey = () => {
    askConfirm({
      title: "清除已保存的 API Key？",
      description: "清除后会回退到环境变量中的 Key（如已配置）或本地模式；Base URL 与模型名称会保留。",
      confirmText: "清除 Key",
      danger: true,
      onConfirm: async () => {
        setClearing(true);
        try {
          const res = await api.ai.saveSettings({ clear_api_key: true });
          applySaved(res);
          setResult({ ok: true, message: res.mode === "llm" ? "已清除页面保存的 Key，当前使用环境变量中的 Key。" : "已清除 API Key，当前回退到本地模式。" });
          toast("API Key 已清除");
          await refreshAiStatus();
        } finally {
          setClearing(false);
        }
      },
    });
  };

  if (loading) {
    return (
      <div className="ai-panel-scroll">
        <div className="ai-panel">
          <div className="page-loading">
            <div className="skeleton skeleton-line" style={{ width: "35%", height: 20 }} />
            <div className="skeleton" style={{ height: 64, borderRadius: 12 }} />
            <div className="skeleton" style={{ height: 260, borderRadius: 12 }} />
          </div>
        </div>
      </div>
    );
  }

  if (loadError || !saved) {
    return (
      <div className="ai-panel-scroll">
        <div className="ai-panel">
          <div className="page-error">
            <AlertTriangle size={16} />
            <span style={{ flex: 1 }}>{loadError ?? "读取设置失败"}</span>
            <button type="button" className="text-link accent" onClick={() => void load()}>
              重试
            </button>
          </div>
        </div>
      </div>
    );
  }

  const sourceLabel = saved.key_source === "settings" ? "页面设置" : saved.key_source === "env" ? "环境变量 LLM_API_KEY" : "未配置";

  return (
    <div className="ai-panel-scroll">
      <div className="ai-panel">
        <div className="panel-heading">
          <h2>模型设置</h2>
          <p>接入任意 OpenAI 兼容模型（DeepSeek、OpenAI、通义千问、Kimi 或本地推理服务）。未配置 Key 时，小舟会自动使用内置本地模式，所有演示流程仍然可用。</p>
        </div>

        <div className="ai-status-card">
          <span className={`ai-status-card-icon ${saved.mode === "llm" ? "tone-green" : "tone-amber"}`}>{saved.mode === "llm" ? <Cpu size={17} /> : <Sparkles size={17} />}</span>
          <div className="ai-status-card-body">
            <div className="ai-status-card-title">
              {saved.mode === "llm" ? "模型模式已启用" : "本地模式运行中"}
              {saved.mode === "llm" && <span className="pill pill-green" style={{ marginLeft: 8 }}><span className="pill-dot" /> 已连接</span>}
            </div>
            <div className="ai-status-card-sub">
              {saved.mode === "llm"
                ? `${saved.model} · ${saved.provider_label}${saved.reasoning_effort ? ` · 思考强度 ${REASONING_EFFORT_LABELS[saved.reasoning_effort] ?? saved.reasoning_effort}` : ""} · Key ${saved.api_key_masked}（${sourceLabel}）`
                : "无需 API Key，支持结构化查询、新建、需求澄清、任务拆解与自动完成任务；配置 Key 后可开放式对话。"}
            </div>
          </div>
        </div>

        <div className="panel-card">
          <div className="panel-card-title">
            <Cpu size={15} /> 服务提供方
          </div>
          <div className="preset-row">
            {PRESETS.map((p) => (
              <button key={p.key} type="button" className={`preset-chip ${preset === p.key ? "active" : ""}`} onClick={() => choosePreset(p.key)}>
                {p.label}
              </button>
            ))}
          </div>
          <div className="form-grid">
            <div className="field span-2">
              <span className="field-label">Base URL</span>
              <Input value={baseUrl} onChange={(e) => { setBaseUrl(e.target.value); setPreset("custom"); }} placeholder="https://api.deepseek.com" spellCheck={false} />
              <span className="field-hint">OpenAI 兼容接口地址，通常以 /v1 结尾（DeepSeek 可省略）。</span>
            </div>
            <div className="field">
              <span className="field-label">模型名称</span>
              <Input value={model} onChange={(e) => setModel(e.target.value)} placeholder="deepseek-chat" spellCheck={false} />
              <span className="field-hint">如 deepseek-chat、gpt-4o-mini、qwen-plus。</span>
            </div>
            <div className="field">
              <span className="field-label">思考强度</span>
              <SelectField
                value={reasoningEffort || "default"}
                onChange={(v) => setReasoningEffort(v === "default" ? "" : v)}
                options={REASONING_EFFORT_OPTIONS}
              />
              <span className="field-hint">以 reasoning_effort 应用到模型对话请求，控制推理深度与思考开关；各提供方支持的档位不同（如 DeepSeek、通义千问、OpenAI 推理模型），默认不指定、由模型决定。</span>
            </div>
            <div className="field span-2">
              <span className="field-label">API Key</span>
              <Input
                type="password"
                value={apiKey}
                onChange={(e) => setApiKey(e.target.value)}
                placeholder={saved.has_api_key ? `已保存：${saved.api_key_masked}（留空保持不变）` : "sk-…"}
                autoComplete="new-password"
                spellCheck={false}
              />
              <span className="field-hint">{saved.has_api_key ? `当前 Key 来源：${sourceLabel}。留空保存不会覆盖已有 Key。` : "只保存在本机数据库，接口不会回显明文。"}</span>
            </div>
          </div>

          <div className="form-actions">
            <Button variant="primary" size="small" onClick={() => void save()} disabled={saving || testing}>
              {saving ? <Spinner size={12} /> : null}
              {saving ? "保存中…" : "保存设置"}
            </Button>
            <Button variant="secondary" size="small" onClick={() => void test()} disabled={saving || testing}>
              {testing ? <Spinner size={12} /> : null}
              {testing ? "测试中…" : "测试连接"}
            </Button>
            {saved.key_source === "settings" && (
              <button type="button" className="text-link" style={{ color: "var(--red)", marginLeft: "auto" }} onClick={clearKey} disabled={clearing}>
                <Trash2 size={12} /> 清除已保存的 Key
              </button>
            )}
          </div>

          {result && (
            <div className="form-result">
              <div className={result.ok ? "form-note" : "form-error"} style={{ marginTop: 0 }}>
                {result.ok ? <CheckCircle2 size={14} /> : <AlertTriangle size={14} />}
                <span>{result.message}</span>
              </div>
            </div>
          )}
          <div className="form-result form-note" style={{ background: "var(--surface-2)", borderColor: "var(--line-soft)", color: "var(--muted)" }}>
            <Info size={13} />
            <span>保存前可以先用「测试连接」验证地址、Key 与模型名称；测试不会保存设置。提示：切换模式后，已有的站点数据与本地向导状态互不影响。</span>
          </div>
        </div>

        <div className="panel-card">
          <div className="panel-card-title">
            <Sparkles size={15} /> 两种模式能做什么
          </div>
          <div className="form-grid">
            <div>
              <div style={{ fontSize: 12.5, fontWeight: 650, marginBottom: 6 }}>本地模式（无需 Key，开箱即用）</div>
              <ul className="api-note-list">
                <li>查询项目、需求、任务、BUG 与工作简报</li>
                <li>新建与更新任务、BUG、项目，流转状态</li>
                <li>5 个问题的需求澄清向导，生成结构化需求</li>
                <li>把需求拆解为带完成标准的任务清单</li>
                <li>读取 AI 助手待办，认领并写入交付内容完成任务</li>
              </ul>
            </div>
            <div>
              <div style={{ fontSize: 12.5, fontWeight: 650, marginBottom: 6 }}>模型模式（DeepSeek / OpenAI 兼容）</div>
              <ul className="api-note-list">
                <li>开放式多轮对话，理解更口语化的表达</li>
                <li>根据上下文追问澄清，自动整理背景与验收标准</li>
                <li>按需求内容智能拆解任务，分配负责人与工时</li>
                <li>任务自动执行时产出更贴合语境的交付内容</li>
                <li>通过函数调用完成站点全部管理动作</li>
              </ul>
            </div>
          </div>
          <div className="form-note" style={{ marginTop: 12 }}>
            <ShieldCheck size={14} />
            <span>模型调用由后端代理转发，API Key 不会返回给浏览器；所有工具调用都走站点同一套业务校验，不会绕过权限与数据约束。</span>
          </div>
        </div>

        <button type="button" className="text-link" onClick={onBack}>
          <ArrowLeft size={13} /> 返回对话
        </button>
      </div>
    </div>
  );
}

/* ============================== API 接入 ============================== */

export interface LatestToken {
  id: number;
  token: string;
  name: string;
}

const ENDPOINTS = [
  { method: "GET", path: "/api/agent/tasks?assignee=ai&status=todo", desc: "读取可执行任务，含需求背景与完成标准" },
  { method: "GET", path: "/api/agent/tasks/{id}", desc: "读取单个任务的完整信息" },
  { method: "POST", path: "/api/agent/tasks/{id}/claim", desc: "认领任务：状态变为进行中，负责人设为 AI 助手" },
  { method: "POST", path: "/api/agent/tasks/{id}/complete", desc: "提交完成说明，写入完成说明、评论、工时与动态" },
  { method: "POST", path: "/api/agent/tasks/{id}/comment", desc: "追加评论或记录阻塞原因" },
];

export function ApiPanel({ latestToken, setLatestToken, onBack }: { latestToken: LatestToken | null; setLatestToken: (v: LatestToken | null) => void; onBack: () => void }) {
  const { toast, askConfirm } = useApp();
  const [tokens, setTokens] = useState<APIToken[]>([]);
  const [loading, setLoading] = useState(true);
  const [newName, setNewName] = useState("我的 AI 编程助手");
  const [creating, setCreating] = useState(false);
  const [copied, setCopied] = useState<string | null>(null);
  const baseUrl = window.location.origin;

  const loadTokens = useCallback(async () => {
    try {
      setTokens(await api.ai.tokens());
    } catch (err) {
      toast(errorMessage(err), "error");
    } finally {
      setLoading(false);
    }
  }, [toast]);

  useEffect(() => {
    void loadTokens();
  }, [loadTokens]);

  const copy = async (text: string, key: string) => {
    const ok = await copyText(text);
    if (ok) {
      setCopied(key);
      window.setTimeout(() => setCopied((cur) => (cur === key ? null : cur)), 1800);
    } else {
      toast("复制失败，请手动选择文本复制", "error");
    }
  };

  const createToken = async () => {
    const name = newName.trim();
    if (!name) {
      toast("请先给令牌起个名字，例如「Claude Code」", "error");
      return;
    }
    setCreating(true);
    try {
      const res = await api.ai.createToken(name);
      setLatestToken({ id: res.id, token: res.token, name: res.name });
      setNewName("我的 AI 编程助手");
      await loadTokens();
      toast("令牌已生成，请立即复制保存");
    } catch (err) {
      toast(errorMessage(err), "error");
    } finally {
      setCreating(false);
    }
  };

  const revoke = (token: APIToken) => {
    askConfirm({
      title: `撤销令牌「${token.name}」？`,
      description: "撤销后，所有使用该令牌的外部 Agent 请求会立即返回 401，且无法恢复。已创建的任务与完成记录不受影响。",
      confirmText: "撤销令牌",
      danger: true,
      onConfirm: async () => {
        await api.ai.revokeToken(token.id);
        if (latestToken?.id === token.id) setLatestToken(null);
        await loadTokens();
        toast("令牌已撤销");
      },
    });
  };

  const tokenForPrompt = latestToken?.token ?? "<你的令牌>";
  const promptText = useMemo(
    () =>
      [
        "你正在连接「飞舟 PMS」的任务 API，请通过它读取任务并自动完成。",
        `Base URL: ${baseUrl}`,
        `认证方式：请求头 X-API-Key: ${tokenForPrompt}`,
        "",
        "工作步骤：",
        "1. GET /api/agent/tasks?assignee=ai&status=todo 读取待办任务（包含 description、acceptance_criteria 与需求背景）；",
        "2. 对每个任务先 POST /api/agent/tasks/{id}/claim 认领；",
        "3. 阅读任务要求并实际完成工作；",
        "4. POST /api/agent/tasks/{id}/complete，请求体：{\"summary\": \"写清做了什么、产出是什么、如何验证\", \"consumed_hours\": 1.5}；",
        "5. 若任务受阻，POST complete 时传 \"status\": \"doing\" 说明原因，并 POST /api/agent/tasks/{id}/comment 记录阻塞，不要谎报完成；",
        "6. 全部结束后用表格汇总：任务编号、标题、状态变化与产出摘要。",
        "",
        "参考文档：GET /api/agent/guide · /api/agent/manifest · /openapi.json",
      ].join("\n"),
    [baseUrl, tokenForPrompt],
  );

  const curlText = [
    `# 读取指派给 AI 的待办任务`,
    `curl -s "${baseUrl}/api/agent/tasks?assignee=ai&status=todo" \\`,
    `  -H "X-API-Key: $PMS_TOKEN"`,
    ``,
    `# 认领任务（任务状态变为 doing）`,
    `curl -s -X POST "${baseUrl}/api/agent/tasks/12/claim" \\`,
    `  -H "X-API-Key: $PMS_TOKEN" -H "Content-Type: application/json" \\`,
    `  -d '{"agent_name": "Claude Code"}'`,
    ``,
    `# 提交完成说明（写入 completion_note、评论与动态）`,
    `curl -s -X POST "${baseUrl}/api/agent/tasks/12/complete" \\`,
    `  -H "X-API-Key: $PMS_TOKEN" -H "Content-Type: application/json" \\`,
    `  -d '{"summary": "已完成…\\n验证：…", "consumed_hours": 1.5}'`,
  ].join("\n");

  return (
    <div className="ai-panel-scroll">
      <div className="ai-panel wider">
        <div className="panel-heading">
          <h2>API 接入</h2>
          <p>让外部 AI（Claude Code、Cursor、自建 Agent 等）直接读取任务列表、认领任务并提交完成说明，把「AI 自动完成任务」接到任何工具里。</p>
        </div>

        <div className="api-hero">
          <span className="api-hero-icon">
            <Terminal size={16} />
          </span>
          <div style={{ flex: 1, minWidth: 0 }}>
            <div className="api-hero-title">Agent API · 三步完成「读取 → 认领 → 完成」</div>
            <div className="api-hero-desc">与站点 UI、AI 助手共用同一套业务操作：外部 Agent 写回的完成说明、评论、工时与动态会实时出现在任务详情与个人看板中。</div>
            <div className="api-hero-links">
              <a className="api-link-btn" href="/api/agent/guide" target="_blank" rel="noreferrer">
                <BookOpen size={12} /> 接入指南（Markdown）
              </a>
              <a className="api-link-btn" href="/api/agent/manifest" target="_blank" rel="noreferrer">
                <Sparkles size={12} /> 能力清单（JSON）
              </a>
              <a className="api-link-btn" href="/docs" target="_blank" rel="noreferrer">
                <ExternalLink size={12} /> OpenAPI / Swagger
              </a>
              <a className="api-link-btn" href="/llms.txt" target="_blank" rel="noreferrer">
                <ExternalLink size={12} /> llms.txt
              </a>
            </div>
            <div className="api-base-row">
              <span className="api-base-label">BASE URL</span>
              <span className="api-base-value">{baseUrl}</span>
              <button type="button" className="api-link-btn" style={{ height: 24, padding: "0 7px" }} onClick={() => void copy(baseUrl, "base")}>
                {copied === "base" ? <Check size={12} /> : <Copy size={12} />} {copied === "base" ? "已复制" : "复制"}
              </button>
            </div>
          </div>
        </div>

        <div className="panel-card">
          <div className="panel-card-title">
            <KeyRound size={15} /> API 令牌
          </div>
          <div className="token-create-row">
            <Input value={newName} onChange={(e) => setNewName(e.target.value)} placeholder="令牌名称，例如 Claude Code / 周报机器人" maxLength={80} onKeyDown={(e) => { if (e.key === "Enter") void createToken(); }} />
            <Button variant="primary" size="small" iconLeft={creating ? <Spinner size={12} /> : <Plus size={14} />} onClick={() => void createToken()} disabled={creating}>
              {creating ? "生成中…" : "生成令牌"}
            </Button>
          </div>

          {latestToken && (
            <div className="token-new">
              <div className="token-new-label">
                <CheckCircle2 size={13} /> 新令牌「{latestToken.name}」已生成
              </div>
              <div className="token-new-value">
                <code>{latestToken.token}</code>
                <button type="button" className="copy-inline" title="复制完整令牌" aria-label="复制完整令牌" onClick={() => void copy(latestToken.token, "new-token")}>
                  {copied === "new-token" ? <Check size={13} style={{ color: "var(--accent)" }} /> : <Copy size={13} />}
                </button>
              </div>
              <div className="token-new-hint">完整令牌只显示这一次，关闭或刷新后无法再次查看；服务端仅保存哈希值。请立即复制并妥善保存。</div>
            </div>
          )}

          {loading ? (
            <div className="api-empty">
              <Spinner size={14} />
            </div>
          ) : tokens.length === 0 ? (
            <div className="api-empty">还没有 API 令牌。填写名称并点击「生成令牌」，然后把提示词复制给外部 AI 编程助手。</div>
          ) : (
            <div className="token-list">
              {tokens.map((t) => (
                <div key={t.id} className={`token-row ${t.revoked ? "revoked" : ""}`}>
                  <div className="token-main">
                    <div className="token-name">
                      {t.name}
                      {t.revoked ? <span className="pill pill-gray"><span className="pill-dot" /> 已撤销</span> : <span className="pill pill-green"><span className="pill-dot" /> 有效</span>}
                    </div>
                    <div className="token-meta">
                      <span className="token-prefix">{t.prefix}</span>
                      <span className="dot-sep"> · </span>
                      创建于 {fmtDateTime(t.created_at, false)}
                      <span className="dot-sep"> · </span>
                      {t.last_used_at ? `最近使用 ${timeAgo(t.last_used_at)}` : "尚未使用"}
                    </div>
                  </div>
                  {!t.revoked && (
                    <Button variant="secondary" size="extra-small" buttonType="destructive" onClick={() => revoke(t)}>
                      撤销
                    </Button>
                  )}
                </div>
              ))}
            </div>
          )}
        </div>

        <div className="panel-card">
          <div className="panel-card-title">
            <Sparkles size={15} /> 复制给 AI 编程助手的提示词
            {latestToken && (
              <span className="tag" style={{ marginLeft: 4, background: "var(--accent-soft)", color: "var(--accent-600)" }}>
                已包含新令牌
              </span>
            )}
          </div>
          <div className="code-wrap">
            <pre className="code-block" style={{ whiteSpace: "pre-wrap", wordBreak: "break-word" }}>{promptText}</pre>
            <button type="button" className={`code-copy ${copied === "prompt" ? "copied" : ""}`} onClick={() => void copy(promptText, "prompt")}>
              {copied === "prompt" ? <Check size={12} /> : <Copy size={12} />}
              {copied === "prompt" ? "已复制" : "复制提示词"}
            </button>
          </div>
          <div className="field-hint" style={{ marginTop: 8 }}>
            把这段提示词发给 Claude Code、Cursor 或其他 AI 编程助手，并给它可以访问本服务的网络环境，它就会自动读取并完成任务。{!latestToken && " 提示词中的 <你的令牌> 需要替换为上方生成的真实令牌。"}
          </div>
        </div>

        <div className="panel-card">
          <div className="panel-card-title">
            <Terminal size={15} /> 接口与 curl 示例
          </div>
          <div className="endpoint-list" style={{ marginBottom: 11 }}>
            {ENDPOINTS.map((e) => (
              <div key={e.method + e.path} className="endpoint-row">
                <span className={`method ${e.method === "POST" ? "post" : ""}`}>{e.method}</span>
                <span className="endpoint-path">{e.path}</span>
                <span className="endpoint-desc">{e.desc}</span>
              </div>
            ))}
          </div>
          <div className="code-wrap">
            <pre className="code-block">{curlText}</pre>
            <button type="button" className={`code-copy ${copied === "curl" ? "copied" : ""}`} onClick={() => void copy(curlText, "curl")}>
              {copied === "curl" ? <Check size={12} /> : <Copy size={12} />}
              {copied === "curl" ? "已复制" : "复制"}
            </button>
          </div>
          <ul className="api-note-list" style={{ marginTop: 11 }}>
            <li>请求头使用 X-API-Key（也支持 Authorization: Bearer &lt;token&gt;）；令牌只显示一次，服务端仅保存 SHA-256 哈希。</li>
            <li>撤销立即生效：旧令牌再次请求会返回 401；每次成功调用会更新「最近使用」时间。</li>
            <li>complete 默认 status=done；执行受阻时传 status=doing 并说明原因，不会把任务误标为完成。</li>
            <li>站点 REST API 全部在 /docs 中可交互调试；/api/agent/guide 提供可直接交给 AI 的 Markdown 说明。</li>
          </ul>
        </div>

        <button type="button" className="text-link" onClick={onBack}>
          <ArrowLeft size={13} /> 返回对话
        </button>
      </div>
    </div>
  );
}
