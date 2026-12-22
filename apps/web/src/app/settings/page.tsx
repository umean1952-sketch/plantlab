"use client";

import { useCallback, useEffect, useState } from "react";
import { AlertTriangle, KeyRound, LogOut } from "lucide-react";
import { IntegrationsPanel } from "@/components/IntegrationsPanel";
import { NoticeBanner, ToggleSwitch, TopBar } from "@/components/ui";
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
  { value: "none", label: "直链" },
  { value: "carsi", label: "CARSI" },
  { value: "ezproxy", label: "EZproxy" },
  { value: "vpn", label: "VPN" },
  { value: "zotero", label: "Zotero" },
];

export default function SettingsPage() {
  const [health, setHealth] = useState<HealthInfo | null>(null);
  const [me, setMe] = useState<AuthMeResponse | null>(null);

  const [accessMode, setAccessMode] = useState<AccessMode>("none");
  const [instName, setInstName] = useState("");
  const [ezproxyTpl, setEzproxyTpl] = useState("");
  const [vpnUrl, setVpnUrl] = useState("");
  const [carsiHint, setCarsiHint] = useState("");
  const [zoteroEnabled, setZoteroEnabled] = useState(false);
  const [instWarnings, setInstWarnings] = useState<string[]>([]);
  const [testUrl, setTestUrl] = useState(
    "https://doi.org/10.1093/plcell/koaf001"
  );
  const [resolvePreview, setResolvePreview] =
    useState<InstitutionResolveResponse | null>(null);

  const [prefs, setPrefs] = useState<LocalClientPrefs>(getLocalPrefs);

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
      setSavedNotice("机构访问配置已保存");
    } catch (err) {
      setError(err instanceof Error ? err.message : "保存失败");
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
      setError(err instanceof Error ? err.message : "测试失败");
    }
  };

  const handleSaveLocalPrefs = (e: React.FormEvent) => {
    e.preventDefault();
    saveLocalPrefs(prefs);
    setSavedNotice("本地偏好已保存");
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
      setSavedNotice("已登录工作区");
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
    <div className="flex flex-col min-h-screen">
      <TopBar
        title="设置"
        actions={
          health ? (
            <span className="inline-flex items-center gap-2 text-[12px] text-[#737373]">
              <span className="h-2 w-2 rounded-full bg-accent" />
              <span>
                {health.auth_mode === "multi" ? "多用户模式" : "单机模式"}
              </span>
            </span>
          ) : null
        }
      />

      <div className="max-w-[680px] w-full mx-auto px-8 py-8 space-y-12">
        {error && (
          <NoticeBanner
            tone="error"
            message={error}
            onDismiss={() => setError(null)}
          />
        )}
        {savedNotice && (
          <NoticeBanner
            tone="success"
            message={savedNotice}
            onDismiss={() => setSavedNotice(null)}
          />
        )}

        {/* 1. Institutional Access */}
        <section>
          <div className="pb-4 border-b border-[#EFEFEF] flex items-center justify-between">
            <h2 className="text-[16px] font-semibold text-[#0A0A0A]">
              机构访问
            </h2>
          </div>

          <form onSubmit={handleSaveInstitution}>
            <div className="grid grid-cols-1 sm:grid-cols-[200px_1fr] items-start sm:items-center gap-4 py-4 border-b border-[#EFEFEF]">
              <span className="text-[14px] text-[#171717]">访问方式</span>
              <div className="flex flex-wrap gap-2">
                {ACCESS_MODES.map((m) => {
                  const active = accessMode === m.value;
                  return (
                    <button
                      key={m.value}
                      type="button"
                      onClick={() => setAccessMode(m.value)}
                      className={`h-8 px-2 rounded-md border text-[12px] font-medium transition-colors duration-150 ${
                        active
                          ? "border-accent bg-accent-subtle text-accent"
                          : "border-[#E5E5E5] bg-white text-[#525252] hover:border-[#D4D4D4] hover:text-[#0A0A0A]"
                      }`}
                    >
                      {m.label}
                    </button>
                  );
                })}
              </div>
            </div>

            {accessMode === "carsi" && (
              <div className="py-4 border-b border-[#EFEFEF]">
                <div className="border-l-2 border-[#0A0A0A] pl-4 flex items-center gap-2 text-[12px] text-[#171717]">
                  <AlertTriangle size={14} strokeWidth={1.5} className="shrink-0" />
                  <span>启用 CARSI 时请关闭校园 VPN 与 EZproxy，避免双重代理冲突。</span>
                </div>
              </div>
            )}

            {instWarnings.length > 0 && accessMode !== "carsi" && (
              <div className="py-4 border-b border-[#EFEFEF] space-y-2 text-[12px] text-[#525252]">
                {instWarnings.map((w, i) => (
                  <div key={i} className="border-l-2 border-[#A3A3A3] pl-4">
                    {w}
                  </div>
                ))}
              </div>
            )}

            <div className="grid grid-cols-1 sm:grid-cols-[200px_1fr] items-center gap-4 py-4 border-b border-[#EFEFEF]">
              <label className="text-[14px] text-[#171717]">高校 / 机构</label>
              <input
                value={instName}
                onChange={(e) => setInstName(e.target.value)}
                placeholder="例如：中国农业大学"
                className="control-input"
              />
            </div>

            {accessMode === "carsi" && (
              <div className="grid grid-cols-1 sm:grid-cols-[200px_1fr] items-center gap-4 py-4 border-b border-[#EFEFEF]">
                <label className="text-[14px] text-[#171717]">CARSI 机构名</label>
                <input
                  value={carsiHint}
                  onChange={(e) => setCarsiHint(e.target.value)}
                  placeholder="CARSI 检索名"
                  className="control-input"
                />
              </div>
            )}

            {accessMode === "ezproxy" && (
              <div className="grid grid-cols-1 sm:grid-cols-[200px_1fr] items-center gap-4 py-4 border-b border-[#EFEFEF]">
                <label className="text-[14px] text-[#171717]">EZproxy 模板</label>
                <input
                  value={ezproxyTpl}
                  onChange={(e) => setEzproxyTpl(e.target.value)}
                  placeholder="https://ezproxy.univ.edu/login?url={url}"
                  className="control-input font-mono text-[12px]"
                />
              </div>
            )}

            {accessMode === "vpn" && (
              <div className="grid grid-cols-1 sm:grid-cols-[200px_1fr] items-center gap-4 py-4 border-b border-[#EFEFEF]">
                <label className="text-[14px] text-[#171717]">VPN 入口</label>
                <input
                  value={vpnUrl}
                  onChange={(e) => setVpnUrl(e.target.value)}
                  placeholder="https://vpn.univ.edu"
                  className="control-input font-mono text-[12px]"
                />
              </div>
            )}

            <div className="grid grid-cols-1 sm:grid-cols-[200px_1fr] items-center gap-4 py-4 border-b border-[#EFEFEF]">
              <span className="text-[14px] text-[#171717]">Zotero Connector</span>
              <ToggleSwitch
                checked={zoteroEnabled}
                onChange={setZoteroEnabled}
                label="启用保存提示"
              />
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-[200px_1fr] items-start gap-4 py-4 border-b border-[#EFEFEF]">
              <label className="text-[14px] text-[#171717] pt-0">链接解析测试</label>
              <div className="space-y-2">
                <div className="flex items-center gap-2">
                  <input
                    value={testUrl}
                    onChange={(e) => setTestUrl(e.target.value)}
                    className="control-input flex-1 font-mono text-[12px]"
                  />
                  <button
                    type="button"
                    onClick={handleTestResolve}
                    className="btn-secondary shrink-0"
                  >
                    测试
                  </button>
                </div>
                {resolvePreview && (
                  <div className="pt-2 space-y-2 text-[12px]">
                    <div className="font-mono break-all text-accent">
                      {resolvePreview.resolved_url}
                    </div>
                    <div className="text-[#737373]">{resolvePreview.guidance}</div>
                  </div>
                )}
              </div>
            </div>

            <div className="pt-4 flex justify-end">
              <button type="submit" className="btn-primary">
                保存机构配置
              </button>
            </div>
          </form>
        </section>

        {/* 2. AI Engine & Privacy */}
        <section>
          <div className="pb-4 border-b border-[#EFEFEF]">
            <h2 className="text-[16px] font-semibold text-[#0A0A0A]">
              AI 引擎与隐私
            </h2>
          </div>

          <form onSubmit={handleSaveLocalPrefs}>
            <div className="grid grid-cols-1 sm:grid-cols-[200px_1fr] items-center gap-4 py-4 border-b border-[#EFEFEF]">
              <label className="text-[14px] text-[#171717]">BYOK Base URL</label>
              <input
                value={prefs.llmBaseUrl}
                onChange={(e) =>
                  setPrefs({ ...prefs, llmBaseUrl: e.target.value })
                }
                placeholder="https://api.openai.com/v1"
                className="control-input font-mono text-[12px]"
              />
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-[200px_1fr] items-center gap-4 py-4 border-b border-[#EFEFEF]">
              <label className="text-[14px] text-[#171717]">API Key</label>
              <input
                type="password"
                value={prefs.llmApiKey}
                onChange={(e) =>
                  setPrefs({ ...prefs, llmApiKey: e.target.value })
                }
                placeholder="sk-..."
                className="control-input font-mono text-[12px]"
              />
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-[200px_1fr] items-center gap-4 py-4 border-b border-[#EFEFEF]">
              <label className="text-[14px] text-[#171717]">文本模型</label>
              <input
                value={prefs.llmModel}
                onChange={(e) =>
                  setPrefs({ ...prefs, llmModel: e.target.value })
                }
                placeholder="gpt-4o-mini"
                className="control-input font-mono text-[12px]"
              />
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-[200px_1fr] items-center gap-4 py-4 border-b border-[#EFEFEF]">
              <label className="text-[14px] text-[#171717]">视觉 Base URL</label>
              <input
                value={prefs.visionBaseUrl}
                onChange={(e) =>
                  setPrefs({ ...prefs, visionBaseUrl: e.target.value })
                }
                placeholder="留空复用 BYOK Base URL"
                className="control-input font-mono text-[12px]"
              />
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-[200px_1fr] items-center gap-4 py-4 border-b border-[#EFEFEF]">
              <label className="text-[14px] text-[#171717]">视觉模型</label>
              <input
                value={prefs.visionModel}
                onChange={(e) =>
                  setPrefs({ ...prefs, visionModel: e.target.value })
                }
                placeholder="qwen2.5-vl"
                className="control-input font-mono text-[12px]"
              />
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-[200px_1fr] items-center gap-4 py-4 border-b border-[#EFEFEF]">
              <label className="text-[14px] text-[#171717]">Ollama 地址</label>
              <input
                value={prefs.ollamaBaseUrl}
                onChange={(e) =>
                  setPrefs({ ...prefs, ollamaBaseUrl: e.target.value })
                }
                placeholder="http://localhost:11434"
                className="control-input font-mono text-[12px]"
              />
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-[200px_1fr] items-center gap-4 py-4 border-b border-[#EFEFEF]">
              <label className="text-[14px] text-[#171717]">Ollama 模型</label>
              <div className="grid grid-cols-2 gap-2">
                <input
                  value={prefs.ollamaModel}
                  onChange={(e) =>
                    setPrefs({ ...prefs, ollamaModel: e.target.value })
                  }
                  placeholder="qwen2.5:7b"
                  aria-label="Ollama 文本模型"
                  className="control-input font-mono text-[12px]"
                />
                <input
                  value={prefs.ollamaVisionModel}
                  onChange={(e) =>
                    setPrefs({ ...prefs, ollamaVisionModel: e.target.value })
                  }
                  placeholder="qwen2.5vl"
                  aria-label="Ollama 视觉模型"
                  className="control-input font-mono text-[12px]"
                />
              </div>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-[200px_1fr] items-center gap-4 py-4 border-b border-[#EFEFEF]">
              <span className="text-[14px] text-[#171717]">PDF 留存</span>
              <ToggleSwitch
                checked={prefs.retainPdfDefault}
                onChange={(checked) =>
                  setPrefs({ ...prefs, retainPdfDefault: checked })
                }
                label="默认在工作区保留原文"
              />
            </div>

            <div className="pt-4 flex justify-end">
              <button type="submit" className="btn-dark">
                保存偏好
              </button>
            </div>
          </form>
        </section>

        {/* 3. Zotero & Clipper */}
        <section>
          <IntegrationsPanel />
        </section>

        {/* 4. Account & Workspace */}
        <section>
          <div className="pb-4 border-b border-[#EFEFEF]">
            <h2 className="text-[16px] font-semibold text-[#0A0A0A]">
              账号与工作区
            </h2>
          </div>

          {me && (
            <>
              <div className="grid grid-cols-1 sm:grid-cols-[200px_1fr] items-center gap-4 py-4 border-b border-[#EFEFEF]">
                <span className="text-[14px] text-[#171717]">当前账号</span>
                <div className="flex items-center justify-between gap-4">
                  <div className="min-w-0">
                    <div className="text-[14px] font-medium text-[#0A0A0A] truncate">
                      {me.user.display_name}
                    </div>
                    <div className="text-[12px] text-[#737373] truncate">
                      {me.user.email}
                    </div>
                  </div>
                  {hasToken && (
                    <button
                      type="button"
                      onClick={handleLogout}
                      className="btn-secondary shrink-0"
                    >
                      <LogOut size={14} strokeWidth={1.5} />
                      <span>退出</span>
                    </button>
                  )}
                </div>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-[200px_1fr] items-center gap-4 py-4 border-b border-[#EFEFEF]">
                <span className="text-[14px] text-[#171717]">工作区</span>
                <div className="flex flex-wrap gap-2">
                  {me.workspaces.map((ws) => (
                    <button
                      key={ws.id}
                      type="button"
                      onClick={() => {
                        setStoredWorkspaceId(ws.id);
                        loadSettings();
                      }}
                      className={`h-8 px-2 rounded-md border text-[12px] transition-colors duration-150 ${
                        ws.id === me.workspace.id
                          ? "border-accent bg-accent-subtle text-accent font-medium"
                          : "border-[#E5E5E5] bg-white text-[#525252] hover:border-[#D4D4D4] hover:text-[#0A0A0A]"
                      }`}
                    >
                      {ws.name}
                    </button>
                  ))}
                </div>
              </div>

              <form
                onSubmit={handleCreateWorkspace}
                className="grid grid-cols-1 sm:grid-cols-[200px_1fr] items-center gap-4 py-4 border-b border-[#EFEFEF]"
              >
                <label className="text-[14px] text-[#171717]">新建工作区</label>
                <div className="flex items-center gap-2">
                  <input
                    value={newWsName}
                    onChange={(e) => setNewWsName(e.target.value)}
                    placeholder="工作区名称"
                    className="control-input flex-1"
                  />
                  <button type="submit" className="btn-secondary shrink-0">
                    创建
                  </button>
                </div>
              </form>
            </>
          )}

          {(health?.auth_mode === "multi" || !me) && (
            <div className="pt-6 space-y-4">
              <div className="flex items-center gap-4 border-b border-[#EFEFEF]">
                <button
                  type="button"
                  onClick={() => setAuthTab("login")}
                  className={`pb-2 text-[14px] border-b-2 -mb-px transition-colors duration-150 ${
                    authTab === "login"
                      ? "border-accent text-[#0A0A0A] font-medium"
                      : "border-transparent text-[#737373] hover:text-[#171717]"
                  }`}
                >
                  登录
                </button>
                <button
                  type="button"
                  onClick={() => setAuthTab("register")}
                  className={`pb-2 text-[14px] border-b-2 -mb-px transition-colors duration-150 ${
                    authTab === "register"
                      ? "border-accent text-[#0A0A0A] font-medium"
                      : "border-transparent text-[#737373] hover:text-[#171717]"
                  }`}
                >
                  注册
                </button>
              </div>

              <form
                onSubmit={handleAuthSubmit}
                className="grid grid-cols-1 md:grid-cols-2 gap-4"
              >
                <input
                  type="email"
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  placeholder="邮箱"
                  required
                  className="control-input"
                />
                <input
                  type="password"
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder="密码（至少 6 位）"
                  required
                  className="control-input"
                />
                {authTab === "register" && (
                  <>
                    <input
                      value={displayName}
                      onChange={(e) => setDisplayName(e.target.value)}
                      placeholder="姓名"
                      className="control-input"
                    />
                    <input
                      value={newWsName}
                      onChange={(e) => setNewWsName(e.target.value)}
                      placeholder="初始工作区"
                      className="control-input"
                    />
                  </>
                )}
                <div className="md:col-span-2 flex justify-end">
                  <button type="submit" className="btn-primary">
                    <KeyRound size={14} strokeWidth={1.5} />
                    <span>{authTab === "register" ? "注册" : "登录"}</span>
                  </button>
                </div>
              </form>
            </div>
          )}
        </section>
      </div>
    </div>
  );
}
