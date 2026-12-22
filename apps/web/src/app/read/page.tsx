"use client";

import Link from "next/link";
import { Suspense, useCallback, useEffect, useState } from "react";
import { useSearchParams } from "next/navigation";
import {
  ArrowRight,
  BookDown,
  BookOpen,
  Dna,
  ExternalLink,
  FileUp,
  ScanLine,
  Sparkles,
  Trash2,
  X,
} from "lucide-react";
import { IntegrationsPanel } from "@/components/IntegrationsPanel";
import { OcrUploadModal } from "@/components/OcrUploadModal";
import { NoticeBanner, ToggleSwitch, TopBar } from "@/components/ui";
import { apiFetch, getLocalPrefs, type PaperCard } from "@/lib/api";

const EMPTY_SLOT_OUTLINE = [
  { num: "01", label: "研究问题", width: "w-3/4" },
  { num: "02", label: "物种与材料", width: "w-1/2" },
  { num: "03", label: "核心方法", width: "w-2/3" },
  { num: "04", label: "关键发现", width: "w-5/6" },
  { num: "05", label: "可复用方法", width: "w-1/2" },
  { num: "06", label: "局限与待验证", width: "w-3/5" },
];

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
    <div className="flex flex-col min-h-screen">
      <TopBar
        title="论文精读"
        meta={<span>{cards.length} 份</span>}
        actions={
          <>
            <button
              type="button"
              onClick={() => setZoteroOpen(true)}
              className="btn-secondary"
            >
              <BookDown size={14} strokeWidth={1.5} className="text-accent" />
              <span>Zotero</span>
            </button>
            <button
              type="button"
              onClick={() => setOcrOpen(true)}
              className="btn-secondary"
            >
              <ScanLine size={14} strokeWidth={1.5} className="text-accent" />
              <span>OCR</span>
            </button>
            {selected && selected.reusable_methods.length > 0 && (
              <Link
                href={`/plan?title=${encodeURIComponent(
                  selected.title
                )}&cardId=${encodeURIComponent(
                  selected.id
                )}&methods=${encodeURIComponent(
                  selected.reusable_methods.join("\n")
                )}`}
                className="btn-primary"
              >
                <span>转入规划</span>
                <ArrowRight size={14} strokeWidth={1.5} />
              </Link>
            )}
          </>
        }
      />

      <div className="flex-1 grid grid-cols-1 lg:grid-cols-[400px_1fr]">
        {/* Left Pane: PDF / Text Input + Saved Cards */}
        <section className="border-r border-[#EAEAEA] bg-[#FAFAFA] flex flex-col">
          <form
            onSubmit={handleAnalyze}
            className="p-6 space-y-4 border-b border-[#EAEAEA]"
          >
            <label className="flex items-center justify-between gap-2 rounded-md border border-dashed border-[#D4D4D4] bg-white px-4 py-4 cursor-pointer transition-colors duration-150 hover:border-accent">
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
              <div className="flex items-center gap-2 min-w-0 text-[14px] text-[#171717]">
                <FileUp size={16} strokeWidth={1.5} className="text-accent shrink-0" />
                <span className="truncate font-medium">
                  {pdfFile ? pdfFile.name : "选择或拖入 PDF"}
                </span>
              </div>
              {pdfFile ? (
                <button
                  type="button"
                  onClick={(e) => {
                    e.preventDefault();
                    setPdfFile(null);
                  }}
                  aria-label="移除文件"
                  className="text-[#737373] hover:text-[#0A0A0A] shrink-0"
                >
                  <X size={14} strokeWidth={1.5} />
                </button>
              ) : (
                <span className="text-[12px] text-[#A3A3A3] shrink-0">PDF</span>
              )}
            </label>

            <input
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              placeholder="论文标题"
              className="control-input"
            />

            <input
              value={doi}
              onChange={(e) => setDoi(e.target.value)}
              placeholder="DOI"
              className="control-input font-mono text-[12px]"
            />

            {!pdfFile && (
              <textarea
                value={text}
                onChange={(e) => setText(e.target.value)}
                rows={6}
                placeholder="粘贴摘要或实验方法段落"
                className="control-textarea"
              />
            )}

            {error && (
              <NoticeBanner
                tone="error"
                message={error}
                onDismiss={() => setError(null)}
              />
            )}

            <div className="flex items-center justify-between gap-4 pt-2">
              <ToggleSwitch
                checked={retainPdf}
                onChange={setRetainPdf}
                label="保留 PDF"
              />
              <button
                type="submit"
                disabled={loading || (!pdfFile && text.trim().length < 10)}
                className="btn-primary"
              >
                <Sparkles size={14} strokeWidth={1.5} />
                <span>{loading ? "解析中..." : "生成精读卡"}</span>
              </button>
            </div>
          </form>

          {/* Saved Cards List */}
          <div className="flex-1 p-4 space-y-2 overflow-y-auto">
            <div className="px-2 py-2 flex items-center justify-between text-[12px] font-medium text-[#737373]">
              <span>已保存</span>
              <span className="tabular-nums">{cards.length}</span>
            </div>

            {cards.length === 0 ? (
              <div className="px-2 py-4 text-[12px] text-[#A3A3A3]">
                暂无精读记录
              </div>
            ) : (
              <div className="space-y-2">
                {cards.map((card) => {
                  const isSelected = selected?.id === card.id;
                  return (
                    <div
                      key={card.id}
                      onClick={() => setSelected(card)}
                      className={`group px-2 py-2 rounded-md flex items-center justify-between gap-2 cursor-pointer transition-colors duration-150 ${
                        isSelected
                          ? "bg-[#EFEFEF] text-[#0A0A0A]"
                          : "hover:bg-[#F5F5F5] text-[#171717]"
                      }`}
                    >
                      <div className="min-w-0 flex items-start gap-2">
                        <span
                          className={`mt-[6px] h-[6px] w-[6px] rounded-full shrink-0 ${
                            isSelected ? "bg-accent" : "bg-[#D4D4D4]"
                          }`}
                        />
                        <div className="min-w-0">
                          <div className="text-[14px] font-medium truncate">
                            {card.title}
                          </div>
                          <div className="text-[12px] text-[#737373] tabular-nums">
                            {card.extractor_mode} · {card.detected_gene_ids.length} 基因
                          </div>
                        </div>
                      </div>
                      <button
                        type="button"
                        onClick={(e) => {
                          e.stopPropagation();
                          handleDeleteCard(card.id);
                        }}
                        aria-label="删除精读卡"
                        className="opacity-0 group-hover:opacity-100 text-[#A3A3A3] hover:text-[#0A0A0A] transition-opacity duration-150 shrink-0"
                      >
                        <Trash2 size={14} strokeWidth={1.5} />
                      </button>
                    </div>
                  );
                })}
              </div>
            )}
          </div>
        </section>

        {/* Right Pane: Structured 6-Slot Reading Card */}
        <section className="bg-white overflow-y-auto">
          {!selected ? (
            <div className="max-w-[560px] mx-auto px-8 py-16 space-y-8">
              <div className="space-y-4">
                <div className="flex h-10 w-10 items-center justify-center rounded-lg bg-[#F5F5F5] text-accent">
                  <BookOpen size={16} strokeWidth={1.5} />
                </div>
                <h2 className="text-[20px] font-semibold tracking-[-0.01em] text-[#0A0A0A]">
                  植物分子 6 槽精读卡
                </h2>
              </div>

              <div className="divide-y divide-[#EFEFEF] border-t border-b border-[#EFEFEF]">
                {EMPTY_SLOT_OUTLINE.map((slot) => (
                  <div
                    key={slot.num}
                    className="py-4 grid grid-cols-[128px_1fr] items-center gap-4"
                  >
                    <div className="flex items-center gap-2 text-[12px] text-[#737373]">
                      <span className="font-mono text-[#A3A3A3]">{slot.num}</span>
                      <span>{slot.label}</span>
                    </div>
                    <div className={`h-2 ${slot.width} rounded-full bg-[#F5F5F5]`} />
                  </div>
                ))}
              </div>
            </div>
          ) : (
            <div className="max-w-[768px] mx-auto px-8 py-8 space-y-8">
              <header className="space-y-2 pb-6 border-b border-[#EFEFEF]">
                <h2 className="text-[20px] font-semibold tracking-[-0.01em] text-[#0A0A0A] leading-snug">
                  {selected.title}
                </h2>
                <div className="flex flex-wrap items-center gap-4 text-[12px] text-[#737373]">
                  {selected.doi && (
                    <span className="font-mono text-[#525252]">
                      {selected.doi}
                    </span>
                  )}
                  <span>{selected.extractor_mode}</span>
                  <span>
                    {selected.retain_pdf ? "已保留原文" : "仅内存解析"}
                  </span>
                </div>
              </header>

              {/* 6-Slot Key-Value Hairline Table */}
              <div className="divide-y divide-[#EFEFEF]">
                <div className="py-4 grid grid-cols-1 md:grid-cols-[128px_1fr] gap-4">
                  <div className="text-[12px] font-medium text-[#737373] pt-0">
                    研究问题
                  </div>
                  <p className="text-[14px] leading-6 text-[#171717]">
                    {selected.research_question}
                  </p>
                </div>

                <div className="py-4 grid grid-cols-1 md:grid-cols-[128px_1fr] gap-4">
                  <div className="text-[12px] font-medium text-[#737373]">
                    物种与材料
                  </div>
                  <p className="text-[14px] leading-6 text-[#171717]">
                    {selected.model_and_materials}
                  </p>
                </div>

                <div className="py-4 grid grid-cols-1 md:grid-cols-[128px_1fr] gap-4">
                  <div className="text-[12px] font-medium text-[#737373]">
                    核心方法
                  </div>
                  <p className="text-[14px] leading-6 text-[#171717]">
                    {selected.core_methods}
                  </p>
                </div>

                <div className="py-4 grid grid-cols-1 md:grid-cols-[128px_1fr] gap-4">
                  <div className="text-[12px] font-medium text-[#737373]">
                    关键发现
                  </div>
                  <p className="text-[14px] leading-6 text-[#171717]">
                    {selected.key_findings}
                  </p>
                </div>

                <div className="py-4 grid grid-cols-1 md:grid-cols-[128px_1fr] gap-4">
                  <div className="text-[12px] font-medium text-[#737373]">
                    可复用方法
                  </div>
                  <div className="flex flex-wrap gap-2">
                    {selected.reusable_methods.length === 0 ? (
                      <span className="text-[14px] text-[#A3A3A3]">—</span>
                    ) : (
                      selected.reusable_methods.map((m) => (
                        <span
                          key={m}
                          className="inline-flex h-8 items-center rounded-md border border-[#E5E5E5] bg-[#FAFAFA] px-2 text-[12px] text-[#171717]"
                        >
                          {m}
                        </span>
                      ))
                    )}
                  </div>
                </div>

                <div className="py-4 grid grid-cols-1 md:grid-cols-[128px_1fr] gap-4">
                  <div className="text-[12px] font-medium text-[#737373]">
                    局限与待验证
                  </div>
                  <p className="text-[14px] leading-6 text-[#525252]">
                    {selected.caveats_and_gaps}
                  </p>
                </div>
              </div>

              {/* Detected Plant Genes */}
              <section className="border-t border-[#EFEFEF] pt-6 space-y-4">
                <div className="flex items-center justify-between">
                  <div className="flex items-center gap-2 text-[14px] font-semibold text-[#0A0A0A]">
                    <Dna size={16} strokeWidth={1.5} className="text-accent" />
                    <span>基因定位</span>
                  </div>
                  <span className="text-[12px] text-[#737373] tabular-nums">
                    {selected.detected_gene_ids.length}
                  </span>
                </div>

                {selected.detected_gene_ids.length === 0 ? (
                  <div className="text-[12px] text-[#A3A3A3]">
                    未识别到标准植物基因号
                  </div>
                ) : (
                  <div className="divide-y divide-[#EFEFEF] border-t border-[#EFEFEF]">
                    {selected.detected_gene_ids.map((g) => (
                      <div
                        key={g.gene_id}
                        className="py-2 flex flex-wrap items-center justify-between gap-4"
                      >
                        <div className="flex items-center gap-4">
                          <span className="font-mono text-[14px] font-medium text-[#0A0A0A]">
                            {g.gene_id}
                          </span>
                          <span className="text-[12px] text-[#737373]">
                            {g.species}
                          </span>
                        </div>
                        <div className="flex items-center gap-2">
                          {g.links.tair && (
                            <a
                              href={g.links.tair}
                              target="_blank"
                              rel="noopener noreferrer"
                              className="inline-flex h-8 items-center gap-2 rounded-md border border-accent-border bg-accent-subtle px-2 text-[12px] font-medium text-accent transition-colors duration-150 hover:border-accent"
                            >
                              <span>TAIR</span>
                              <ExternalLink size={12} strokeWidth={1.5} />
                            </a>
                          )}
                          {g.links.ensembl_plants && (
                            <a
                              href={g.links.ensembl_plants}
                              target="_blank"
                              rel="noopener noreferrer"
                              className="btn-secondary px-2"
                            >
                              <span>Ensembl</span>
                              <ExternalLink size={12} strokeWidth={1.5} />
                            </a>
                          )}
                          {g.links.plantcare && (
                            <a
                              href={g.links.plantcare}
                              target="_blank"
                              rel="noopener noreferrer"
                              className="btn-secondary px-2"
                            >
                              <span>PlantCARE</span>
                              <ExternalLink size={12} strokeWidth={1.5} />
                            </a>
                          )}
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </section>
            </div>
          )}
        </section>
      </div>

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
          className="fixed inset-0 z-50 bg-[#0A0A0A]/30 backdrop-blur-[1px] flex items-center justify-center p-6"
          role="dialog"
          aria-modal="true"
          aria-label="Zotero 导入"
          onClick={() => setZoteroOpen(false)}
        >
          <div
            className="bg-white border border-[#EAEAEA] rounded-lg shadow-xl max-w-[680px] w-full max-h-[88vh] overflow-y-auto"
            onClick={(e) => e.stopPropagation()}
          >
            <header className="h-12 px-6 border-b border-[#EAEAEA] flex items-center justify-between">
              <div className="flex items-center gap-2 text-[14px] font-semibold text-[#0A0A0A]">
                <BookDown size={16} strokeWidth={1.5} className="text-accent" />
                <span>Zotero 导入</span>
              </div>
              <button
                type="button"
                onClick={() => setZoteroOpen(false)}
                aria-label="关闭"
                className="btn-ghost h-8 w-8 p-0"
              >
                <X size={16} strokeWidth={1.5} />
              </button>
            </header>
            <div className="p-6">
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
        </div>
      )}
    </div>
  );
}

export default function ReadPage() {
  return (
    <Suspense
      fallback={
        <div className="px-8 py-8 text-[14px] text-[#737373]">加载中...</div>
      }
    >
      <ReadWorkspaceInner />
    </Suspense>
  );
}
