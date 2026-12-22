"use client";

import { useMemo, useState } from "react";
import {
  AlertTriangle,
  ArrowRight,
  Check,
  Play,
} from "lucide-react";
import {
  apiFetch,
  type Protocol,
  type SchedulerOptimizeResponse,
} from "@/lib/api";
import { NoticeBanner, SelectField } from "@/components/ui";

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
      setError("请先创建实验方案");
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
        setNotice(`已写入 ${resp.committed_runs.length} 条排班`);
        await onCommitted();
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "排程计算失败");
    } finally {
      setLoading(false);
      setCommitting(false);
    }
  };

  return (
    <section className="space-y-6">
      <div className="flex items-center justify-between gap-4">
        <h2 className="text-[16px] font-semibold text-[#0A0A0A]">自动排程</h2>
        {preview && (
          <span className="text-[12px] font-mono text-[#737373]">
            {preview.solver} · {preview.status}
          </span>
        )}
      </div>

      <div className="grid grid-cols-1 md:grid-cols-12 gap-2">
        <SelectField
          value={effectiveProtocolId}
          onChange={(e) => setSelectedProtocolId(e.target.value)}
          aria-label="选择实验方案"
          wrapperClassName="md:col-span-4"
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
        </SelectField>

        <input
          type="date"
          value={weekStart}
          onChange={(e) => setWeekStart(e.target.value)}
          aria-label="周起始日期"
          className="control-input md:col-span-2 font-mono text-[12px] tabular-nums"
        />

        <input
          type="time"
          value={workdayStart}
          onChange={(e) => setWorkdayStart(e.target.value)}
          aria-label="每日开始时间"
          className="control-input md:col-span-2 font-mono text-[12px] tabular-nums"
        />

        <input
          type="time"
          value={workdayEnd}
          onChange={(e) => setWorkdayEnd(e.target.value)}
          aria-label="每日结束时间"
          className="control-input md:col-span-2 font-mono text-[12px] tabular-nums"
        />

        <button
          type="button"
          onClick={() => runOptimize(false)}
          disabled={loading || !effectiveProtocolId}
          className="btn-secondary md:col-span-2"
        >
          <Play size={14} strokeWidth={1.5} />
          <span>{loading ? "计算中..." : "优化预览"}</span>
        </button>
      </div>

      {error && <NoticeBanner tone="error" message={error} />}
      {notice && <NoticeBanner tone="success" message={notice} />}

      {preview && (
        <div className="space-y-6">
          {preview.reagent_warnings.length > 0 && (
            <div className="border-l-2 border-[#0A0A0A] pl-4 space-y-2">
              <div className="flex items-center gap-2 text-[12px] font-medium text-[#0A0A0A]">
                <AlertTriangle size={14} strokeWidth={1.5} />
                <span>试剂预警 ({preview.reagent_warnings.length})</span>
              </div>
              <ul className="space-y-2 text-[12px] text-[#525252]">
                {preview.reagent_warnings.map((w, idx) => (
                  <li key={`${w.reagent_name}-${idx}`} className="flex items-center gap-2">
                    <span className="font-mono text-[#0A0A0A]">{w.severity}</span>
                    <span>{w.message}</span>
                  </li>
                ))}
              </ul>
            </div>
          )}

          {preview.instrument_conflicts.length > 0 && (
            <div className="border-l-2 border-[#A3A3A3] pl-4 space-y-2">
              <div className="text-[12px] font-medium text-[#525252]">
                仪器提示 ({preview.instrument_conflicts.length})
              </div>
              <ul className="space-y-2 text-[12px] text-[#737373]">
                {preview.instrument_conflicts.map((c, idx) => (
                  <li key={idx}>{c.message}</li>
                ))}
              </ul>
            </div>
          )}

          <div className="space-y-4">
            <div className="flex items-center justify-between">
              <span className="text-[14px] font-medium text-[#0A0A0A]">
                本周排期 ({preview.scheduled_items.length})
              </span>
              <button
                type="button"
                onClick={() => runOptimize(true)}
                disabled={committing || preview.scheduled_items.length === 0}
                className="btn-primary"
              >
                <Check size={14} strokeWidth={1.5} />
                <span>{committing ? "写入中..." : "写入周计划"}</span>
              </button>
            </div>

            {preview.scheduled_items.length > 0 && (
              <table className="w-full text-left border-collapse">
                <thead>
                  <tr className="border-b border-[#EAEAEA] text-[12px] text-[#737373]">
                    <th className="py-2 font-medium">步骤</th>
                    <th className="py-2 font-medium">时段</th>
                    <th className="py-2 font-medium">耗时</th>
                    <th className="py-2 font-medium">仪器</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#EFEFEF] text-[14px]">
                  {preview.scheduled_items.map((item) => (
                    <tr key={item.step_id}>
                      <td className="py-2 text-[#0A0A0A] font-medium">{item.title}</td>
                      <td className="py-2 text-[12px] font-mono text-[#525252] tabular-nums">
                        {formatIsoSlot(item.start_time, item.end_time)}
                      </td>
                      <td className="py-2 text-[12px] font-mono text-[#737373] tabular-nums">
                        {item.duration_min}m
                        {item.wait_min > 0 ? ` + ${item.wait_min}m` : ""}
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
            <div className="space-y-2 border-t border-[#EFEFEF] pt-4">
              <div className="flex items-center gap-2 text-[12px] font-medium text-[#525252]">
                <ArrowRight size={14} strokeWidth={1.5} className="text-accent" />
                <span>顺延至下周 ({preview.next_week_carryover.length})</span>
              </div>
              <div className="divide-y divide-[#EFEFEF]">
                {preview.next_week_carryover.map((item) => (
                  <div
                    key={item.step_id}
                    className="py-2 flex items-center justify-between gap-4 text-[12px]"
                  >
                    <span className="font-medium text-[#171717]">{item.title}</span>
                    <span className="font-mono text-[#737373] tabular-nums">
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
