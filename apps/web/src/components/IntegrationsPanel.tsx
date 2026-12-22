"use client";

import { useCallback, useEffect, useState } from "react";
import {
  BookOpen,
  Check,
  Copy,
  Download,
  FileText,
  FolderOpen,
  Puzzle,
  RefreshCw,
  ShieldCheck,
  Wifi,
  WifiOff,
} from "lucide-react";
import {
  API_BASE_URL,
  apiFetch,
  getLocalPrefs,
  saveLocalPrefs,
  type PaperCard,
  type ZoteroCollection,
  type ZoteroImportResponse,
  type ZoteroItem,
  type ZoteroItemsResponse,
  type ZoteroStatusResponse,
} from "@/lib/api";

interface IntegrationsPanelProps {
  mode?: "full" | "zotero_only";
  onImported?: (card: PaperCard) => void;
}

export function IntegrationsPanel({
  mode = "full",
  onImported,
}: IntegrationsPanelProps) {
  const [zoteroUrl, setZoteroUrl] = useState(
    "http://127.0.0.1:23119/api/users/0"
  );
  const [status, setStatus] = useState<ZoteroStatusResponse | null>(null);
  const [collections, setCollections] = useState<ZoteroCollection[]>([]);
  const [selectedCollection, setSelectedCollection] = useState("");
  const [query, setQuery] = useState("");
  const [items, setItems] = useState<ZoteroItem[]>([]);
  const [loading, setLoading] = useState(false);
  const [importingKey, setImportingKey] = useState<string | null>(null);
  const [includePdf, setIncludePdf] = useState(false);
  const [retainPdf, setRetainPdf] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [copiedEndpoint, setCopiedEndpoint] = useState(false);

  const clipEndpoint = `${API_BASE_URL}/api/integrations/clip`;

  const loadZotero = useCallback(
    async (overrideUrl?: string, collectionKey?: string, searchQ?: string) => {
      setLoading(true);
      setError(null);
      const targetUrl = (overrideUrl ?? zoteroUrl).trim();

      try {
        const statusParams = new URLSearchParams();
        if (targetUrl) statusParams.set("zotero_url", targetUrl);

        const st = await apiFetch<ZoteroStatusResponse>(
          `/api/integrations/zotero/status?${statusParams.toString()}`
        );
        setStatus(st);
        setCollections(st.collections || []);

        if (st.reachable) {
          const itemParams = new URLSearchParams();
          if (targetUrl) itemParams.set("zotero_url", targetUrl);
          if (collectionKey) itemParams.set("collection_key", collectionKey);
          if (searchQ && searchQ.trim()) itemParams.set("q", searchQ.trim());
          itemParams.set("limit", "25");

          const listRes = await apiFetch<ZoteroItemsResponse>(
            `/api/integrations/zotero/items?${itemParams.toString()}`
          );
          setItems(listRes.items || []);
        } else {
          setItems([]);
        }
      } catch (err) {
        setError(err instanceof Error ? err.message : "检测 Zotero 本地服务失败");
        setStatus(null);
        setItems([]);
      } finally {
        setLoading(false);
      }
    },
    [zoteroUrl]
  );

  useEffect(() => {
    const prefs = getLocalPrefs();
    const initialUrl =
      prefs.zoteroLocalApiUrl || "http://127.0.0.1:23119/api/users/0";
    setZoteroUrl(initialUrl);
    setRetainPdf(prefs.retainPdfDefault);
    loadZotero(initialUrl, "", "");
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const handleRefresh = () => {
    const prefs = getLocalPrefs();
    saveLocalPrefs({ ...prefs, zoteroLocalApiUrl: zoteroUrl.trim() });
    loadZotero(zoteroUrl, selectedCollection, query);
  };

  const handleImport = async (item: ZoteroItem) => {
    setImportingKey(item.key);
    setError(null);
    setNotice(null);
    const prefs = getLocalPrefs();

    try {
      const firstPdf = item.pdf_attachments[0];
      const res = await apiFetch<ZoteroImportResponse>(
        "/api/integrations/zotero/import",
        {
          method: "POST",
          body: JSON.stringify({
            item_key: item.key,
            attachment_key: includePdf && firstPdf ? firstPdf.key : null,
            include_pdf: includePdf && Boolean(firstPdf),
            retain_pdf: includePdf && Boolean(firstPdf) ? retainPdf : false,
            zotero_url: zoteroUrl.trim() || null,
            llm_base_url: prefs.llmBaseUrl || null,
            llm_api_key: prefs.llmApiKey || null,
            llm_model: prefs.llmModel || null,
            ollama_base_url: prefs.ollamaBaseUrl || null,
            ollama_model: prefs.ollamaModel || null,
            vision_base_url: prefs.visionBaseUrl || null,
            vision_model: prefs.visionModel || null,
            ollama_vision_model: prefs.ollamaVisionModel || null,
          }),
        }
      );

      setNotice(
        `已导入「${res.card.title}」到精读卡${
          res.used_local_pdf ? "（含本地 PDF 内存解析）" : "（元数据解析）"
        }。`
      );
      if (onImported) onImported(res.card);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Zotero 导入失败");
    } finally {
      setImportingKey(null);
    }
  };

  const handleCopyEndpoint = async () => {
    try {
      await navigator.clipboard.writeText(clipEndpoint);
      setCopiedEndpoint(true);
      setTimeout(() => setCopiedEndpoint(false), 1800);
    } catch {
      setError("复制失败，请手动选中复制接口地址。");
    }
  };

  return (
    <div className="space-y-8">
      {/* Zotero Local API Bridge */}
      <section className="space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2 text-[16px] font-medium text-zinc-950">
            <BookOpen size={16} className="text-accent" />
            <span>Zotero 本地 API 桥接</span>
          </div>

          {status && (
            <span
              className={`inline-flex items-center gap-2 px-2 py-0 leading-6 rounded border text-[12px] font-medium ${
                status.reachable
                  ? "border-accent bg-accent-subtle text-accent"
                  : "border-zinc-200 text-zinc-700"
              }`}
            >
              {status.reachable ? <Wifi size={12} /> : <WifiOff size={12} />}
              <span>{status.reachable ? "已连接本地 Zotero" : "未连接 (zotero_unreachable)"}</span>
            </span>
          )}
        </div>

        <div className="flex flex-wrap gap-2">
          <input
            value={zoteroUrl}
            onChange={(e) => setZoteroUrl(e.target.value)}
            placeholder="http://127.0.0.1:23119/api/users/0"
            className="flex-1 min-w-[240px] px-2 py-2 rounded border border-zinc-200 text-[12px] font-mono focus:outline-none focus:border-accent"
          />
          <button
            type="button"
            onClick={handleRefresh}
            disabled={loading}
            className="inline-flex items-center gap-2 px-4 py-2 rounded border border-zinc-200 text-[12px] text-zinc-950 hover:bg-zinc-50 disabled:opacity-40"
          >
            <RefreshCw size={14} className={loading ? "animate-spin" : ""} />
            <span>{loading ? "检测中..." : "刷新连接"}</span>
          </button>
        </div>

        {error && (
          <div className="p-4 border border-zinc-950 rounded text-[12px] text-zinc-950 bg-zinc-50">
            {error}
          </div>
        )}

        {notice && (
          <div className="p-4 border border-accent rounded flex items-center gap-2 text-[12px] text-accent bg-accent-subtle">
            <Check size={14} />
            <span>{notice}</span>
          </div>
        )}

        {status && !status.reachable && (
          <div className="p-4 border border-zinc-200 rounded space-y-2 text-[12px] text-zinc-700">
            <div className="font-medium text-zinc-950">Zotero 桌面端未开启或未启用本地 API</div>
            <p>{status.setup_note}</p>
          </div>
        )}

        {status?.reachable && (
          <div className="space-y-4">
            <div className="flex flex-wrap items-center gap-2">
              <div className="inline-flex items-center gap-2">
                <FolderOpen size={14} className="text-zinc-500" />
                <select
                  value={selectedCollection}
                  onChange={(e) => {
                    const nextCol = e.target.value;
                    setSelectedCollection(nextCol);
                    loadZotero(zoteroUrl, nextCol, query);
                  }}
                  className="px-2 py-2 rounded border border-zinc-200 text-[12px] bg-white"
                >
                  <option value="">全部文献</option>
                  {collections.map((c) => (
                    <option key={c.key} value={c.key}>
                      {c.name} ({c.num_items})
                    </option>
                  ))}
                </select>
              </div>

              <input
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter") {
                    e.preventDefault();
                    loadZotero(zoteroUrl, selectedCollection, query);
                  }
                }}
                placeholder="搜索 Zotero 标题或关键词"
                className="flex-1 min-w-[180px] px-2 py-2 rounded border border-zinc-200 text-[12px]"
              />
              <button
                type="button"
                onClick={() => loadZotero(zoteroUrl, selectedCollection, query)}
                className="px-4 py-2 rounded border border-zinc-200 text-[12px] text-zinc-950 hover:bg-zinc-50"
              >
                筛选
              </button>
            </div>

            <div className="flex flex-wrap items-center gap-4 text-[12px] text-zinc-700">
              <label className="inline-flex items-center gap-2 cursor-pointer">
                <input
                  type="checkbox"
                  checked={includePdf}
                  onChange={(e) => setIncludePdf(e.target.checked)}
                  className="accent-accent"
                />
                <span>同时读取 Zotero 本地 PDF 附件（仅内存解析）</span>
              </label>

              {includePdf && (
                <label className="inline-flex items-center gap-2 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={retainPdf}
                    onChange={(e) => setRetainPdf(e.target.checked)}
                    className="accent-accent"
                  />
                  <span>私有工作区保留 PDF（默认关闭）</span>
                </label>
              )}
            </div>

            {items.length === 0 ? (
              <div className="py-4 text-[14px] text-zinc-500">
                当前 Zotero 视图下没有可导入条目。
              </div>
            ) : (
              <div className="divide-y divide-zinc-200 border-t border-zinc-200">
                {items.map((item) => (
                  <div
                    key={item.key}
                    className="py-4 flex flex-wrap items-start justify-between gap-4"
                  >
                    <div className="min-w-0 flex-1 space-y-2">
                      <div className="text-[14px] font-medium text-zinc-950">
                        {item.title}
                      </div>
                      <div className="flex flex-wrap items-center gap-4 text-[12px] text-zinc-500">
                        {item.authors.length > 0 && (
                          <span>{item.authors.slice(0, 3).join(", ")}</span>
                        )}
                        {item.venue && <span>{item.venue}</span>}
                        {item.doi && <span className="font-mono">{item.doi}</span>}
                        {item.pdf_attachments.length > 0 && (
                          <span className="inline-flex items-center gap-2 text-accent">
                            <FileText size={12} />
                            <span>{item.pdf_attachments.length} 份本地 PDF</span>
                          </span>
                        )}
                      </div>
                    </div>

                    <button
                      type="button"
                      onClick={() => handleImport(item)}
                      disabled={importingKey === item.key}
                      className="inline-flex items-center gap-2 px-4 py-2 rounded bg-accent text-white text-[12px] font-medium hover:bg-accent-hover disabled:opacity-40 shrink-0"
                    >
                      <Download size={14} />
                      <span>
                        {importingKey === item.key ? "导入中..." : "导入精读卡"}
                      </span>
                    </button>
                  </div>
                ))}
              </div>
            )}
          </div>
        )}
      </section>

      {/* Browser Clipper Extension Setup */}
      {mode === "full" && (
        <section className="space-y-4 border-t border-zinc-200 pt-8">
          <div className="flex items-center gap-2 text-[16px] font-medium text-zinc-950">
            <Puzzle size={16} className="text-accent" />
            <span>浏览器剪藏扩展（PlantLab Clipper）</span>
          </div>

          <div className="flex items-start gap-2 text-[12px] text-zinc-500">
            <ShieldCheck size={14} className="text-accent shrink-0" />
            <span>
              扩展仅读取当前已合法认证标签页的 citation 元数据与手动划选文本；绝不读取 Cookie 或密码，绝不绕过付费墙。
            </span>
          </div>

          <div className="space-y-2">
            <div className="text-[12px] font-medium text-zinc-500">
              Clipper 接收端点
            </div>
            <div className="flex items-center gap-2">
              <input
                readOnly
                value={clipEndpoint}
                className="flex-1 px-2 py-2 rounded border border-zinc-200 bg-zinc-50 text-[12px] font-mono text-zinc-950"
              />
              <button
                type="button"
                onClick={handleCopyEndpoint}
                className="inline-flex items-center gap-2 px-4 py-2 rounded border border-zinc-200 text-[12px] text-zinc-950 hover:bg-zinc-50"
              >
                {copiedEndpoint ? <Check size={14} className="text-accent" /> : <Copy size={14} />}
                <span>{copiedEndpoint ? "已复制" : "复制地址"}</span>
              </button>
            </div>
          </div>

          <div className="text-[12px] text-zinc-700 space-y-2">
            <div>
              安装方式：在 Chrome / Edge 打开 <span className="font-mono">chrome://extensions</span>，开启开发者模式并加载已解压扩展目录 <span className="font-mono">extensions/plantlab-clipper</span>。
            </div>
          </div>
        </section>
      )}
    </div>
  );
}
