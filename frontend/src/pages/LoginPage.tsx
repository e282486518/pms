import { useState, type FormEvent } from "react";
import { ArrowRight, CheckCircle2, KeyRound, Layers, ListChecks, Phone, ShieldCheck, Sparkles } from "lucide-react";
import { Button } from "@openuidev/react-ui/Button";
import { Input } from "@openuidev/react-ui/Input";
import { BrandMark } from "../components/Brand";
import { errorMessage, useApp } from "../lib/store";
import { Spinner } from "../components/ui";

const DEMO_ACCOUNTS = [
  { label: "管理员", name: "林墨", phone: "13800000001", desc: "全部功能 + 成员管理 + 模型配置" },
  { label: "普通成员", name: "苏辰", phone: "13800000002", desc: "除成员管理与模型配置外的全部功能" },
];

const HIGHLIGHTS = [
  { icon: Layers, title: "六个模块，刚刚好", desc: "个人看板、项目、需求、任务、BUG、AI，去掉重流程，信息密度更高。" },
  { icon: Sparkles, title: "小舟帮你把事做完", desc: "一个对话框完成需求澄清、任务拆解，并读取待办任务自动完成、写入交付说明。" },
  { icon: ListChecks, title: "对 AI 与自动化友好", desc: "全部能力先有 API；外部 AI 用一枚令牌即可读取、认领并提交完成说明。" },
];

const ACCOUNT_KEY = "pms_last_phone";

export function LoginPage() {
  const { login } = useApp();
  const [phone, setPhone] = useState(() => {
    try {
      return window.localStorage.getItem(ACCOUNT_KEY) ?? "";
    } catch {
      return "";
    }
  });
  const [password, setPassword] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const submit = async (e?: FormEvent) => {
    e?.preventDefault();
    if (submitting) return;
    if (!phone.trim()) {
      setError("请输入手机号");
      return;
    }
    if (!password) {
      setError("请输入密码");
      return;
    }
    setSubmitting(true);
    setError(null);
    try {
      try {
        window.localStorage.setItem(ACCOUNT_KEY, phone.trim());
      } catch {
        /* ignore */
      }
      await login(phone, password);
    } catch (err) {
      setError(errorMessage(err));
      setSubmitting(false);
    }
  };

  const fillDemo = (demoPhone: string) => {
    setPhone(demoPhone);
    setPassword("123456");
    setError(null);
  };

  return (
    <div className="login-page">
      <aside className="login-aside">
        <div className="login-aside-top">
          <span className="brand-mark" style={{ width: 34, height: 34, borderRadius: 10 }}>
            <BrandMark size={22} />
          </span>
          <div className="brand-text">
            <span className="brand-name" style={{ fontSize: 17 }}>
              飞舟
            </span>
            <span className="brand-sub">PMS · 项目管理</span>
          </div>
        </div>

        <div className="login-aside-main">
          <div className="login-aside-eyebrow">
            <span className="status-dot" /> 轻量 · 紧凑 · AI 原生
          </div>
          <h1>
            让项目、任务与 AI
            <br />
            落在同一条工作流里。
          </h1>
          <p className="login-aside-lead">参考禅道做减法，只保留团队每天真正会用到的六个模块；把重复的同步、拆解与收尾交给小舟。</p>
          <div className="login-highlights">
            {HIGHLIGHTS.map((h) => {
              const Icon = h.icon;
              return (
                <div key={h.title} className="login-highlight">
                  <span className="login-highlight-icon">
                    <Icon size={15} />
                  </span>
                  <div>
                    <div className="login-highlight-title">{h.title}</div>
                    <div className="login-highlight-desc">{h.desc}</div>
                  </div>
                </div>
              );
            })}
          </div>
        </div>

        <div className="login-aside-foot">
          <span>飞舟工作区</span>
          <span className="dot-sep">·</span>
          <span>小团队研发协作</span>
        </div>
      </aside>

      <main className="login-main">
        <div className="login-card">
          <div className="login-mobile-brand">
            <span className="brand-mark" style={{ width: 30, height: 30 }}>
              <BrandMark size={19} />
            </span>
            <span className="brand-name" style={{ color: "var(--ink)", fontSize: 16 }}>
              飞舟 PMS
            </span>
          </div>

          <div className="login-eyebrow">欢迎回来</div>
          <h2>登录飞舟 PMS</h2>
          <p className="login-sub">使用手机号和密码登录。系统不开放自助注册，账号由管理员在「成员管理」中创建。</p>

          <form className="login-form" onSubmit={submit} autoComplete="on">
            <div className="field">
              <span className="field-label">手机号</span>
              <div className="input-with-icon">
                <Phone size={15} />
                <Input
                  value={phone}
                  onChange={(e) => setPhone(e.target.value.replace(/[^\d+\-]/g, ""))}
                  placeholder="请输入手机号"
                  inputMode="tel"
                  autoComplete="username"
                  maxLength={20}
                  autoFocus
                  aria-label="手机号"
                />
              </div>
            </div>
            <div className="field">
              <span className="field-label">密码</span>
              <div className="input-with-icon">
                <KeyRound size={15} />
                <Input
                  type="password"
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder="请输入密码"
                  autoComplete="current-password"
                  maxLength={64}
                  aria-label="密码"
                />
              </div>
            </div>

            {error && (
              <div className="login-error" role="alert">
                {error}
              </div>
            )}

            <Button variant="primary" size="large" type="submit" disabled={submitting} className="login-submit" iconRight={submitting ? undefined : <ArrowRight size={15} />}>
              {submitting ? (
                <>
                  <Spinner size={13} /> 登录中…
                </>
              ) : (
                "登录"
              )}
            </Button>
          </form>

          <div className="login-demo">
            <div className="login-demo-head">
              <span>预置演示账号</span>
              <span className="login-demo-pass">密码均为 123456</span>
            </div>
            <div className="login-demo-list">
              {DEMO_ACCOUNTS.map((acc) => (
                <button key={acc.phone} type="button" className="login-demo-item" onClick={() => fillDemo(acc.phone)} title={`填入 ${acc.name} 的演示账号`}>
                  <span className={`login-demo-icon ${acc.label === "管理员" ? "tone-accent" : "tone-blue"}`}>{acc.label === "管理员" ? <ShieldCheck size={14} /> : <CheckCircle2 size={14} />}</span>
                  <span className="login-demo-body">
                    <span className="login-demo-name">
                      {acc.label} · {acc.name} <span className="num">{acc.phone}</span>
                    </span>
                    <span className="login-demo-desc">{acc.desc}</span>
                  </span>
                  <span className="login-demo-fill">填入</span>
                </button>
              ))}
            </div>
            <div className="login-demo-hint">首次部署的演示账号；管理员登录后可在「成员管理」中修改资料与密码。</div>
          </div>
        </div>
        <div className="login-foot">© 2026 飞舟 PMS · 小团队研发协作工作台</div>
      </main>
    </div>
  );
}
