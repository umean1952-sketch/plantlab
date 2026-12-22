"use client";

import Link from "next/link";
import { Suspense, useCallback, useEffect, useState } from "react";
import { useSearchParams } from "next/navigation";
import {
  ArrowRight,
  BookDown,
  Dna,
  ExternalLink,
  FileUp,
  Lock,
  ScanLine,
  Sparkles,
  Trash2,
  X,
} from "lucide-react";
import { IntegrationsPanel } from "@/components/IntegrationsPanel";
import { OcrUploadModal } from "@/components/OcrUploadModal";
import { apiFetch, getLocalPrefs, type PaperCard } from "@/lib/api";

function ReadWorkspaceInner() {
  const searchParams = useSearchParams();
  const [cards, setCards] = useState<PaperCard[]>([]);
  const [selected, setSelected] = useState<PaperCard | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const [title, setTitle] = useState("");
  const [doi, setDoi] = useState("");
  const [text, setText] = useState("");
  const [pdfFile, setPdfFile] = useState<File | null>(null);
  const [retainPdf, setRetainPdf] = useState(false);
  const [ocrOpen, setOcrOpen] = useState(false);
  const [zoteroOpen, setZoteroOpen] = useState(false);

  useEffect(() => {
    const prefs = getLocalPrefs();
    setRetainPdf(prefs.retainPdfDefault);
    const qTitle = searchParams.get("title");
    const qDoi = searchParams.get("doi");
    const qText = searchParams.get("text");
    if (qTitle) setTitle(qTitle);
    if (qDoi) setDoi(qDoi);
    if (qText) setText(qText);
  }, [searchParams]);

  const loadCards = useCallback(async () => {
    try {
      const list = await apiFetch<PaperCard[]>("/api/papers/cards");
      setCards(list);
      setSelected((prev) => prev || list[0] || null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "加载精读卡失败");
    }
  }, []);

  useEffect(() => {
    loadCards();
  }, [loadCards]);

  const handleAnalyze = async (e: React.FormEvent) => {
    e.preventDefault();
    setLoading(true);
    setError(null);
    const prefs = getLocalPrefs();

    try {
      let created: PaperCard;
      if (pdfFile) {
        const form = new FormData();
        form.append("file", pdfFile);
        if (title.trim()) form.append("title", title.trim());
        if (doi.trim()) form.append("doi", doi.trim());
        form.append("retain_pdf", retainPdf ? "true" : "false");
        if (prefs.llmBaseUrl) form.append("llm_base_url", prefs.llmBaseUrl);
        if (prefs.llmApiKey) form.append("llm_api_key", prefs.llmApiKey);
        if (prefs.llmModel) form.append("llm_model", prefs.llmModel);
        if (prefs.ollamaBaseUrl) form.append("ollama_base_url", prefs.ollamaBaseUrl);
        if (prefs.ollamaModel) form.append("ollama_model", prefs.ollamaModel);
        if (prefs.visionBaseUrl) form.append("vision_base_url", prefs.visionBaseUrl);
        if (prefs.visionModel) form.append("vision_model", prefs.visionModel);
        if (prefs.ollamaVisionModel) {
          form.append("ollama_vision_model", prefs.ollamaVisionModel);
        }

        created = await apiFetch<PaperCard>("/api/papers/read/pdf", {
          method: "POST",
          body: form,
        });
      } else {
        created = await apiFetch<PaperCard>("/api/papers/read/text", {
          method: "POST",
          body: JSON.stringify({
            title: title.trim() || "Untitled Paper",
            doi: doi.trim() || null,
            text: text.trim(),
            retain_pdf: false,
            llm_base_url: prefs.llmBaseUrl || null,
            llm_api_key: prefs.llmApiKey || null,
            llm_model: prefs.llmModel || null,
            ollama_base_url: prefs.ollamaBaseUrl || null,
            ollama_model: prefs.ollamaModel || null,
          }),
        });
      }

      setCards((prev) => [created, ...prev]);
      setSelected(created);
      setPdfFile(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "解析失败");
    } finally {
      setLoading(false);
    }
  };

  const handleDeleteCard = async (id: string) => {
    try {
      await apiFetch(`/api/papers/cards/${id}`, { method: "DELETE" });
      const next = cards.filter((c) => c.id !== id);
      setCards(next);
      if (selected?.id === id) setSelected(next[0] || null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "删除失败");
    }
  };

  return (
    <div className="min-h-screen grid grid-cols-1 lg:grid-cols-12">
      {/* Left Pane: Input & Saved Cards */}
      <section className="lg:col-span-5 border-r border-zinc-200 p-6 space-y-6">
        <header className="flex flex-wrap items-center justify-between gap-2 border-b border-zinc-200 pb-4">
          <h1 className="text-[20px] font-semibold text-zinc-950">论文精读</h1>
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => setZoteroOpen(true)}
              className="inline-flex items-center gap-2 px-2 py-2 rounded border border-zinc-200 text-[12px] text-zinc-950 hover:bg-zinc-50"
            >
              <BookDown size={14} className="text-accent" />
              <span>Zotero 导入</span>
            </button>
            <button
              type="button"
              onClick={() => setOcrOpen(true)}
              className="inline-flex items-center gap-2 px-2 py-2 rounded border border-zinc-200 text-[12px] text-zinc-950 hover:bg-zinc-50"
            >
              <ScanLine size={14} className="text-accent" />
              <span>OCR 识别</span>
            </button>
          </div>
        </header>

        <form onSubmit={handleAnalyze} className="space-y-4 border-b border-zinc-200 pb-6">
          <label className="block border border-dashed border-zinc-300 rounded p-4 cursor-pointer hover:border-accent transition-colors">
            <input
              type="file"
              accept="application/pdf"
              className="hidden"
              onChange={(e) => {
                const f = e.target.files?.[0] || null;
                setPdfFile(f);
                if (f && !title) setTitle(f.name.replace(/\.pdf$/i, ""));
              }}
            />
            <div className="flex items-center gap-2 text-[14px] text-zinc-950 font-medium">
              <FileUp size={16} className="text-accent shrink-0" />
              <span>{pdfFile ? pdfFile.name : "拖入或选择本地 PDF（默认仅内存解析）"}</span>
            </div>
          </label>

          <label className="flex items-center gap-2 text-[12px] text-zinc-700 cursor-pointer">
            <input
              type="checkbox"
              checked={retainPdf}
              onChange={(e) => setRetainPdf(e.target.checked)}
              className="accent-accent"
            />
            <Lock size={14} className="text-zinc-500" />
            <span>在私有工作区保留原始 PDF（默认关闭）</span>
          </label>

          <input
            value={title}
            onChange={(e) => setTitle(e.target.value)}
            placeholder="论文标题"
            className="w-full px-2 py-2 rounded border border-zinc-200 text-[14px] focus:outline-none focus:border-accent"
          />

          <input
            value={doi}
            onChange={(e) => setDoi(e.target.value)}
            placeholder="DOI (可选)"
            className="w-full px-2 py-2 rounded border border-zinc-200 text-[14px] font-mono focus:outline-none focus:border-accent"
          />

          {!pdfFile && (
            <textarea
              value={text}
              onChange={(e) => setText(e.target.value)}
              rows={6}
              placeholder="粘贴摘要或方法段落（无需上传 PDF 即可生成 6 槽精读卡）"
              className="w-full p-2 rounded border border-zinc-200 text-[14px] focus:outline-none focus:border-accent"
            />
          )}

          {error && (
            <div className="p-2 border border-zinc-950 rounded text-[12px] text-zinc-950">
              {error}
            </div>
          )}

          <button
            type="submit"
            disabled={loading || (!pdfFile && text.trim().length < 10)}
            className="w-full inline-flex items-center justify-center gap-2 px-4 py-2 rounded bg-accent text-white text-[14px] font-medium hover:bg-accent-hover disabled:opacity-40 transition-colors"
          >
            <Sparkles size={16} />
            <span>{loading ? "解析中..." : "生成 6 槽精读卡"}</span>
          </button>
        </form>

        {/* Saved Cards List */}
        <div className="space-y-2">
          <div className="text-[12px] font-medium text-zinc-500">
            已保存精读卡 ({cards.length})
          </div>
          {cards.length === 0 ? (
            <div className="py-4 text-[14px] text-zinc-500">暂无精读记录</div>
          ) : (
            <div className="divide-y divide-zinc-200">
              {cards.map((card) => (
                <div
                  key={card.id}
                  onClick={() => setSelected(card)}
                  className={`py-2 px-2 flex items-center justify-between gap-2 cursor-pointer rounded ${
                    selected?.id === card.id
                      ? "bg-accent-subtle text-accent"
                      : "hover:bg-zinc-50 text-zinc-950"
                  }`}
                >
                  <div className="min-w-0">
                    <div className="text-[14px] font-medium truncate">
                      {card.title}
                    </div>
                    <div className="text-[12px] text-zinc-500">
                      {card.extractor_mode} · {card.detected_gene_ids.length} 基因
                    </div>
                  </div>
                  <button
                    type="button"
                    onClick={(e) => {
                      e.stopPropagation();
                      handleDeleteCard(card.id);
                    }}
                    aria-label="删除精读卡"
                    className="text-zinc-400 hover:text-zinc-950 shrink-0"
                  >
                    <Trash2 size={14} />
                  </button>
                </div>
              ))}
            </div>
          )}
        </div>
      </section>

      {/* Right Pane: 6-Slot Structured Card & Gene Links */}
      <section className="lg:col-span-7 p-6 space-y-6">
        {!selected ? (
          <div className="py-8 text-[14px] text-zinc-500">
            在左侧上传 PDF 或粘贴文本生成结构化精读卡。
          </div>
        ) : (
          <>
            <header className="border-b border-zinc-200 pb-4 space-y-2">
              <h2 className="text-[20px] font-semibold text-zinc-950">
                {selected.title}
              </h2>
              <div className="flex flex-wrap items-center gap-4 text-[12px] text-zinc-500">
                {selected.doi && <span className="font-mono">{selected.doi}</span>}
                <span>解析器: {selected.extractor_mode}</span>
                <span>原文留存: {selected.retain_pdf ? "私有保留" : "已丢弃"}</span>
              </div>
            </header>

            <div className="divide-y divide-zinc-200">
              <div className="py-4 space-y-2">
                <div className="text-[12px] font-medium text-zinc-500">1. 研究问题</div>
                <p className="text-[14px] text-zinc-950">{selected.research_question}</p>
              </div>

              <div className="py-4 space-y-2">
                <div className="text-[12px] font-medium text-zinc-500">2. 模式物种与材料</div>
                <p className="text-[14px] text-zinc-950">{selected.model_and_materials}</p>
              </div>

              <div className="py-4 space-y-2">
                <div className="text-[12px] font-medium text-zinc-500">3. 核心方法</div>
                <p className="text-[14px] text-zinc-950">{selected.core_methods}</p>
              </div>

              <div className="py-4 space-y-2">
                <div className="text-[12px] font-medium text-zinc-500">4. 关键发现</div>
                <p className="text-[14px] text-zinc-950">{selected.key_findings}</p>
              </div>

              <div className="py-4 space-y-4">
                <div className="flex items-center justify-between">
                  <div className="text-[12px] font-medium text-zinc-500">
                    5. 可复用实验方法
                  </div>
                  {selected.reusable_methods.length > 0 && (
                    <Link
                      href={`/plan?title=${encodeURIComponent(
                        selected.title
                      )}&cardId=${encodeURIComponent(
                        selected.id
                      )}&methods=${encodeURIComponent(
                        selected.reusable_methods.join("\n")
                      )}`}
                      className="inline-flex items-center gap-2 px-2 py-2 rounded bg-accent text-white text-[12px] font-medium hover:bg-accent-hover"
                    >
                      <span>转入实验规划</span>
                      <ArrowRight size={14} />
                    </Link>
                  )}
                </div>
                <div className="flex flex-wrap gap-2">
                  {selected.reusable_methods.map((m) => (
                    <span
                      key={m}
                      className="px-2 py-2 rounded border border-zinc-200 text-[12px] text-zinc-950"
                    >
                      {m}
                    </span>
                  ))}
                </div>
              </div>

              <div className="py-4 space-y-2">
                <div className="text-[12px] font-medium text-zinc-500">6. 局限与待验证</div>
                <p className="text-[14px] text-zinc-700">{selected.caveats_and_gaps}</p>
              </div>
            </div>

            {/* Gene Links */}
            <section className="border-t border-zinc-200 pt-6 space-y-4">
              <div className="flex items-center gap-2 text-[14px] font-medium text-zinc-950">
                <Dna size={16} className="text-accent" />
                <span>识别到的植物基因号</span>
              </div>

              {selected.detected_gene_ids.length === 0 ? (
                <div className="text-[14px] text-zinc-500">
                  未在文本中匹配到标准植物基因号（如 ATxGxxxxx、OsXXgXXXXXXX、SolycXXgXXXXXX）。
                </div>
              ) : (
                <div className="divide-y divide-zinc-200">
                  {selected.detected_gene_ids.map((g) => (
                    <div
                      key={g.gene_id}
                      className="py-2 flex flex-wrap items-center justify-between gap-2"
                    >
                      <div className="flex items-center gap-2">
                        <span className="font-mono text-[14px] font-medium text-zinc-950">
                          {g.gene_id}
                        </span>
                        <span className="text-[12px] text-zinc-500">{g.species}</span>
                      </div>
                      <div className="flex items-center gap-2">
                        {g.links.tair && (
                          <a
                            href={g.links.tair}
                            target="_blank"
                            rel="noopener noreferrer"
                            className="inline-flex items-center gap-2 px-2 py-0 leading-6 rounded border border-zinc-200 text-[12px] text-accent hover:bg-accent-subtle"
                          >
                            <span>TAIR</span>
                            <ExternalLink size={12} />
                          </a>
                        )}
                        {g.links.ensembl_plants && (
                          <a
                            href={g.links.ensembl_plants}
                            target="_blank"
                            rel="noopener noreferrer"
                            className="inline-flex items-center gap-2 px-2 py-0 leading-6 rounded border border-zinc-200 text-[12px] text-zinc-700 hover:bg-zinc-50"
                          >
                            <span>Ensembl Plants</span>
                            <ExternalLink size={12} />
                          </a>
                        )}
                        {g.links.plantcare && (
                          <a
                            href={g.links.plantcare}
                            target="_blank"
                            rel="noopener noreferrer"
                            className="inline-flex items-center gap-2 px-2 py-0 leading-6 rounded border border-zinc-200 text-[12px] text-zinc-700 hover:bg-zinc-50"
                          >
                            <span>PlantCARE</span>
                            <ExternalLink size={12} />
                          </a>
                        )}
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </section>
          </>
        )}
      </section>

      <OcrUploadModal
        open={ocrOpen}
        onClose={() => setOcrOpen(false)}
        defaultTarget="scanned_pdf_page"
        onScannedTextExtracted={(extractedText, filename) => {
          setPdfFile(null);
          setText(extractedText);
          if (!title.trim()) {
            setTitle(filename.replace(/\.[^.]+$/, ""));
          }
        }}
      />

      {zoteroOpen && (
        <div
          className="fixed inset-0 z-50 bg-zinc-950/40 flex items-center justify-center p-4"
          role="dialog"
          aria-modal="true"
          aria-label="从本地 Zotero 导入"
        >
          <div className="bg-white border border-zinc-200 rounded shadow-lg max-w-[720px] w-full max-h-[90vh] overflow-y-auto p-6 space-y-6">
            <header className="flex items-center justify-between border-b border-zinc-200 pb-4">
              <h2 className="text-[16px] font-semibold text-zinc-950">
                从 Zotero 本地库导入精读卡
              </h2>
              <button
                type="button"
                onClick={() => setZoteroOpen(false)}
                aria-label="关闭弹窗"
                className="p-2 text-zinc-500 hover:text-zinc-950"
              >
                <X size={16} />
              </button>
            </header>
            <IntegrationsPanel
              mode="zotero_only"
              onImported={(card) => {
                setCards((prev) => [
                  card,
                  ...prev.filter((existing) => existing.id !== card.id),
                ]);
                setSelected(card);
                setZoteroOpen(false);
              }}
            />
          </div>
        </div>
      )}
    </div>
  );
}

export default function ReadPage() {
  return (
    <Suspense fallback={<div className="p-6 text-[14px] text-zinc-500">加载中...</div>}>
      <ReadWorkspaceInner />
    </Suspense>
  );
}
