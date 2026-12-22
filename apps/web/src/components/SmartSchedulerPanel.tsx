"use client";

import { useMemo, useState } from "react";
import {
  AlertTriangle,
  ArrowRight,
  CalendarClock,
  Check,
  Cpu,
  Play,
} from "lucide-react";
import {
  apiFetch,
  type Protocol,
  type SchedulerOptimizeResponse,
} from "@/lib/api";

interface SmartSchedulerPanelProps {
  protocols: Protocol[];
  onCommitted: () => Promise<void> | void;
}

function getMondayIsoDate(): string {
  const now = new Date();
  const day = now.getDay();
  const diff = day === 0 ? -6 : 1 - day;
  const monday = new Date(now);
  monday.setDate(now.getDate() + diff);
  const y = monday.getFullYear();
  const m = String(monday.getMonth() + 1).padStart(2, "0");
  const d = String(monday.getDate()).padStart(2, "0");
  return `${y}-${m}-${d}`;
}

function formatIsoSlot(startIso: string, endIso: string): string {
  const s = new Date(startIso);
  const e = new Date(endIso);
  const pad = (n: number) => String(n).padStart(2, "0");
  const datePart = `${pad(s.getUTCMonth() + 1)}-${pad(s.getUTCDate())}`;
  const startPart = `${pad(s.getUTCHours())}:${pad(s.getUTCMinutes())}`;
  const endPart = `${pad(e.getUTCHours())}:${pad(e.getUTCMinutes())}`;
  return `${datePart} ${startPart}–${endPart}`;
}

