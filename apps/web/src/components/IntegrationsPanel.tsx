"use client";

import { useCallback, useEffect, useState } from "react";
import {
  Check,
  Copy,
  Download,
  FileText,
  RefreshCw,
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
import { NoticeBanner, SelectField, ToggleSwitch } from "@/components/ui";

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
        setError(err instanceof Error ? err.message : "检测 Zotero 失败");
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

      setNotice(`已导入「${res.card.title}」`);
      if (onImported) onImported(res.card);
    } catch (err) {
      setError(err instanceof Error ? err.message : "导入失败");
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
      setError("复制失败");
    }
  };

  const connected = Boolean(status?.reachable);

  return (
    <div className="space-y-8">
      <div className="space-y-0">
        {mode === "full" && (
          <div className="flex items-center justify-between pb-4 border-b border-[#EFEFEF]">
            <h2 className="text-[16px] font-semibold text-[#0A0A0A]">
              Zotero 与剪藏
            </h2>
            {status && (
              <span className="inline-flex items-center gap-2 text-[12px] text-[#525252]">
                <span
                  className={`h-2 w-2 rounded-full ${
                    connected ? "bg-accent" : "bg-[#D4D4D4]"
                  }`}
                />
                <span>{connected ? "已连接" : "未连接"}</span>
              </span>
            )}
          </div>
        )}

        {/* Zotero Local API URL Row */}
        <div
          className={
            mode === "full"
              ? "grid grid-cols-1 sm:grid-cols-[200px_1fr] items-center gap-4 py-4 border-b border-[#EFEFEF]"
              : "flex flex-wrap items-center gap-2 pb-4 border-b border-[#EFEFEF]"
          }
        >
          {mode === "full" && (
            <label className="text-[14px] text-[#171717]">Zotero API</label>
          )}
          <div className="flex items-center gap-2 flex-1 min-w-0">
            <input
              value={zoteroUrl}
              onChange={(e) => setZoteroUrl(e.target.value)}
              placeholder="http://127.0.0.1:23119/api/users/0"
              className="control-input flex-1 font-mono text-[12px]"
            />
            <button
              type="button"
              onClick={handleRefresh}
              disabled={loading}
              className="btn-secondary shrink-0"
            >
              <RefreshCw
                size={14}
                strokeWidth={1.5}
                className={loading ? "animate-spin" : ""}
              />
              <span>检测</span>
            </button>
          </div>
        </div>

        {error && (
          <div className="pt-4">
            <NoticeBanner tone="error" message={error} />
          </div>
        )}

        {notice && (
          <div className="pt-4">
            <NoticeBanner tone="success" message={notice} />
          </div>
        )}

        {status && !connected && (
          <div className="py-4 border-b border-[#EFEFEF] flex items-center justify-between gap-4 text-[12px] text-[#737373]">
            <span>请启动 Zotero 桌面端并在设置中开启本地 API。</span>
            <span className="font-mono text-[#A3A3A3] shrink-0">23119</span>
          </div>
        )}

        {connected && (
          <div className="py-4 space-y-4 border-b border-[#EFEFEF]">
            <div className="flex flex-wrap items-center gap-2">
              <SelectField
                value={selectedCollection}
                onChange={(e) => {
                  const nextCol = e.target.value;
                  setSelectedCollection(nextCol);
                  loadZotero(zoteroUrl, nextCol, query);
                }}
                wrapperClassName="w-[176px]"
              >
                <option value="">全部文献</option>
                {collections.map((c) => (
                  <option key={c.key} value={c.key}>
                    {c.name} ({c.num_items})
                  </option>
                ))}
              </SelectField>

              <input
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter") {
                    e.preventDefault();
                    loadZotero(zoteroUrl, selectedCollection, query);
                  }
                }}
                placeholder="搜索标题或关键词"
                className="control-input flex-1 min-w-[160px]"
              />

              <button
                type="button"
                onClick={() => loadZotero(zoteroUrl, selectedCollection, query)}
                className="btn-secondary"
              >
                筛选
              </button>
            </div>

            <div className="flex flex-wrap items-center gap-6">
              <ToggleSwitch
                checked={includePdf}
                onChange={setIncludePdf}
                label="解析本地 PDF 附件"
              />
              {includePdf && (
                <ToggleSwitch
                  checked={retainPdf}
                  onChange={setRetainPdf}
                  label="保留 PDF 原文"
                />
              )}
            </div>

            {items.length === 0 ? (
              <div className="py-4 text-[14px] text-[#737373]">无匹配条目</div>
            ) : (
              <div className="divide-y divide-[#EFEFEF] border-t border-[#EFEFEF]">
                {items.map((item) => (
                  <div
                    key={item.key}
                    className="py-4 flex items-center justify-between gap-4"
                  >
                    <div className="min-w-0 flex-1 space-y-2">
                      <div className="text-[14px] font-medium text-[#0A0A0A] truncate">
                        {item.title}
                      </div>
                      <div className="flex flex-wrap items-center gap-2 text-[12px] text-[#737373]">
                        {item.authors.length > 0 && (
                          <span>{item.authors.slice(0, 2).join(", ")}</span>
                        )}
                        {item.venue && <span>· {item.venue}</span>}
                        {item.pdf_attachments.length > 0 && (
                          <span className="inline-flex items-center gap-2 text-accent">
                            <FileText size={12} strokeWidth={1.5} />
                            <span>{item.pdf_attachments.length} PDF</span>
                          </span>
                        )}
                      </div>
                    </div>

                    <button
                      type="button"
                      onClick={() => handleImport(item)}
                      disabled={importingKey === item.key}
                      className="btn-secondary shrink-0"
                    >
                      <Download size={14} strokeWidth={1.5} />
                      <span>
                        {importingKey === item.key ? "导入中..." : "导入"}
                      </span>
                    </button>
                  </div>
                ))}
              </div>
            )}
          </div>
        )}

        {/* Browser Clipper Row */}
        {mode === "full" && (
          <>
            <div className="grid grid-cols-1 sm:grid-cols-[200px_1fr] items-center gap-4 py-4 border-b border-[#EFEFEF]">
              <label className="text-[14px] text-[#171717]">Clipper 端点</label>
              <div className="flex items-center gap-2">
                <input
                  readOnly
                  value={clipEndpoint}
                  className="control-input flex-1 bg-[#FAFAFA] font-mono text-[12px] text-[#525252]"
                />
                <button
                  type="button"
                  onClick={handleCopyEndpoint}
                  className="btn-secondary shrink-0"
                >
                  {copiedEndpoint ? (
                    <Check size={14} strokeWidth={1.5} className="text-accent" />
                  ) : (
                    <Copy size={14} strokeWidth={1.5} />
                  )}
                  <span>{copiedEndpoint ? "已复制" : "复制"}</span>
                </button>
              </div>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-[200px_1fr] items-center gap-4 py-4 border-b border-[#EFEFEF]">
              <span className="text-[14px] text-[#171717]">扩展目录</span>
              <span className="font-mono text-[12px] text-[#525252]">
                extensions/plantlab-clipper
              </span>
            </div>
          </>
        )}
      </div>
    </div>
  );
}
