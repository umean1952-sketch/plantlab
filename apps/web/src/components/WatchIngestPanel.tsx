"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import {
  Check,
  Copy,
  FileSpreadsheet,
  FolderSync,
  RefreshCw,
  Terminal,
} from "lucide-react";
import {
  API_BASE_URL,
  apiFetch,
  type ExperimentRun,
  type WatchIngestRecord,
} from "@/lib/api";

interface WatchIngestPanelProps {
  runs: ExperimentRun[];
}

export default function WatchIngestPanel({ runs }: WatchIngestPanelProps) {
  const [records, setRecords] = useState<WatchIngestRecord[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [selectedRunId, setSelectedRunId] = useState("");
  const [copied, setCopied] = useState(false);

  const loadRecent = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await apiFetch<WatchIngestRecord[]>("/api/watch/recent?limit=20");
      setRecords(data);
    } catch (err) {
      setError(err instanceof Error ? err.message : "加载仪器数据失败");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadRecent();
  }, [loadRecent]);

  const watcherCommand = useMemo(() => {
    const parts = [
      "python agents/watch-folder/watcher.py",
      '--watch-dir "./exports"',
      `--api-url "${API_BASE_URL}"`,
      '--instrument "Bio-Rad CFX96"',
    ];
    if (selectedRunId) {
      parts.push(`--run-id "${selectedRunId}"`);
    }
    return parts.join(" ");
  }, [selectedRunId]);

  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(watcherCommand);
      setCopied(true);
      setTimeout(() => setCopied(false), 1800);
    } catch {
      setCopied(false);
    }
  };

  return (
    <section className="space-y-4 border-t border-zinc-200 pt-8">
      <div className="flex items-center justify-between gap-4">
        <div className="flex items-center gap-2 text-[16px] font-medium text-zinc-950">
          <FolderSync size={16} className="text-accent" />
          <span>仪器目录监听入库 ({records.length})</span>
        </div>

        <button
          type="button"
          onClick={loadRecent}
          disabled={loading}
          className="inline-flex items-center gap-2 px-2 py-2 rounded border border-zinc-200 text-[12px] text-zinc-700 hover:bg-zinc-50 disabled:opacity-40"
        >
          <RefreshCw size={12} />
          <span>刷新</span>
        </button>
      </div>

      {/* Lab PC watcher.py CLI command bar */}
      <div className="space-y-2 border-b border-zinc-200 pb-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2 text-[12px] text-zinc-500">
            <Terminal size={14} className="text-accent" />
            <span>实验室电脑启动命令</span>
          </div>

          <div className="flex items-center gap-2">
            <select
              value={selectedRunId}
              onChange={(e) => setSelectedRunId(e.target.value)}
              aria-label="绑定实验排班"
              className="px-2 py-2 rounded border border-zinc-200 text-[12px] bg-white"
            >
              <option value="">不绑定排班</option>
              {runs.map((r) => (
                <option key={r.id} value={r.id}>
                  {r.title}
                </option>
              ))}
            </select>
            <button
              type="button"
              onClick={handleCopy}
              className="inline-flex items-center gap-2 px-2 py-2 rounded border border-zinc-200 text-[12px] text-zinc-950 hover:bg-zinc-50"
            >
              {copied ? <Check size={12} className="text-accent" /> : <Copy size={12} />}
              <span>{copied ? "已复制" : "复制"}</span>
            </button>
          </div>
        </div>

        <pre className="p-2 rounded bg-zinc-50 border border-zinc-200 text-[12px] font-mono text-zinc-900 overflow-x-auto">
          {watcherCommand}
        </pre>
      </div>

      {error && (
        <div className="p-4 border border-zinc-950 rounded text-[14px] text-zinc-950 bg-zinc-50">
          {error}
        </div>
      )}

      {records.length === 0 ? (
        <div className="py-4 text-[14px] text-zinc-500">暂无仪器数据入库记录</div>
      ) : (
        <div className="divide-y divide-zinc-200">
          {records.map((rec) => {
            const metricEntries = Object.entries(rec.summary_stats.metrics || {}).slice(0, 3);
            return (
              <div key={rec.id} className="py-4 space-y-2">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <FileSpreadsheet size={14} className="text-accent shrink-0" />
                    <span className="text-[14px] font-medium text-zinc-950">
                      {rec.source_filename}
                    </span>
                    <span className="px-2 rounded border border-zinc-200 text-[12px] font-mono text-zinc-700">
                      {rec.parser}
                    </span>
                  </div>
                  <span className="text-[12px] font-mono text-zinc-500">
                    {rec.instrument_name || "—"} · {rec.summary_stats.row_count} rows
                  </span>
                </div>

                {metricEntries.length > 0 && (
                  <div className="flex flex-wrap gap-4 text-[12px] font-mono text-zinc-700">
                    {metricEntries.map(([name, st]) => (
                      <span key={name}>
                        {name}: mean {st.mean} [{st.min}–{st.max}]
                      </span>
                    ))}
                  </div>
                )}

                <div className="text-[12px] text-zinc-600">{rec.ai_review.summary}</div>
              </div>
            );
          })}
        </div>
      )}
    </section>
  );
}
