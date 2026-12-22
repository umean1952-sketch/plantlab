"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import {
  Check,
  Copy,
  FileSpreadsheet,
  FolderSync,
  RefreshCw,
} from "lucide-react";
import {
  API_BASE_URL,
  apiFetch,
  type ExperimentRun,
  type WatchIngestRecord,
} from "@/lib/api";
import { NoticeBanner, SelectField } from "@/components/ui";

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
    <div className="space-y-8">
      {/* Watcher CLI Bar */}
      <section className="space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <h2 className="text-[16px] font-semibold text-[#0A0A0A]">
            监听代理命令
          </h2>

          <div className="flex items-center gap-2">
            <SelectField
              value={selectedRunId}
              onChange={(e) => setSelectedRunId(e.target.value)}
              aria-label="绑定排班"
              wrapperClassName="w-[192px]"
            >
              <option value="">不绑定排班</option>
              {runs.map((r) => (
                <option key={r.id} value={r.id}>
                  {r.title}
                </option>
              ))}
            </SelectField>
            <button
              type="button"
              onClick={handleCopy}
              className="btn-secondary"
            >
              {copied ? (
                <Check size={14} strokeWidth={1.5} className="text-accent" />
              ) : (
                <Copy size={14} strokeWidth={1.5} />
              )}
              <span>{copied ? "已复制" : "复制命令"}</span>
            </button>
          </div>
        </div>

        <pre className="rounded-md bg-[#FAFAFA] border border-[#EAEAEA] px-4 py-4 text-[12px] font-mono text-[#171717] overflow-x-auto">
          {watcherCommand}
        </pre>
      </section>

      {error && <NoticeBanner tone="error" message={error} />}

      {/* Recent Ingest Records */}
      <section className="space-y-4 border-t border-[#EFEFEF] pt-8">
        <div className="flex items-center justify-between gap-4">
          <div className="flex items-center gap-2">
            <h2 className="text-[16px] font-semibold text-[#0A0A0A]">
              已回传记录
            </h2>
            <span className="text-[12px] text-[#737373] tabular-nums">
              {records.length}
            </span>
          </div>

          <button
            type="button"
            onClick={loadRecent}
            disabled={loading}
            className="btn-ghost"
          >
            <RefreshCw
              size={14}
              strokeWidth={1.5}
              className={loading ? "animate-spin" : ""}
            />
            <span>刷新</span>
          </button>
        </div>

        {records.length === 0 ? (
          <div className="py-12 text-center space-y-2">
            <div className="mx-auto flex h-10 w-10 items-center justify-center rounded-lg bg-[#F5F5F5] text-[#737373]">
              <FolderSync size={16} strokeWidth={1.5} />
            </div>
            <div className="text-[14px] font-medium text-[#171717]">
              暂无仪器回传数据
            </div>
          </div>
        ) : (
          <div className="divide-y divide-[#EFEFEF] border-t border-[#EFEFEF]">
            {records.map((rec) => {
              const metricEntries = Object.entries(
                rec.summary_stats.metrics || {}
              ).slice(0, 3);
              return (
                <div key={rec.id} className="py-4 space-y-2">
                  <div className="flex flex-wrap items-center justify-between gap-4">
                    <div className="flex items-center gap-2 min-w-0">
                      <FileSpreadsheet
                        size={14}
                        strokeWidth={1.5}
                        className="text-accent shrink-0"
                      />
                      <span className="text-[14px] font-medium text-[#0A0A0A] truncate">
                        {rec.source_filename}
                      </span>
                      <span className="text-[12px] font-mono text-[#737373]">
                        {rec.parser}
                      </span>
                    </div>
                    <span className="text-[12px] font-mono text-[#737373] tabular-nums">
                      {rec.instrument_name || "—"} · {rec.summary_stats.row_count} rows
                    </span>
                  </div>

                  {metricEntries.length > 0 && (
                    <div className="flex flex-wrap gap-4 text-[12px] font-mono text-[#525252] tabular-nums">
                      {metricEntries.map(([name, st]) => (
                        <span key={name}>
                          {name}: {st.mean} [{st.min}–{st.max}]
                        </span>
                      ))}
                    </div>
                  )}

                  {rec.ai_review?.summary && (
                    <p className="text-[12px] text-[#737373]">
                      {rec.ai_review.summary}
                    </p>
                  )}
                </div>
              );
            })}
          </div>
        )}
      </section>
    </div>
  );
}