export default function SmartSchedulerPanel({
  protocols,
  onCommitted,
}: SmartSchedulerPanelProps) {
  const [selectedProtocolId, setSelectedProtocolId] = useState("");
  const [weekStart, setWeekStart] = useState(getMondayIsoDate);
  const [workdayStart, setWorkdayStart] = useState("08:30");
  const [workdayEnd, setWorkdayEnd] = useState("18:00");
  const [loading, setLoading] = useState(false);
  const [committing, setCommitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [preview, setPreview] = useState<SchedulerOptimizeResponse | null>(null);

  const effectiveProtocolId = useMemo(() => {
    if (selectedProtocolId && protocols.some((p) => p.id === selectedProtocolId)) {
      return selectedProtocolId;
    }
    return protocols[0]?.id || "";
  }, [protocols, selectedProtocolId]);

  const runOptimize = async (commit: boolean) => {
    if (!effectiveProtocolId) {
      setError("请先创建至少一个实验方案。");
      return;
    }
    setError(null);
    setNotice(null);
    if (commit) {
      setCommitting(true);
    } else {
      setLoading(true);
    }
    try {
      const resp = await apiFetch<SchedulerOptimizeResponse>("/api/scheduler/optimize", {
        method: "POST",
        body: JSON.stringify({
          protocol_id: effectiveProtocolId,
          week_start: weekStart,
          workday_start: workdayStart,
          workday_end: workdayEnd,
          commit,
        }),
      });
      setPreview(resp);
      if (commit && resp.committed) {
        setNotice(`已写入 ${resp.committed_runs.length} 条本周排班记录。`);
        await onCommitted();
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "排期优化失败");
    } finally {
      setLoading(false);
      setCommitting(false);
    }
  };

  return (
    <section className="space-y-4 border-b border-zinc-200 pb-8">
      <div className="flex items-center justify-between gap-4">
        <div className="flex items-center gap-2 text-[16px] font-medium text-zinc-950">
          <CalendarClock size={16} className="text-accent" />
          <span>智能周排班优化</span>
        </div>

        {preview && (
          <div className="flex items-center gap-2">
            <span className="inline-flex items-center gap-2 px-2 py-2 rounded border border-accent-border bg-accent-subtle text-[12px] font-mono text-accent">
              <Cpu size={12} />
              <span>{preview.solver}</span>
            </span>
            <span className="px-2 py-2 rounded border border-zinc-200 text-[12px] font-mono text-zinc-700">
              {preview.status}
            </span>
          </div>
        )}
      </div>

      <div className="grid grid-cols-1 md:grid-cols-12 gap-2">
        <select
          value={effectiveProtocolId}
          onChange={(e) => setSelectedProtocolId(e.target.value)}
          aria-label="选择实验方案"
          className="md:col-span-4 px-2 py-2 rounded border border-zinc-200 text-[14px] bg-white focus:outline-none focus:border-accent"
        >
          {protocols.length === 0 ? (
            <option value="">暂无可用方案</option>
          ) : (
            protocols.map((p) => (
              <option key={p.id} value={p.id}>
                {p.title} ({p.steps.length} 步)
              </option>
            ))
          )}
        </select>

        <input
          type="date"
          value={weekStart}
          onChange={(e) => setWeekStart(e.target.value)}
          aria-label="周起始日期"
          className="md:col-span-2 px-2 py-2 rounded border border-zinc-200 text-[12px] font-mono"
        />

        <input
          type="time"
          value={workdayStart}
          onChange={(e) => setWorkdayStart(e.target.value)}
          aria-label="每日开始时间"
          className="md:col-span-2 px-2 py-2 rounded border border-zinc-200 text-[12px] font-mono"
        />

        <input
          type="time"
          value={workdayEnd}
          onChange={(e) => setWorkdayEnd(e.target.value)}
          aria-label="每日结束时间"
          className="md:col-span-2 px-2 py-2 rounded border border-zinc-200 text-[12px] font-mono"
        />

        <button
          type="button"
          onClick={() => runOptimize(false)}
          disabled={loading || !effectiveProtocolId}
          className="md:col-span-2 inline-flex items-center justify-center gap-2 px-4 py-2 rounded bg-accent text-white text-[14px] font-medium hover:bg-accent-hover disabled:opacity-40"
        >
          <Play size={14} />
          <span>{loading ? "计算中" : "优化预览"}</span>
        </button>
      </div>

      {error && (
        <div className="p-4 border border-zinc-950 rounded flex items-center gap-2 text-[14px] text-zinc-950 bg-zinc-50">
          <AlertTriangle size={16} className="shrink-0" />
          <span>{error}</span>
        </div>
      )}

      {notice && (
        <div className="p-4 border border-accent rounded flex items-center gap-2 text-[14px] text-accent bg-accent-subtle">
          <Check size={16} className="shrink-0" />
          <span>{notice}</span>
        </div>
      )}

      {!preview ? (
        <div className="py-2 text-[12px] text-zinc-500">
          {protocols.length === 0 ? "创建方案后可运行周排班优化" : "点击优化预览生成本周排期"}
        </div>
      ) : (
        <div className="space-y-4">
          {preview.reagent_warnings.length > 0 && (
            <div className="border-l-2 border-zinc-950 pl-4 space-y-2">
              <div className="flex items-center gap-2 text-[12px] font-medium text-zinc-950">
                <AlertTriangle size={14} />
                <span>试剂缺口与效期预警 ({preview.reagent_warnings.length})</span>
              </div>
              <ul className="space-y-2 text-[12px] text-zinc-700">
                {preview.reagent_warnings.map((w, idx) => (
                  <li key={`${w.reagent_name}-${idx}`} className="flex items-center gap-2">
                    <span className="px-2 rounded border border-zinc-300 font-mono text-[12px] text-zinc-950">
                      {w.severity}
                    </span>
                    <span>{w.message}</span>
                  </li>
                ))}
              </ul>
            </div>
          )}

          {preview.instrument_conflicts.length > 0 && (
            <div className="border-l-2 border-zinc-400 pl-4 space-y-2">
              <div className="text-[12px] font-medium text-zinc-700">
                仪器提示 ({preview.instrument_conflicts.length})
              </div>
              <ul className="space-y-2 text-[12px] text-zinc-500">
                {preview.instrument_conflicts.map((c, idx) => (
                  <li key={idx}>{c.message}</li>
                ))}
              </ul>
            </div>
          )}

          <div className="space-y-2">
            <div className="flex items-center justify-between">
              <div className="text-[14px] font-medium text-zinc-950">
                本周排期 ({preview.scheduled_items.length})
              </div>
              <button
                type="button"
                onClick={() => runOptimize(true)}
                disabled={committing || preview.scheduled_items.length === 0}
                className="inline-flex items-center gap-2 px-4 py-2 rounded bg-accent text-white text-[12px] font-medium hover:bg-accent-hover disabled:opacity-40"
              >
                <Check size={14} />
                <span>{committing ? "写入中" : "一键写入周计划"}</span>
              </button>
            </div>

            {preview.scheduled_items.length === 0 ? (
              <div className="py-2 text-[12px] text-zinc-500">本周无可排入步骤</div>
            ) : (
              <table className="w-full text-left border-collapse">
                <thead>
                  <tr className="border-b border-zinc-200 text-[12px] text-zinc-500">
                    <th className="py-2 font-medium">步骤</th>
                    <th className="py-2 font-medium">时段 (UTC)</th>
                    <th className="py-2 font-medium">操作 / 等待</th>
                    <th className="py-2 font-medium">仪器</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-zinc-200 text-[14px]">
                  {preview.scheduled_items.map((item) => (
                    <tr key={item.step_id}>
                      <td className="py-2 text-zinc-950 font-medium">{item.title}</td>
                      <td className="py-2 text-[12px] font-mono text-zinc-700">
                        {formatIsoSlot(item.start_time, item.end_time)}
                      </td>
                      <td className="py-2 text-[12px] font-mono text-zinc-500">
                        {item.duration_min}m
                        {item.wait_min > 0 ? ` + wait ${item.wait_min}m` : ""}
                      </td>
                      <td className="py-2 text-[12px] text-accent">
                        {item.instrument_name || "—"}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </div>

          {preview.next_week_carryover.length > 0 && (
            <div className="space-y-2 border-t border-zinc-200 pt-4">
              <div className="flex items-center gap-2 text-[14px] font-medium text-zinc-950">
                <ArrowRight size={14} className="text-accent" />
                <span>跨周顺延 ({preview.next_week_carryover.length})</span>
              </div>
              <div className="divide-y divide-zinc-200">
                {preview.next_week_carryover.map((item) => (
                  <div
                    key={item.step_id}
                    className="py-2 flex items-center justify-between gap-4 text-[12px]"
                  >
                    <span className="font-medium text-zinc-950">{item.title}</span>
                    <span className="font-mono text-zinc-500">
                      Day {item.day_index + 1} · {formatIsoSlot(item.start_time, item.end_time)}
                    </span>
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      )}
    </section>
  );
}
