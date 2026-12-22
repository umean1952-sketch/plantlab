"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import {
  ArrowUpRight,
  BookOpen,
  Building2,
  ExternalLink,
  FileText,
  Filter,
  Plus,
  RefreshCw,
  Search,
  Trash2,
  X,
} from "lucide-react";
import {
  apiFetch,
  type DigestPaper,
  type DigestResponse,
  type ResearchTopic,
} from "@/lib/api";
import { NoticeBanner, SelectField, TopBar } from "@/components/ui";

const SPECIES_TABS = [
  { value: "", label: "全部" },
  { value: "arabidopsis", label: "Arabidopsis" },
  { value: "rice", label: "Rice" },
  { value: "tomato", label: "Tomato" },
  { value: "tobacco", label: "Tobacco" },
];

const METHOD_OPTIONS = [
  "CRISPR",
  "RNA-seq",
  "scRNA-seq",
  "ChIP-seq",
  "DAP-seq",
  "ATAC-seq",
  "Co-IP",
  "BiFC",
  "Y2H",
  "Proteomics",
  "Agrobacterium",
];

export default function DigestPage() {
  const [digest, setDigest] = useState<DigestResponse | null>(null);
  const [topics, setTopics] = useState<ResearchTopic[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [q, setQ] = useState("");
  const [species, setSpecies] = useState("");
  const [method, setMethod] = useState("");
  const [geneId, setGeneId] = useState("");
  const [oaOnly, setOaOnly] = useState(false);

  const [topicOpen, setTopicOpen] = useState(false);
  const [topicName, setTopicName] = useState("");
  const [topicKeywords, setTopicKeywords] = useState("");
  const [topicSpecies, setTopicSpecies] = useState("");

  const loadDigest = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const params = new URLSearchParams();
      if (q.trim()) params.set("q", q.trim());
      if (species) params.set("species", species);
      if (method) params.set("method", method);
      if (geneId.trim()) params.set("gene_id", geneId.trim());
      if (oaOnly) params.set("oa_only", "true");
      const queryStr = params.toString();
      const [digestData, topicsData] = await Promise.all([
        apiFetch<DigestResponse>(
          `/api/papers/digest${queryStr ? `?${queryStr}` : ""}`
        ),
        apiFetch<ResearchTopic[]>("/api/topics"),
      ]);
      setDigest(digestData);
      setTopics(topicsData);
    } catch (err) {
      setError(err instanceof Error ? err.message : "加载文献失败");
    } finally {
      setLoading(false);
    }
  }, [q, species, method, geneId, oaOnly]);

  useEffect(() => {
    loadDigest();
  }, [loadDigest]);

  const handleCreateTopic = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!topicName.trim()) return;
    try {
      await apiFetch<ResearchTopic>("/api/topics", {
        method: "POST",
        body: JSON.stringify({
          name: topicName.trim(),
          keywords: topicKeywords
            .split(",")
            .map((s) => s.trim())
            .filter(Boolean),
          species: topicSpecies ? [topicSpecies] : [],
          methods: [],
          gene_ids: [],
        }),
      });
      setTopicName("");
      setTopicKeywords("");
      setTopicSpecies("");
      setTopicOpen(false);
      await loadDigest();
    } catch (err) {
      setError(err instanceof Error ? err.message : "保存主题失败");
    }
  };

  const handleDeleteTopic = async (id: string) => {
    try {
      await apiFetch(`/api/topics/${id}`, { method: "DELETE" });
      await loadDigest();
    } catch (err) {
      setError(err instanceof Error ? err.message : "删除主题失败");
    }
  };

  const renderAccessButton = (paper: DigestPaper) => {
    const { access_action: action } = paper;
    if (action.state === "oa_direct" && action.primary_url) {
      return (
        <a
          href={action.primary_url}
          target="_blank"
          rel="noopener noreferrer"
          className="btn-primary"
        >
          <ExternalLink size={14} strokeWidth={1.5} />
          <span>{action.primary_label}</span>
        </a>
      );
    }
    if (action.state === "preprint_direct" && action.primary_url) {
      return (
        <a
          href={action.primary_url}
          target="_blank"
          rel="noopener noreferrer"
          className="inline-flex h-8 items-center gap-2 rounded-md border border-accent-border bg-accent-subtle px-4 text-[12px] font-medium text-accent transition-colors duration-150 hover:border-accent"
        >
          <FileText size={14} strokeWidth={1.5} />
          <span>{action.primary_label}</span>
        </a>
      );
    }
    if (action.primary_url) {
      return (
        <a
          href={action.primary_url}
          target="_blank"
          rel="noopener noreferrer"
          title={action.guidance || undefined}
          className="btn-secondary"
        >
          <Building2 size={14} strokeWidth={1.5} className="text-[#737373]" />
          <span>{action.primary_label}</span>
          <ArrowUpRight size={14} strokeWidth={1.5} className="text-[#737373]" />
        </a>
      );
    }
    return null;
  };

  const statusDotClass = (state: DigestPaper["access_state"]) => {
    if (state === "oa_direct") return "bg-accent";
    if (state === "preprint_direct") return "bg-[#525252]";
    return "bg-[#D4D4D4]";
  };

  return (
    <div className="flex flex-col min-h-screen">
      <TopBar
        title="每日推荐"
        meta={
          digest ? (
            <>
              <span>{digest.total} 篇</span>
              {digest.generated_at && (
                <span>· {digest.generated_at.slice(0, 10)}</span>
              )}
            </>
          ) : null
        }
        actions={
          <>
            <div className="relative w-[256px]">
              <Search
                size={14}
                strokeWidth={1.5}
                className="pointer-events-none absolute left-2 top-1/2 -translate-y-1/2 text-[#A3A3A3]"
              />
              <input
                value={q}
                onChange={(e) => setQ(e.target.value)}
                placeholder="搜索标题或关键词"
                className="control-input pl-8 pr-8 text-[12px]"
              />
              {q && (
                <button
                  type="button"
                  onClick={() => setQ("")}
                  aria-label="清除搜索"
                  className="absolute right-2 top-1/2 -translate-y-1/2 text-[#A3A3A3] hover:text-[#171717]"
                >
                  <X size={14} strokeWidth={1.5} />
                </button>
              )}
            </div>

            <button
              type="button"
              onClick={() => setTopicOpen((v) => !v)}
              className="btn-secondary"
            >
              <Plus size={14} strokeWidth={1.5} />
              <span>主题</span>
            </button>

            <button
              type="button"
              onClick={loadDigest}
              aria-label="刷新"
              className="btn-ghost h-8 w-8 p-0"
            >
              <RefreshCw
                size={14}
                strokeWidth={1.5}
                className={loading ? "animate-spin" : ""}
              />
            </button>
          </>
        }
      />

      {/* Secondary Filter Strip */}
      <div className="border-b border-[#EFEFEF] bg-[#FAFAFA] px-8 py-2 flex flex-wrap items-center justify-between gap-4">
        <div className="flex items-center gap-2" role="tablist" aria-label="物种筛选">
          {SPECIES_TABS.map((opt) => {
            const active = species === opt.value;
            return (
              <button
                key={opt.value}
                type="button"
                role="tab"
                aria-selected={active}
                onClick={() => setSpecies(opt.value)}
                className={`h-8 px-2 rounded-md border text-[12px] transition-colors duration-150 ${
                  active
                    ? "bg-white border-[#E5E5E5] text-[#0A0A0A] font-medium"
                    : "border-transparent text-[#525252] hover:bg-[#EFEFEF] hover:text-[#0A0A0A]"
                }`}
              >
                {opt.label}
              </button>
            );
          })}
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <SelectField
            value={method}
            onChange={(e) => setMethod(e.target.value)}
            aria-label="方法筛选"
            wrapperClassName="w-[144px]"
          >
            <option value="">全部方法</option>
            {METHOD_OPTIONS.map((m) => (
              <option key={m} value={m}>
                {m}
              </option>
            ))}
          </SelectField>

          <input
            value={geneId}
            onChange={(e) => setGeneId(e.target.value)}
            placeholder="AT1G01010"
            aria-label="基因号筛选"
            className="control-input w-[144px] font-mono text-[12px]"
          />

          <button
            type="button"
            onClick={() => setOaOnly((v) => !v)}
            className={`inline-flex h-8 items-center gap-2 rounded-md border px-2 text-[12px] font-medium transition-colors duration-150 ${
              oaOnly
                ? "border-accent bg-accent-subtle text-accent"
                : "border-[#E5E5E5] bg-white text-[#525252] hover:border-[#D4D4D4] hover:text-[#0A0A0A]"
            }`}
          >
            <Filter size={14} strokeWidth={1.5} />
            <span>仅 OA</span>
          </button>
        </div>
      </div>

      {/* Topics Strip & Composer */}
      {(topics.length > 0 || topicOpen) && (
        <div className="border-b border-[#EFEFEF] bg-white px-8 py-4 space-y-4">
          {topics.length > 0 && (
            <div className="flex flex-wrap items-center gap-2">
              {topics.map((t) => (
                <span
                  key={t.id}
                  className="inline-flex h-8 items-center gap-2 rounded-md bg-[#F5F5F5] px-2 text-[12px] text-[#171717]"
                >
                  <span className="font-medium">{t.name}</span>
                  {t.keywords.length > 0 && (
                    <span className="text-[#737373]">
                      {t.keywords.join(" / ")}
                    </span>
                  )}
                  <button
                    type="button"
                    onClick={() => handleDeleteTopic(t.id)}
                    aria-label={`删除主题 ${t.name}`}
                    className="text-[#A3A3A3] hover:text-[#0A0A0A]"
                  >
                    <Trash2 size={12} strokeWidth={1.5} />
                  </button>
                </span>
              ))}
            </div>
          )}

          {topicOpen && (
            <form
              onSubmit={handleCreateTopic}
              className="flex flex-wrap items-center gap-2"
            >
              <input
                value={topicName}
                onChange={(e) => setTopicName(e.target.value)}
                placeholder="主题名称"
                required
                className="control-input w-[176px]"
              />
              <input
                value={topicKeywords}
                onChange={(e) => setTopicKeywords(e.target.value)}
                placeholder="关键词（逗号分隔）"
                className="control-input flex-1 min-w-[200px]"
              />
              <SelectField
                value={topicSpecies}
                onChange={(e) => setTopicSpecies(e.target.value)}
                wrapperClassName="w-[144px]"
              >
                {SPECIES_TABS.map((opt) => (
                  <option key={opt.value} value={opt.value}>
                    {opt.label}
                  </option>
                ))}
              </SelectField>
              <button type="submit" className="btn-primary">
                保存
              </button>
              <button
                type="button"
                onClick={() => setTopicOpen(false)}
                className="btn-ghost"
              >
                取消
              </button>
            </form>
          )}
        </div>
      )}

      {error && (
        <div className="px-8 pt-4">
          <NoticeBanner
            tone="error"
            message={error}
            onDismiss={() => setError(null)}
          />
        </div>
      )}

      {/* Main Linear Row List */}
      <div className="flex-1">
        {loading ? (
          <div className="divide-y divide-[#EFEFEF]">
            {Array.from({ length: 6 }).map((_, idx) => (
              <div key={idx} className="px-8 py-4 space-y-2 animate-pulse">
                <div className="h-4 w-2/3 rounded bg-[#F5F5F5]" />
                <div className="h-4 w-1/3 rounded bg-[#FAFAFA]" />
              </div>
            ))}
          </div>
        ) : !digest || digest.papers.length === 0 ? (
          <div className="max-w-[400px] mx-auto px-8 py-20 text-center space-y-4">
            <div className="mx-auto flex h-10 w-10 items-center justify-center rounded-lg bg-[#F5F5F5] text-[#737373]">
              <BookOpen size={16} strokeWidth={1.5} />
            </div>
            <div className="space-y-2">
              <div className="text-[20px] font-semibold text-[#0A0A0A]">
                暂无匹配文献
              </div>
              <p className="text-[14px] text-[#737373]">
                调整筛选条件，或前往论文精读直接导入本地 PDF。
              </p>
            </div>
            <div className="pt-2">
              <Link href="/read" className="btn-secondary">
                <BookOpen size={14} strokeWidth={1.5} />
                <span>打开论文精读</span>
              </Link>
            </div>
          </div>
        ) : (
          <div className="divide-y divide-[#EFEFEF]">
            {digest.papers.map((paper) => (
              <article
                key={paper.id}
                className="group px-8 py-4 flex items-start justify-between gap-6 transition-colors duration-150 hover:bg-[#FAFAFA]"
              >
                <div className="min-w-0 flex-1 space-y-2">
                  <div className="flex items-start gap-2">
                    <span
                      className={`mt-[7px] h-[6px] w-[6px] rounded-full shrink-0 ${statusDotClass(
                        paper.access_state
                      )}`}
                    />
                    <h2 className="text-[14px] font-medium text-[#0A0A0A] leading-snug">
                      {paper.title}
                    </h2>
                  </div>

                  <div className="pl-4 flex flex-wrap items-center gap-2 text-[12px] text-[#737373]">
                    {paper.venue && (
                      <span className="font-medium text-[#525252]">
                        {paper.venue}
                      </span>
                    )}
                    {paper.published_date && (
                      <span className="tabular-nums">{paper.published_date}</span>
                    )}
                    {paper.authors.length > 0 && (
                      <span className="truncate max-w-[320px]">
                        {paper.authors.slice(0, 2).join(", ")}
                        {paper.authors.length > 2 ? " et al." : ""}
                      </span>
                    )}

                    {paper.species.slice(0, 2).map((sp) => (
                      <span
                        key={sp}
                        className="rounded bg-[#F5F5F5] px-2 text-[#525252]"
                      >
                        {sp}
                      </span>
                    ))}

                    {paper.methods.slice(0, 2).map((m) => (
                      <span
                        key={m}
                        className="rounded border border-[#E5E5E5] bg-white px-2 text-[#525252]"
                      >
                        {m}
                      </span>
                    ))}

                    {paper.gene_ids.slice(0, 3).map((g) => (
                      <span
                        key={g}
                        className="rounded bg-accent-subtle px-2 font-mono text-accent"
                      >
                        {g}
                      </span>
                    ))}

                    {paper.matched_topics.slice(0, 2).map((mt) => (
                      <span
                        key={mt}
                        className="rounded border border-accent-border bg-accent-subtle px-2 text-accent"
                      >
                        {mt}
                      </span>
                    ))}
                  </div>

                  {paper.abstract && (
                    <p className="pl-4 text-[12px] text-[#737373] line-clamp-1 max-w-[800px]">
                      {paper.abstract}
                    </p>
                  )}
                </div>

                <div className="flex items-center gap-2 shrink-0 pt-0">
                  {renderAccessButton(paper)}
                  <Link
                    href={`/read?title=${encodeURIComponent(
                      paper.title
                    )}&doi=${encodeURIComponent(
                      paper.doi || ""
                    )}&text=${encodeURIComponent(paper.abstract || "")}`}
                    className="btn-ghost"
                  >
                    <BookOpen size={14} strokeWidth={1.5} />
                    <span>精读</span>
                  </Link>
                </div>
              </article>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
