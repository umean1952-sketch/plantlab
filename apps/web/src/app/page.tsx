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
} from "lucide-react";
import {
  apiFetch,
  type DigestPaper,
  type DigestResponse,
  type ResearchTopic,
} from "@/lib/api";

const SPECIES_OPTIONS = [
  { value: "", label: "全部物种" },
  { value: "arabidopsis", label: "Arabidopsis" },
  { value: "rice", label: "Rice" },
  { value: "tomato", label: "Tomato" },
  { value: "tobacco", label: "Tobacco" },
];

const METHOD_OPTIONS = [
  "",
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

  // Filters
  const [q, setQ] = useState("");
  const [species, setSpecies] = useState("");
  const [method, setMethod] = useState("");
  const [geneId, setGeneId] = useState("");
  const [oaOnly, setOaOnly] = useState(false);

  // New topic inline bar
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
        apiFetch<DigestResponse>(`/api/papers/digest${queryStr ? `?${queryStr}` : ""}`),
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
          className="inline-flex items-center gap-2 px-2 py-2 rounded bg-accent text-white text-[12px] font-medium hover:bg-accent-hover transition-colors"
        >
          <ExternalLink size={14} />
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
          className="inline-flex items-center gap-2 px-2 py-2 rounded border border-accent text-accent text-[12px] font-medium hover:bg-accent-subtle transition-colors"
        >
          <FileText size={14} />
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
          className="inline-flex items-center gap-2 px-2 py-2 rounded border border-zinc-200 text-zinc-950 text-[12px] font-medium hover:bg-zinc-50 transition-colors"
        >
          <Building2 size={14} />
          <span>{action.primary_label}</span>
          <ArrowUpRight size={14} />
        </a>
      );
    }
    return null;
  };

  return (
    <div className="max-w-[1120px] mx-auto px-6 py-6 space-y-6">
      <header className="flex items-center justify-between border-b border-zinc-200 pb-4">
        <div className="flex items-center gap-4">
          <h1 className="text-[20px] font-semibold text-zinc-950">每日推荐</h1>
          {digest && (
            <span className="text-[12px] text-zinc-500">
              {digest.total} 篇
              {digest.generated_at
                ? ` · 更新 ${digest.generated_at.slice(0, 10)}`
                : ""}
            </span>
          )}
        </div>
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => setTopicOpen((v) => !v)}
            className="inline-flex items-center gap-2 px-4 py-2 rounded border border-zinc-200 text-[12px] text-zinc-950 hover:bg-zinc-50"
          >
            <Plus size={14} />
            <span>关注主题</span>
          </button>
          <button
            type="button"
            onClick={loadDigest}
            className="inline-flex items-center gap-2 px-4 py-2 rounded border border-zinc-200 text-[12px] text-zinc-700 hover:bg-zinc-50"
          >
            <RefreshCw size={14} />
            <span>刷新</span>
          </button>
        </div>
      </header>

      {/* Filter Bar */}
      <section className="flex flex-wrap items-center gap-2 border-b border-zinc-200 pb-4">
        <div className="relative flex-1 min-w-[200px]">
          <Search
            size={14}
            className="absolute left-2 top-1/2 -translate-y-1/2 text-zinc-400"
          />
          <input
            value={q}
            onChange={(e) => setQ(e.target.value)}
            placeholder="搜索标题、摘要、关键词"
            className="w-full pl-8 pr-2 py-2 rounded border border-zinc-200 text-[14px] text-zinc-950 placeholder:text-zinc-400 focus:outline-none focus:border-accent"
          />
        </div>

        <select
          value={species}
          onChange={(e) => setSpecies(e.target.value)}
          aria-label="物种筛选"
          className="px-2 py-2 rounded border border-zinc-200 text-[14px] text-zinc-950 bg-white focus:outline-none focus:border-accent"
        >
          {SPECIES_OPTIONS.map((opt) => (
            <option key={opt.value} value={opt.value}>
              {opt.label}
            </option>
          ))}
        </select>

        <select
          value={method}
          onChange={(e) => setMethod(e.target.value)}
          aria-label="方法筛选"
          className="px-2 py-2 rounded border border-zinc-200 text-[14px] text-zinc-950 bg-white focus:outline-none focus:border-accent"
        >
          <option value="">全部方法</option>
          {METHOD_OPTIONS.filter(Boolean).map((m) => (
            <option key={m} value={m}>
              {m}
            </option>
          ))}
        </select>

        <input
          value={geneId}
          onChange={(e) => setGeneId(e.target.value)}
          placeholder="基因号 (AT1G01010)"
          className="w-[176px] px-2 py-2 rounded border border-zinc-200 text-[14px] text-zinc-950 placeholder:text-zinc-400 focus:outline-none focus:border-accent"
        />

        <button
          type="button"
          onClick={() => setOaOnly((v) => !v)}
          className={`inline-flex items-center gap-2 px-4 py-2 rounded border text-[12px] font-medium transition-colors ${
            oaOnly
              ? "border-accent bg-accent-subtle text-accent"
              : "border-zinc-200 text-zinc-700 hover:bg-zinc-50"
          }`}
        >
          <Filter size={14} />
          <span>仅 OA / 预印本</span>
        </button>
      </section>

      {/* Topics Row */}
      {(topics.length > 0 || topicOpen) && (
        <section className="space-y-4 border-b border-zinc-200 pb-4">
          {topics.length > 0 && (
            <div className="flex flex-wrap items-center gap-2">
              {topics.map((t) => (
                <div
                  key={t.id}
                  className="inline-flex items-center gap-2 px-2 py-2 rounded border border-zinc-200 bg-zinc-50 text-[12px] text-zinc-950"
                >
                  <span className="font-medium">{t.name}</span>
                  {t.keywords.length > 0 && (
                    <span className="text-zinc-500">
                      {t.keywords.join(" / ")}
                    </span>
                  )}
                  <button
                    type="button"
                    onClick={() => handleDeleteTopic(t.id)}
                    aria-label={`删除主题 ${t.name}`}
                    className="text-zinc-400 hover:text-zinc-950"
                  >
                    <Trash2 size={12} />
                  </button>
                </div>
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
                className="px-2 py-2 rounded border border-zinc-200 text-[14px] text-zinc-950 focus:outline-none focus:border-accent"
              />
              <input
                value={topicKeywords}
                onChange={(e) => setTopicKeywords(e.target.value)}
                placeholder="关键词（逗号分隔）"
                className="flex-1 min-w-[200px] px-2 py-2 rounded border border-zinc-200 text-[14px] text-zinc-950 focus:outline-none focus:border-accent"
              />
              <select
                value={topicSpecies}
                onChange={(e) => setTopicSpecies(e.target.value)}
                className="px-2 py-2 rounded border border-zinc-200 text-[14px] bg-white"
              >
                {SPECIES_OPTIONS.map((opt) => (
                  <option key={opt.value} value={opt.value}>
                    {opt.label}
                  </option>
                ))}
              </select>
              <button
                type="submit"
                className="px-4 py-2 rounded bg-accent text-white text-[14px] font-medium hover:bg-accent-hover"
              >
                保存
              </button>
            </form>
          )}
        </section>
      )}

      {error && (
        <div className="p-4 border border-zinc-950 rounded text-[14px] text-zinc-950 bg-zinc-50">
          {error}
        </div>
      )}

      {/* Papers Flat List */}
      {loading ? (
        <div className="py-8 text-[14px] text-zinc-500">加载中...</div>
      ) : !digest || digest.papers.length === 0 ? (
        <div className="py-8 border border-dashed border-zinc-200 rounded p-6 space-y-2">
          <div className="text-[16px] font-medium text-zinc-950">暂无文献索引</div>
          <div className="text-[14px] text-zinc-500">
            运行{" "}
            <code className="font-mono text-[12px] bg-zinc-100 px-2 py-0 leading-6 rounded">
              python3 pipelines/daily-digest/fetch_digest.py
            </code>{" "}
            或触发 GitHub Action 更新真实文献数据，或直接前往「论文精读」解析本地 PDF / 摘要。
          </div>
        </div>
      ) : (
        <div className="divide-y divide-zinc-200">
          {digest.papers.map((paper) => (
            <article key={paper.id} className="py-4 space-y-2">
              <div className="flex items-start justify-between gap-4">
                <div className="space-y-2 min-w-0">
                  <h2 className="text-[16px] font-medium text-zinc-950 leading-snug">
                    {paper.title}
                  </h2>
                  <div className="flex flex-wrap items-center gap-2 text-[12px] text-zinc-500">
                    {paper.venue && <span>{paper.venue}</span>}
                    {paper.published_date && <span>{paper.published_date}</span>}
                    {paper.authors.length > 0 && (
                      <span className="truncate max-w-[360px]">
                        {paper.authors.slice(0, 3).join(", ")}
                        {paper.authors.length > 3 ? " et al." : ""}
                      </span>
                    )}
                    {paper.doi && <span className="font-mono">{paper.doi}</span>}
                  </div>
                </div>

                <div className="flex items-center gap-2 shrink-0">
                  {renderAccessButton(paper)}
                  <Link
                    href={`/read?title=${encodeURIComponent(paper.title)}&doi=${encodeURIComponent(
                      paper.doi || ""
                    )}&text=${encodeURIComponent(paper.abstract || "")}`}
                    className="inline-flex items-center gap-2 px-2 py-2 rounded border border-zinc-200 text-zinc-700 text-[12px] hover:bg-zinc-50"
                  >
                    <BookOpen size={14} />
                    <span>精读</span>
                  </Link>
                </div>
              </div>

              {paper.abstract && (
                <p className="text-[14px] text-zinc-700 line-clamp-2">
                  {paper.abstract}
                </p>
              )}

              <div className="flex flex-wrap items-center gap-2 pt-2">
                {paper.species.map((sp) => (
                  <span
                    key={sp}
                    className="px-2 py-0 leading-6 rounded bg-zinc-100 text-zinc-700 text-[12px]"
                  >
                    {sp}
                  </span>
                ))}
                {paper.methods.map((m) => (
                  <span
                    key={m}
                    className="px-2 py-0 leading-6 rounded border border-zinc-200 text-zinc-700 text-[12px]"
                  >
                    {m}
                  </span>
                ))}
                {paper.gene_ids.slice(0, 6).map((g) => (
                  <span
                    key={g}
                    className="px-2 py-0 leading-6 rounded bg-accent-subtle text-accent font-mono text-[12px]"
                  >
                    {g}
                  </span>
                ))}
                {paper.matched_topics.map((mt) => (
                  <span
                    key={mt}
                    className="px-2 py-0 leading-6 rounded border border-accent text-accent text-[12px]"
                  >
                    {mt}
                  </span>
                ))}
              </div>
            </article>
          ))}
        </div>
      )}
    </div>
  );
}
