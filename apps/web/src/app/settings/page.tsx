"use client";

import { useCallback, useEffect, useState } from "react";
import {
  AlertTriangle,
  Building2,
  Check,
  Cpu,
  KeyRound,
  LogOut,
  ShieldCheck,
  Users,
} from "lucide-react";
import { IntegrationsPanel } from "@/components/IntegrationsPanel";
import {
  apiFetch,
  getLocalPrefs,
  getStoredToken,
  saveLocalPrefs,
  setStoredToken,
  setStoredWorkspaceId,
  type AccessMode,
  type AuthMeResponse,
  type AuthTokenResponse,
  type HealthInfo,
  type InstitutionProfile,
  type InstitutionResolveResponse,
  type LocalClientPrefs,
} from "@/lib/api";

const ACCESS_MODES: { value: AccessMode; label: string }[] = [
  { value: "none", label: "仅出版商直链" },
  { value: "carsi", label: "CARSI 联合认证" },
  { value: "ezproxy", label: "高校 EZproxy" },
  { value: "vpn", label: "校园 VPN" },
  { value: "zotero", label: "Zotero Connector" },
];

export default function SettingsPage() {
  const [health, setHealth] = useState<HealthInfo | null>(null);
  const [me, setMe] = useState<AuthMeResponse | null>(null);

  // Institution profile state
  const [accessMode, setAccessMode] = useState<AccessMode>("none");
  const [instName, setInstName] = useState("");
  const [ezproxyTpl, setEzproxyTpl] = useState("");
  const [vpnUrl, setVpnUrl] = useState("");
  const [carsiHint, setCarsiHint] = useState("");
  const [zoteroEnabled, setZoteroEnabled] = useState(false);
  const [instWarnings, setInstWarnings] = useState<string[]>([]);
  const [testUrl, setTestUrl] = useState("https://doi.org/10.1093/plcell/koaf001");
  const [resolvePreview, setResolvePreview] =
    useState<InstitutionResolveResponse | null>(null);

  // Local client prefs (BYOK / Ollama / Privacy)
  const [prefs, setPrefs] = useState<LocalClientPrefs>(getLocalPrefs);

  // Multi-user auth form
  const [authTab, setAuthTab] = useState<"login" | "register">("login");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [displayName, setDisplayName] = useState("");
  const [newWsName, setNewWsName] = useState("");

  const [error, setError] = useState<string | null>(null);
  const [savedNotice, setSavedNotice] = useState<string | null>(null);

  const loadSettings = useCallback(async () => {
    setError(null);
    try {
      const h = await apiFetch<HealthInfo>("/api/health");
      setHealth(h);
    } catch {
      // ignore if api offline
    }

    try {
      const [meData, instData] = await Promise.all([
        apiFetch<AuthMeResponse>("/api/auth/me"),
        apiFetch<InstitutionProfile>("/api/institution"),
      ]);
      setMe(meData);
      setAccessMode(instData.access_mode);
      setInstName(instData.institution_name || "");
      setEzproxyTpl(instData.ezproxy_template || "");
      setVpnUrl(instData.vpn_portal_url || "");
      setCarsiHint(instData.carsi_idp_hint || "");
      setZoteroEnabled(instData.zotero_enabled);
      setInstWarnings(instData.warnings || []);
    } catch {
      setMe(null);
    }
  }, []);

  useEffect(() => {
    setPrefs(getLocalPrefs());
    loadSettings();
  }, [loadSettings]);

  const handleSaveInstitution = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setSavedNotice(null);
    try {
      const updated = await apiFetch<InstitutionProfile>("/api/institution", {
        method: "PUT",
        body: JSON.stringify({
          access_mode: accessMode,
          institution_name: instName.trim() || null,
          ezproxy_template: ezproxyTpl.trim() || null,
          vpn_portal_url: vpnUrl.trim() || null,
          carsi_idp_hint: carsiHint.trim() || null,
          zotero_enabled: zoteroEnabled,
        }),
      });
      setInstWarnings(updated.warnings || []);
      setSavedNotice("机构访问配置已保存。");
    } catch (err) {
      setError(err instanceof Error ? err.message : "保存机构访问失败");
    }
  };

  const handleTestResolve = async () => {
    setError(null);
    try {
      const res = await apiFetch<InstitutionResolveResponse>(
        "/api/institution/resolve",
        {
          method: "POST",
          body: JSON.stringify({ target_url: testUrl }),
        }
      );
      setResolvePreview(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "链接测试失败");
    }
  };

  const handleSaveLocalPrefs = (e: React.FormEvent) => {
    e.preventDefault();
    saveLocalPrefs(prefs);
    setSavedNotice("本地 AI 与隐私默认配置已保存至浏览器。");
  };

  const handleAuthSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setSavedNotice(null);
    try {
      const endpoint =
        authTab === "register" ? "/api/auth/register" : "/api/auth/login";
      const payload =
        authTab === "register"
          ? {
              email,
              password,
              display_name: displayName || "Researcher",
              workspace_name: newWsName || "My PlantLab",
            }
          : { email, password };
      const res = await apiFetch<AuthTokenResponse>(endpoint, {
        method: "POST",
        body: JSON.stringify(payload),
      });
      setStoredToken(res.access_token);
      setStoredWorkspaceId(res.workspace.id);
      setEmail("");
      setPassword("");
      setSavedNotice("已登录并切换工作区。");
      await loadSettings();
    } catch (err) {
      setError(err instanceof Error ? err.message : "认证失败");
    }
  };

  const handleCreateWorkspace = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newWsName.trim()) return;
    try {
      const ws = await apiFetch<{ id: string }>("/api/auth/workspaces", {
        method: "POST",
        body: JSON.stringify({ name: newWsName.trim() }),
      });
      setStoredWorkspaceId(ws.id);
      setNewWsName("");
      await loadSettings();
    } catch (err) {
      setError(err instanceof Error ? err.message : "创建工作区失败");
    }
  };

  const handleLogout = () => {
    setStoredToken(null);
    setStoredWorkspaceId(null);
    setMe(null);
    loadSettings();
  };

  const hasToken = typeof window !== "undefined" && Boolean(getStoredToken());

  return (
    <div className="max-w-[880px] mx-auto px-6 py-6 space-y-8">
      <header className="flex items-center justify-between border-b border-zinc-200 pb-4">
        <h1 className="text-[20px] font-semibold text-zinc-950">设置</h1>
        {health && (
          <span className="text-[12px] text-zinc-500">
            AUTH_MODE: {health.auth_mode} · 服务端 AI: {health.ai_mode}
          </span>
        )}
      </header>

      {error && (
        <div className="p-4 border border-zinc-950 rounded text-[14px] text-zinc-950 bg-zinc-50">
          {error}
        </div>
      )}

      {savedNotice && (
        <div className="p-4 border border-accent rounded flex items-center gap-2 text-[14px] text-accent bg-accent-subtle">
          <Check size={16} />
          <span>{savedNotice}</span>
        </div>
      )}

      {/* 1. Institutional Access */}
      <section className="space-y-4 border-b border-zinc-200 pb-8">
        <div className="flex items-center gap-2 text-[16px] font-medium text-zinc-950">
          <Building2 size={16} className="text-accent" />
          <span>高校机构访问引导</span>
        </div>

        <div className="flex items-center gap-2 text-[12px] text-zinc-500">
          <ShieldCheck size={14} className="text-accent shrink-0" />
          <span>
            PlantLab 不绕过付费墙，也不收集或保存任何高校账号与密码，仅生成安全的合规跳转链接。
          </span>
        </div>

        <form onSubmit={handleSaveInstitution} className="space-y-4">
          <div className="flex flex-wrap gap-2">
            {ACCESS_MODES.map((m) => (
              <button
                key={m.value}
                type="button"
                onClick={() => setAccessMode(m.value)}
                className={`px-4 py-2 rounded border text-[12px] font-medium transition-colors ${
                  accessMode === m.value
                    ? "border-accent bg-accent-subtle text-accent"
                    : "border-zinc-200 text-zinc-700 hover:bg-zinc-50"
                }`}
              >
                {m.label}
              </button>
            ))}
          </div>

          {accessMode === "carsi" && (
            <div className="p-4 border border-zinc-950 rounded flex items-start gap-2 text-[12px] text-zinc-950 bg-zinc-50">
              <AlertTriangle size={16} className="shrink-0" />
              <span>
                使用 CARSI（Shibboleth 联合认证）时请关闭校园 VPN 与 EZproxy，避免双重代理导致身份验证失败或触发出版商风控。
              </span>
            </div>
          )}

          {instWarnings.length > 0 && accessMode !== "carsi" && (
            <div className="p-4 border border-zinc-200 rounded space-y-2 text-[12px] text-zinc-700">
              {instWarnings.map((w, i) => (
                <div key={i}>{w}</div>
              ))}
            </div>
          )}

          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            <input
              value={instName}
              onChange={(e) => setInstName(e.target.value)}
              placeholder="高校 / 研究所名称"
              className="px-2 py-2 rounded border border-zinc-200 text-[14px]"
            />

            {accessMode === "carsi" && (
              <input
                value={carsiHint}
                onChange={(e) => setCarsiHint(e.target.value)}
                placeholder="CARSI 机构英文/中文检索名"
                className="px-2 py-2 rounded border border-zinc-200 text-[14px]"
              />
            )}

            {accessMode === "ezproxy" && (
              <input
                value={ezproxyTpl}
                onChange={(e) => setEzproxyTpl(e.target.value)}
                placeholder="https://ezproxy.univ.edu/login?url={url}"
                className="px-2 py-2 rounded border border-zinc-200 text-[14px] font-mono"
              />
            )}

            {accessMode === "vpn" && (
              <input
                value={vpnUrl}
                onChange={(e) => setVpnUrl(e.target.value)}
                placeholder="https://vpn.univ.edu"
                className="px-2 py-2 rounded border border-zinc-200 text-[14px] font-mono"
              />
            )}
          </div>

          <label className="flex items-center gap-2 text-[14px] text-zinc-700 cursor-pointer">
            <input
              type="checkbox"
              checked={zoteroEnabled}
              onChange={(e) => setZoteroEnabled(e.target.checked)}
              className="accent-accent"
            />
            <span>启用 Zotero Connector 保存提示</span>
          </label>

          <div className="flex items-center gap-2">
            <button
              type="submit"
              className="px-4 py-2 rounded bg-accent text-white text-[14px] font-medium hover:bg-accent-hover"
            >
              保存机构配置
            </button>
          </div>
        </form>

        {/* Safe URL Test Preview */}
        <div className="pt-4 border-t border-zinc-200 space-y-2">
          <div className="flex gap-2">
            <input
              value={testUrl}
              onChange={(e) => setTestUrl(e.target.value)}
              className="flex-1 px-2 py-2 rounded border border-zinc-200 text-[12px] font-mono"
            />
            <button
              type="button"
              onClick={handleTestResolve}
              className="px-4 py-2 rounded border border-zinc-200 text-[12px] text-zinc-950 hover:bg-zinc-50"
            >
              测试链接解析
            </button>
          </div>
          {resolvePreview && (
            <div className="text-[12px] text-zinc-700 space-y-2 pt-2">
              <div className="font-mono break-all text-accent">
                {resolvePreview.resolved_url}
              </div>
              <div>{resolvePreview.guidance}</div>
            </div>
          )}
        </div>
      </section>

      {/* 2. BYOK / Ollama & Privacy */}
      <section className="space-y-4 border-b border-zinc-200 pb-8">
        <div className="flex items-center gap-2 text-[16px] font-medium text-zinc-950">
          <Cpu size={16} className="text-accent" />
          <span>AI 引擎与隐私默认</span>
        </div>

        <form onSubmit={handleSaveLocalPrefs} className="space-y-4">
          <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
            <input
              value={prefs.llmBaseUrl}
              onChange={(e) => setPrefs({ ...prefs, llmBaseUrl: e.target.value })}
              placeholder="BYOK Base URL (OpenAI 兼容)"
              className="px-2 py-2 rounded border border-zinc-200 text-[14px]"
            />
            <input
              type="password"
              value={prefs.llmApiKey}
              onChange={(e) => setPrefs({ ...prefs, llmApiKey: e.target.value })}
              placeholder="BYOK API Key（留空则无 Key 回退）"
              className="px-2 py-2 rounded border border-zinc-200 text-[14px]"
            />
            <input
              value={prefs.llmModel}
              onChange={(e) => setPrefs({ ...prefs, llmModel: e.target.value })}
              placeholder="模型名 (如 gpt-4o-mini)"
              className="px-2 py-2 rounded border border-zinc-200 text-[14px]"
            />
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            <input
              value={prefs.visionBaseUrl}
              onChange={(e) =>
                setPrefs({ ...prefs, visionBaseUrl: e.target.value })
              }
              placeholder="Vision OCR Base URL（留空复用 BYOK Base URL）"
              className="px-2 py-2 rounded border border-zinc-200 text-[14px]"
            />
            <input
              value={prefs.visionModel}
              onChange={(e) =>
                setPrefs({ ...prefs, visionModel: e.target.value })
              }
              placeholder="Vision 模型 (如 qwen2.5-vl / gpt-4o-mini)"
              className="px-2 py-2 rounded border border-zinc-200 text-[14px]"
            />
          </div>

          <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
            <input
              value={prefs.ollamaBaseUrl}
              onChange={(e) =>
                setPrefs({ ...prefs, ollamaBaseUrl: e.target.value })
              }
              placeholder="本地 Ollama 地址 (如 http://localhost:11434)"
              className="px-2 py-2 rounded border border-zinc-200 text-[14px]"
            />
            <input
              value={prefs.ollamaModel}
              onChange={(e) => setPrefs({ ...prefs, ollamaModel: e.target.value })}
              placeholder="Ollama 文本模型 (如 qwen2.5:7b)"
              className="px-2 py-2 rounded border border-zinc-200 text-[14px]"
            />
            <input
              value={prefs.ollamaVisionModel}
              onChange={(e) =>
                setPrefs({ ...prefs, ollamaVisionModel: e.target.value })
              }
              placeholder="Ollama 视觉模型 (如 qwen2.5vl)"
              className="px-2 py-2 rounded border border-zinc-200 text-[14px]"
            />
          </div>

          <label className="flex items-center gap-2 text-[14px] text-zinc-700 cursor-pointer">
            <input
              type="checkbox"
              checked={prefs.retainPdfDefault}
              onChange={(e) =>
                setPrefs({ ...prefs, retainPdfDefault: e.target.checked })
              }
              className="accent-accent"
            />
            <span>默认在私有工作区保留上传的非 OA PDF 原文（建议保持关闭）</span>
          </label>

          <button
            type="submit"
            className="px-4 py-2 rounded bg-accent text-white text-[14px] font-medium hover:bg-accent-hover"
          >
            保存本地偏好
          </button>
        </form>
      </section>

      {/* 3. Zotero Local Bridge & Browser Clipper */}
      <section className="border-b border-zinc-200 pb-8">
        <IntegrationsPanel />
      </section>

      {/* 4. Account & Workspace */}
      <section className="space-y-4">
        <div className="flex items-center gap-2 text-[16px] font-medium text-zinc-950">
          <Users size={16} className="text-accent" />
          <span>账号与工作区</span>
        </div>

        {me && (
          <div className="space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-4 py-2 border-b border-zinc-200">
              <div className="space-y-2">
                <div className="text-[14px] font-medium text-zinc-950">
                  {me.user.display_name} ({me.user.email})
                </div>
                <div className="text-[12px] text-zinc-500">
                  当前工作区: {me.workspace.name}
                </div>
              </div>
              {hasToken && (
                <button
                  type="button"
                  onClick={handleLogout}
                  className="inline-flex items-center gap-2 px-4 py-2 rounded border border-zinc-200 text-[12px] text-zinc-700 hover:bg-zinc-50"
                >
                  <LogOut size={14} />
                  <span>退出登录</span>
                </button>
              )}
            </div>

            <div className="flex flex-wrap items-center gap-2">
              {me.workspaces.map((ws) => (
                <button
                  key={ws.id}
                  type="button"
                  onClick={() => {
                    setStoredWorkspaceId(ws.id);
                    loadSettings();
                  }}
                  className={`px-4 py-2 rounded border text-[12px] ${
                    ws.id === me.workspace.id
                      ? "border-accent bg-accent-subtle text-accent font-medium"
                      : "border-zinc-200 text-zinc-700 hover:bg-zinc-50"
                  }`}
                >
                  {ws.name}
                </button>
              ))}
            </div>

            <form onSubmit={handleCreateWorkspace} className="flex gap-2">
              <input
                value={newWsName}
                onChange={(e) => setNewWsName(e.target.value)}
                placeholder="新建工作区名称"
                className="flex-1 px-2 py-2 rounded border border-zinc-200 text-[14px]"
              />
              <button
                type="submit"
                className="px-4 py-2 rounded border border-zinc-200 text-[14px] text-zinc-950 hover:bg-zinc-50"
              >
                新建工作区
              </button>
            </form>
          </div>
        )}

        {(health?.auth_mode === "multi" || !me) && (
          <div className="space-y-4 pt-4 border-t border-zinc-200">
            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={() => setAuthTab("login")}
                className={`px-4 py-2 rounded border text-[12px] ${
                  authTab === "login"
                    ? "border-accent bg-accent-subtle text-accent font-medium"
                    : "border-zinc-200 text-zinc-700"
                }`}
              >
                登录
              </button>
              <button
                type="button"
                onClick={() => setAuthTab("register")}
                className={`px-4 py-2 rounded border text-[12px] ${
                  authTab === "register"
                    ? "border-accent bg-accent-subtle text-accent font-medium"
                    : "border-zinc-200 text-zinc-700"
                }`}
              >
                注册新账号
              </button>
            </div>

            <form onSubmit={handleAuthSubmit} className="grid grid-cols-1 md:grid-cols-2 gap-4">
              <input
                type="email"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="邮箱"
                required
                className="px-2 py-2 rounded border border-zinc-200 text-[14px]"
              />
              <input
                type="password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder="密码（至少 6 位）"
                required
                className="px-2 py-2 rounded border border-zinc-200 text-[14px]"
              />
              {authTab === "register" && (
                <>
                  <input
                    value={displayName}
                    onChange={(e) => setDisplayName(e.target.value)}
                    placeholder="姓名 / 昵称"
                    className="px-2 py-2 rounded border border-zinc-200 text-[14px]"
                  />
                  <input
                    value={newWsName}
                    onChange={(e) => setNewWsName(e.target.value)}
                    placeholder="初始工作区名称"
                    className="px-2 py-2 rounded border border-zinc-200 text-[14px]"
                  />
                </>
              )}
              <button
                type="submit"
                className="md:col-span-2 inline-flex items-center justify-center gap-2 px-4 py-2 rounded bg-accent text-white text-[14px] font-medium hover:bg-accent-hover"
              >
                <KeyRound size={16} />
                <span>{authTab === "register" ? "注册并进入工作区" : "登录"}</span>
              </button>
            </form>
          </div>
        )}
      </section>
    </div>
  );
}
