"use client";

import { Suspense, useCallback, useEffect, useMemo, useState } from "react";
import { useSearchParams } from "next/navigation";
import {
  AlertCircle,
  Calendar,
  Check,
  Clock,
  FlaskConical,
  ListChecks,
  Microscope,
  Plus,
  ScanText,
  Trash2,
  X,
} from "lucide-react";
import {
  apiFetch,
  type ExperimentRun,
  type Instrument,
  type OcrPreviewItem,
  type OcrPreviewResponse,
  type Protocol,
  type Reagent,
} from "@/lib/api";
import SmartSchedulerPanel from "@/components/SmartSchedulerPanel";
import WatchIngestPanel from "@/components/WatchIngestPanel";

function getWeekDays(baseDate: Date): Date[] {
  const day = baseDate.getDay();
  const diffToMonday = day === 0 ? -6 : 1 - day;
  const monday = new Date(baseDate);
  monday.setHours(0, 0, 0, 0);
  monday.setDate(baseDate.getDate() + diffToMonday);
  return Array.from({ length: 7 }, (_, i) => {
    const d = new Date(monday);
    d.setDate(monday.getDate() + i);
    return d;
  });
}

function isoDateKey(d: Date): string {
  const y = d.getFullYear();
  const m = String(d.getMonth() + 1).padStart(2, "0");
  const day = String(d.getDate()).padStart(2, "0");
  return `${y}-${m}-${day}`;
}

const WEEKDAY_LABELS = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"];

function PlanWorkspaceInner() {
  const searchParams = useSearchParams();

  const [protocols, setProtocols] = useState<Protocol[]>([]);
  const [reagents, setReagents] = useState<Reagent[]>([]);
  const [instruments, setInstruments] = useState<Instrument[]>([]);
  const [runs, setRuns] = useState<ExperimentRun[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [statusMsg, setStatusMsg] = useState<string | null>(null);

  // Method -> Protocol form
  const [protoTitle, setProtoTitle] = useState("");
  const [sourceCardId, setSourceCardId] = useState<string | null>(null);
  const [methodsInput, setMethodsInput] = useState("");

  // Quick add reagent
  const [reagentName, setReagentName] = useState("");
  const [reagentCat, setReagentCat] = useState("");
  const [reagentVendor, setReagentVendor] = useState("");
  const [reagentLoc, setReagentLoc] = useState("");

  // Quick add instrument
  const [instName, setInstName] = useState("");
  const [instCategory, setInstCategory] = useState("");
  const [instLocation, setInstLocation] = useState("");

  // Schedule run form
  const [runTitle, setRunTitle] = useState("");
  const [runProtocolId, setRunProtocolId] = useState("");
  const [runInstrumentId, setRunInstrumentId] = useState("");
  const [runStart, setRunStart] = useState(() => {
    const now = new Date();
    now.setMinutes(0, 0, 0);
    now.setHours(now.getHours() + 1);
    return now.toISOString().slice(0, 16);
  });
  const [runDurationMin, setRunDurationMin] = useState(90);

  // OCR Modal state
  const [ocrOpen, setOcrOpen] = useState(false);
  const [ocrType, setOcrType] = useState<"reagent" | "instrument">("reagent");
  const [ocrText, setOcrText] = useState("");
  const [ocrFilename, setOcrFilename] = useState<string | null>(null);
  const [ocrPreview, setOcrPreview] = useState<OcrPreviewItem[]>([]);
  const [ocrEngine, setOcrEngine] = useState<string | null>(null);

  useEffect(() => {
    const qTitle = searchParams.get("title");
    const qMethods = searchParams.get("methods");
    const qCardId = searchParams.get("cardId");
    if (qTitle) setProtoTitle(`${qTitle} - 实验路线`);
    if (qMethods) setMethodsInput(qMethods);
    if (qCardId) setSourceCardId(qCardId);
  }, [searchParams]);

  const loadAll = useCallback(async () => {
    setError(null);
    try {
      const [p, r, i, runsData] = await Promise.all([
        apiFetch<Protocol[]>("/api/planning/protocols"),
        apiFetch<Reagent[]>("/api/planning/reagents"),
        apiFetch<Instrument[]>("/api/planning/instruments"),
        apiFetch<ExperimentRun[]>("/api/planning/runs"),
      ]);
      setProtocols(p);
      setReagents(r);
      setInstruments(i);
      setRuns(runsData);
    } catch (err) {
      setError(err instanceof Error ? err.message : "加载实验规划数据失败");
    }
  }, []);

  useEffect(() => {
    loadAll();
  }, [loadAll]);

  const weekDays = useMemo(() => getWeekDays(new Date()), []);
  const instrumentMap = useMemo(
    () => new Map(instruments.map((i) => [i.id, i])),
    [instruments]
  );

  const handleGenerateProtocol = async (e: React.FormEvent) => {
    e.preventDefault();
    const methods = methodsInput
      .split(/\n|,/)
      .map((s) => s.trim())
      .filter(Boolean);
    if (!protoTitle.trim() || methods.length === 0) return;
    setError(null);
    try {
      await apiFetch<Protocol>("/api/planning/protocols/from-methods", {
        method: "POST",
        body: JSON.stringify({
          title: protoTitle.trim(),
          source_card_id: sourceCardId,
          reusable_methods: methods,
        }),
      });
      setProtoTitle("");
      setMethodsInput("");
      setSourceCardId(null);
      setStatusMsg("已根据方法列表生成实验步骤。");
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "生成方案失败");
    }
  };

  const handleAddReagent = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!reagentName.trim()) return;
    try {
      await apiFetch<Reagent>("/api/planning/reagents", {
        method: "POST",
        body: JSON.stringify({
          name: reagentName.trim(),
          catalog_number: reagentCat.trim() || null,
          vendor: reagentVendor.trim() || null,
          storage_location: reagentLoc.trim() || null,
        }),
      });
      setReagentName("");
      setReagentCat("");
      setReagentVendor("");
      setReagentLoc("");
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "新增试剂失败");
    }
  };

  const handleAddInstrument = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!instName.trim()) return;
    try {
      await apiFetch<Instrument>("/api/planning/instruments", {
        method: "POST",
        body: JSON.stringify({
          name: instName.trim(),
          category: instCategory.trim() || null,
          location: instLocation.trim() || null,
          booking_slot_minutes: 60,
        }),
      });
      setInstName("");
      setInstCategory("");
      setInstLocation("");
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "新增仪器失败");
    }
  };

  const handleScheduleRun = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!runTitle.trim() || !runStart) return;
    setError(null);
    setStatusMsg(null);

    const startDate = new Date(runStart);
    const endDate = new Date(startDate.getTime() + runDurationMin * 60 * 1000);

    try {
      await apiFetch<ExperimentRun>("/api/planning/runs", {
        method: "POST",
        body: JSON.stringify({
          title: runTitle.trim(),
          protocol_id: runProtocolId || null,
          instrument_id: runInstrumentId || null,
          start_time: startDate.toISOString(),
          end_time: endDate.toISOString(),
          status: "planned",
        }),
      });
      setRunTitle("");
      setStatusMsg("已排入周计划。");
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "排班失败");
    }
  };

  const handleSuggestSlot = async () => {
    if (!runInstrumentId || !runStart) return;
    setError(null);
    try {
      const suggestion = await apiFetch<{
        suggested_start: string;
        shifted: boolean;
      }>("/api/planning/runs/suggest-slot", {
        method: "POST",
        body: JSON.stringify({
          instrument_id: runInstrumentId,
          preferred_start: new Date(runStart).toISOString(),
          duration_minutes: runDurationMin,
        }),
      });
      const localDt = new Date(suggestion.suggested_start);
      const pad = (n: number) => String(n).padStart(2, "0");
      const formatted = `${localDt.getFullYear()}-${pad(localDt.getMonth() + 1)}-${pad(
        localDt.getDate()
      )}T${pad(localDt.getHours())}:${pad(localDt.getMinutes())}`;
      setRunStart(formatted);
      setStatusMsg(
        suggestion.shifted ? "检测到仪器冲突，已顺延至最近空闲时段。" : "当前时段无冲突。"
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "冲突检测失败");
    }
  };

  const handleOcrPreview = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!ocrText.trim()) return;
    setError(null);
    try {
      const resp = await apiFetch<OcrPreviewResponse>("/api/planning/ocr/preview", {
        method: "POST",
        body: JSON.stringify({
          target_type: ocrType,
          raw_text: ocrText.trim(),
          filename: ocrFilename,
        }),
      });
      setOcrPreview(resp.items);
      setOcrEngine(resp.engine);
    } catch (err) {
      setError(err instanceof Error ? err.message : "OCR 预览解析失败");
    }
  };

  const handleOcrConfirm = async () => {
    if (ocrPreview.length === 0) return;
    setError(null);
    try {
      await apiFetch("/api/planning/ocr/confirm", {
        method: "POST",
        body: JSON.stringify({ items: ocrPreview }),
      });
      setOcrOpen(false);
      setOcrText("");
      setOcrPreview([]);
      setOcrFilename(null);
      setStatusMsg("已确认并写入台账。");
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "确认入库失败");
    }
  };

  return (
    <div className="max-w-[1120px] mx-auto px-6 py-6 space-y-8">
      <header className="flex items-center justify-between border-b border-zinc-200 pb-4">
        <h1 className="text-[20px] font-semibold text-zinc-950">实验规划</h1>
        <button
          type="button"
          onClick={() => setOcrOpen(true)}
          className="inline-flex items-center gap-2 px-4 py-2 rounded border border-zinc-200 text-[12px] font-medium text-zinc-950 hover:bg-zinc-50"
        >
          <ScanText size={14} className="text-accent" />
          <span>OCR 标签识别入库</span>
        </button>
      </header>

      {error && (
        <div className="p-4 border border-zinc-950 rounded flex items-center gap-2 text-[14px] text-zinc-950 bg-zinc-50">
          <AlertCircle size={16} className="shrink-0" />
          <span>{error}</span>
        </div>
      )}

      {statusMsg && (
        <div className="p-4 border border-accent rounded flex items-center gap-2 text-[14px] text-accent bg-accent-subtle">
          <Check size={16} className="shrink-0" />
          <span>{statusMsg}</span>
        </div>
      )}

      {/* Section 1: Method -> Protocol Steps */}
      <section className="space-y-4 border-b border-zinc-200 pb-8">
        <div className="flex items-center gap-2 text-[16px] font-medium text-zinc-950">
          <ListChecks size={16} className="text-accent" />
          <span>方法转实验步骤</span>
        </div>

        <form onSubmit={handleGenerateProtocol} className="grid grid-cols-1 md:grid-cols-12 gap-4">
          <input
            value={protoTitle}
            onChange={(e) => setProtoTitle(e.target.value)}
            placeholder="实验方案标题"
            className="md:col-span-4 px-2 py-2 rounded border border-zinc-200 text-[14px] focus:outline-none focus:border-accent"
          />
          <input
            value={methodsInput}
            onChange={(e) => setMethodsInput(e.target.value)}
            placeholder="输入可复用方法（逗号或换行分隔，如 CRISPR-Cas9, RT-qPCR）"
            className="md:col-span-6 px-2 py-2 rounded border border-zinc-200 text-[14px] focus:outline-none focus:border-accent"
          />
          <button
            type="submit"
            className="md:col-span-2 px-4 py-2 rounded bg-accent text-white text-[14px] font-medium hover:bg-accent-hover"
          >
            生成步骤
          </button>
        </form>

        {protocols.length === 0 ? (
          <div className="py-4 text-[14px] text-zinc-500">暂无实验方案</div>
        ) : (
          <div className="divide-y divide-zinc-200">
            {protocols.map((proto) => (
              <div key={proto.id} className="py-4 space-y-2">
                <div className="flex items-center justify-between">
                  <div className="text-[14px] font-medium text-zinc-950">
                    {proto.title}
                  </div>
                  <button
                    type="button"
                    onClick={async () => {
                      await apiFetch(`/api/planning/protocols/${proto.id}`, {
                        method: "DELETE",
                      });
                      await loadAll();
                    }}
                    aria-label="删除方案"
                    className="text-zinc-400 hover:text-zinc-950"
                  >
                    <Trash2 size={14} />
                  </button>
                </div>
                <ol className="space-y-2 pl-4 list-decimal text-[14px] text-zinc-700">
                  {proto.steps.map((s) => (
                    <li key={s.id} className="space-x-2">
                      <span className="text-zinc-950 font-medium">{s.title}</span>
                      <span className="text-[12px] text-zinc-500">
                        {s.duration_minutes} min
                        {s.instrument_category ? ` · ${s.instrument_category}` : ""}
                      </span>
                    </li>
                  ))}
                </ol>
              </div>
            ))}
          </div>
        )}
      </section>

      {/* Section 1.5: OR-Tools Weekly & Cross-Cycle Scheduler */}
      <SmartSchedulerPanel protocols={protocols} onCommitted={loadAll} />

      {/* Section 2: 7-Day Weekly Schedule */}
      <section className="space-y-4 border-b border-zinc-200 pb-8">
        <div className="flex items-center gap-2 text-[16px] font-medium text-zinc-950">
          <Calendar size={16} className="text-accent" />
          <span>7 天周排班</span>
        </div>

        <form onSubmit={handleScheduleRun} className="grid grid-cols-1 md:grid-cols-12 gap-2">
          <input
            value={runTitle}
            onChange={(e) => setRunTitle(e.target.value)}
            placeholder="实验任务名称"
            required
            className="md:col-span-3 px-2 py-2 rounded border border-zinc-200 text-[14px] focus:outline-none focus:border-accent"
          />
          <select
            value={runProtocolId}
            onChange={(e) => setRunProtocolId(e.target.value)}
            aria-label="关联方案"
            className="md:col-span-2 px-2 py-2 rounded border border-zinc-200 text-[14px] bg-white"
          >
            <option value="">不关联方案</option>
            {protocols.map((p) => (
              <option key={p.id} value={p.id}>
                {p.title}
              </option>
            ))}
          </select>
          <select
            value={runInstrumentId}
            onChange={(e) => setRunInstrumentId(e.target.value)}
            aria-label="选择仪器"
            className="md:col-span-2 px-2 py-2 rounded border border-zinc-200 text-[14px] bg-white"
          >
            <option value="">不占仪器</option>
            {instruments.map((inst) => (
              <option key={inst.id} value={inst.id}>
                {inst.name}
              </option>
            ))}
          </select>
          <input
            type="datetime-local"
            value={runStart}
            onChange={(e) => setRunStart(e.target.value)}
            className="md:col-span-2 px-2 py-2 rounded border border-zinc-200 text-[12px]"
          />
          <input
            type="number"
            min={15}
            step={15}
            value={runDurationMin}
            onChange={(e) => setRunDurationMin(Number(e.target.value) || 60)}
            aria-label="时长(分钟)"
            className="md:col-span-1 px-2 py-2 rounded border border-zinc-200 text-[14px]"
          />
          <div className="md:col-span-2 flex gap-2">
            <button
              type="button"
              onClick={handleSuggestSlot}
              disabled={!runInstrumentId}
              title="自动避开仪器冲突"
              className="px-2 py-2 rounded border border-zinc-200 text-[12px] text-zinc-700 hover:bg-zinc-50 disabled:opacity-40"
            >
              <Clock size={14} />
            </button>
            <button
              type="submit"
              className="flex-1 px-2 py-2 rounded bg-accent text-white text-[14px] font-medium hover:bg-accent-hover"
            >
              排入
            </button>
          </div>
        </form>

        <div className="grid grid-cols-1 md:grid-cols-7 border-t border-l border-zinc-200">
          {weekDays.map((day, idx) => {
            const key = isoDateKey(day);
            const dayRuns = runs.filter((r) => isoDateKey(new Date(r.start_time)) === key);
            return (
              <div
                key={key}
                className="min-h-[144px] border-r border-b border-zinc-200 p-2 space-y-2"
              >
                <div className="flex items-center justify-between text-[12px] text-zinc-500">
                  <span className="font-medium text-zinc-950">{WEEKDAY_LABELS[idx]}</span>
                  <span>{key.slice(5)}</span>
                </div>
                {dayRuns.length === 0 ? (
                  <div className="text-[12px] text-zinc-400">—</div>
                ) : (
                  <div className="space-y-2">
                    {dayRuns.map((run) => {
                      const inst = run.instrument_id
                        ? instrumentMap.get(run.instrument_id)
                        : null;
                      return (
                        <div
                          key={run.id}
                          className="p-2 rounded bg-accent-subtle border border-accent-border space-y-2"
                        >
                          <div className="flex items-start justify-between gap-2">
                            <span className="text-[12px] font-medium text-zinc-950 leading-tight">
                              {run.title}
                            </span>
                            <button
                              type="button"
                              onClick={async () => {
                                await apiFetch(`/api/planning/runs/${run.id}`, {
                                  method: "DELETE",
                                });
                                await loadAll();
                              }}
                              aria-label="删除排班"
                              className="text-zinc-400 hover:text-zinc-950 shrink-0"
                            >
                              <X size={12} />
                            </button>
                          </div>
                          <div className="text-[12px] text-zinc-500 font-mono">
                            {new Date(run.start_time).toTimeString().slice(0, 5)}–
                            {new Date(run.end_time).toTimeString().slice(0, 5)}
                          </div>
                          {inst && (
                            <div className="text-[12px] text-accent truncate">
                              {inst.name}
                            </div>
                          )}
                        </div>
                      );
                    })}
                  </div>
                )}
              </div>
            );
          })}
        </div>
      </section>

      {/* Section 3: Reagents & Instruments Tables */}
      <section className="grid grid-cols-1 lg:grid-cols-2 gap-8">
        {/* Reagents */}
        <div className="space-y-4">
          <div className="flex items-center gap-2 text-[16px] font-medium text-zinc-950">
            <FlaskConical size={16} className="text-accent" />
            <span>试剂库存 ({reagents.length})</span>
          </div>

          <form onSubmit={handleAddReagent} className="grid grid-cols-2 gap-2">
            <input
              value={reagentName}
              onChange={(e) => setReagentName(e.target.value)}
              placeholder="试剂名称"
              required
              className="px-2 py-2 rounded border border-zinc-200 text-[14px]"
            />
            <input
              value={reagentCat}
              onChange={(e) => setReagentCat(e.target.value)}
              placeholder="货号"
              className="px-2 py-2 rounded border border-zinc-200 text-[14px]"
            />
            <input
              value={reagentVendor}
              onChange={(e) => setReagentVendor(e.target.value)}
              placeholder="品牌"
              className="px-2 py-2 rounded border border-zinc-200 text-[14px]"
            />
            <div className="flex gap-2">
              <input
                value={reagentLoc}
                onChange={(e) => setReagentLoc(e.target.value)}
                placeholder="存放位置"
                className="flex-1 min-w-0 px-2 py-2 rounded border border-zinc-200 text-[14px]"
              />
              <button
                type="submit"
                className="px-2 py-2 rounded bg-accent text-white text-[12px] hover:bg-accent-hover"
              >
                <Plus size={14} />
              </button>
            </div>
          </form>

          {reagents.length === 0 ? (
            <div className="py-4 text-[14px] text-zinc-500">暂无试剂记录</div>
          ) : (
            <table className="w-full text-left border-collapse">
              <thead>
                <tr className="border-b border-zinc-200 text-[12px] text-zinc-500">
                  <th className="py-2 font-medium">名称</th>
                  <th className="py-2 font-medium">货号 / 品牌</th>
                  <th className="py-2 font-medium">位置</th>
                  <th className="py-2 w-[32px]" />
                </tr>
              </thead>
              <tbody className="divide-y divide-zinc-200 text-[14px]">
                {reagents.map((r) => (
                  <tr key={r.id}>
                    <td className="py-2 text-zinc-950 font-medium">{r.name}</td>
                    <td className="py-2 text-[12px] text-zinc-500">
                      {[r.catalog_number, r.vendor].filter(Boolean).join(" · ") || "—"}
                    </td>
                    <td className="py-2 text-[12px] text-zinc-700">
                      {r.storage_location || "—"}
                    </td>
                    <td className="py-2 text-right">
                      <button
                        type="button"
                        onClick={async () => {
                          await apiFetch(`/api/planning/reagents/${r.id}`, {
                            method: "DELETE",
                          });
                          await loadAll();
                        }}
                        aria-label="删除试剂"
                        className="text-zinc-400 hover:text-zinc-950"
                      >
                        <Trash2 size={14} />
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>

        {/* Instruments */}
        <div className="space-y-4">
          <div className="flex items-center gap-2 text-[16px] font-medium text-zinc-950">
            <Microscope size={16} className="text-accent" />
            <span>仪器台账 ({instruments.length})</span>
          </div>

          <form onSubmit={handleAddInstrument} className="grid grid-cols-3 gap-2">
            <input
              value={instName}
              onChange={(e) => setInstName(e.target.value)}
              placeholder="仪器名称"
              required
              className="px-2 py-2 rounded border border-zinc-200 text-[14px]"
            />
            <input
              value={instCategory}
              onChange={(e) => setInstCategory(e.target.value)}
              placeholder="类别"
              className="px-2 py-2 rounded border border-zinc-200 text-[14px]"
            />
            <div className="flex gap-2">
              <input
                value={instLocation}
                onChange={(e) => setInstLocation(e.target.value)}
                placeholder="房间"
                className="flex-1 min-w-0 px-2 py-2 rounded border border-zinc-200 text-[14px]"
              />
              <button
                type="submit"
                className="px-2 py-2 rounded bg-accent text-white text-[12px] hover:bg-accent-hover"
              >
                <Plus size={14} />
              </button>
            </div>
          </form>

          {instruments.length === 0 ? (
            <div className="py-4 text-[14px] text-zinc-500">暂无仪器记录</div>
          ) : (
            <table className="w-full text-left border-collapse">
              <thead>
                <tr className="border-b border-zinc-200 text-[12px] text-zinc-500">
                  <th className="py-2 font-medium">仪器</th>
                  <th className="py-2 font-medium">类别</th>
                  <th className="py-2 font-medium">位置</th>
                  <th className="py-2 w-[32px]" />
                </tr>
              </thead>
              <tbody className="divide-y divide-zinc-200 text-[14px]">
                {instruments.map((inst) => (
                  <tr key={inst.id}>
                    <td className="py-2 text-zinc-950 font-medium">{inst.name}</td>
                    <td className="py-2 text-[12px] text-zinc-500">
                      {inst.category || "—"}
                    </td>
                    <td className="py-2 text-[12px] text-zinc-700">
                      {inst.location || "—"}
                    </td>
                    <td className="py-2 text-right">
                      <button
                        type="button"
                        onClick={async () => {
                          await apiFetch(`/api/planning/instruments/${inst.id}`, {
                            method: "DELETE",
                          });
                          await loadAll();
                        }}
                        aria-label="删除仪器"
                        className="text-zinc-400 hover:text-zinc-950"
                      >
                        <Trash2 size={14} />
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
      </section>

      {/* Section 4: Watch Folder Instrument Ingest */}
      <WatchIngestPanel runs={runs} />

      {/* OCR Staging Confirmation Modal (Shadow only on modal) */}
      {ocrOpen && (
        <div className="fixed inset-0 z-50 bg-zinc-950/30 flex items-center justify-center p-4">
          <div className="w-full max-w-[640px] bg-white rounded border border-zinc-200 shadow-lg p-6 space-y-4">
            <div className="flex items-center justify-between border-b border-zinc-200 pb-4">
              <div className="flex items-center gap-2 text-[16px] font-semibold text-zinc-950">
                <ScanText size={16} className="text-accent" />
                <span>OCR 标签预览与确认</span>
              </div>
              <button
                type="button"
                onClick={() => setOcrOpen(false)}
                className="text-zinc-400 hover:text-zinc-950"
              >
                <X size={16} />
              </button>
            </div>

            <form onSubmit={handleOcrPreview} className="space-y-4">
              <div className="flex items-center gap-4">
                <select
                  value={ocrType}
                  onChange={(e) =>
                    setOcrType(e.target.value as "reagent" | "instrument")
                  }
                  className="px-2 py-2 rounded border border-zinc-200 text-[14px] bg-white"
                >
                  <option value="reagent">试剂标签</option>
                  <option value="instrument">仪器铭牌</option>
                </select>
                <input
                  type="file"
                  accept="image/*"
                  onChange={(e) => {
                    const f = e.target.files?.[0];
                    if (f) setOcrFilename(f.name);
                  }}
                  className="text-[12px] text-zinc-500"
                />
              </div>

              <textarea
                value={ocrText}
                onChange={(e) => setOcrText(e.target.value)}
                rows={4}
                placeholder="粘贴标签文字（每行一条，支持 名称 | Cat: 货号 | Brand: 品牌 | 5 mL | Loc: -20C | Exp: 2027-06）"
                className="w-full p-2 rounded border border-zinc-200 text-[14px] focus:outline-none focus:border-accent"
              />

              <button
                type="submit"
                className="px-4 py-2 rounded border border-zinc-200 text-[14px] text-zinc-950 hover:bg-zinc-50"
              >
                生成预览（不写库）
              </button>
            </form>

            {ocrPreview.length > 0 && (
              <div className="space-y-4 border-t border-zinc-200 pt-4">
                <div className="text-[12px] text-zinc-500">
                  解析引擎: {ocrEngine} · 请核对后确认写入
                </div>
                <div className="space-y-2 max-h-[224px] overflow-y-auto">
                  {ocrPreview.map((item, idx) => (
                    <div
                      key={idx}
                      className="grid grid-cols-3 gap-2 border-b border-zinc-200 pb-2"
                    >
                      <input
                        value={item.name}
                        onChange={(e) => {
                          const next = [...ocrPreview];
                          next[idx] = { ...next[idx], name: e.target.value };
                          setOcrPreview(next);
                        }}
                        className="px-2 py-2 rounded border border-zinc-200 text-[12px]"
                      />
                      <input
                        value={
                          item.target_type === "reagent"
                            ? item.catalog_number || ""
                            : item.category || ""
                        }
                        onChange={(e) => {
                          const next = [...ocrPreview];
                          next[idx] =
                            item.target_type === "reagent"
                              ? { ...next[idx], catalog_number: e.target.value }
                              : { ...next[idx], category: e.target.value };
                          setOcrPreview(next);
                        }}
                        placeholder={
                          item.target_type === "reagent" ? "货号" : "类别"
                        }
                        className="px-2 py-2 rounded border border-zinc-200 text-[12px]"
                      />
                      <input
                        value={
                          item.target_type === "reagent"
                            ? item.storage_location || ""
                            : item.location || ""
                        }
                        onChange={(e) => {
                          const next = [...ocrPreview];
                          next[idx] =
                            item.target_type === "reagent"
                              ? { ...next[idx], storage_location: e.target.value }
                              : { ...next[idx], location: e.target.value };
                          setOcrPreview(next);
                        }}
                        placeholder="位置"
                        className="px-2 py-2 rounded border border-zinc-200 text-[12px]"
                      />
                    </div>
                  ))}
                </div>
                <div className="flex justify-end gap-2">
                  <button
                    type="button"
                    onClick={() => setOcrPreview([])}
                    className="px-4 py-2 rounded border border-zinc-200 text-[14px] text-zinc-700"
                  >
                    清空
                  </button>
                  <button
                    type="button"
                    onClick={handleOcrConfirm}
                    className="px-4 py-2 rounded bg-accent text-white text-[14px] font-medium hover:bg-accent-hover"
                  >
                    确认写入台账
                  </button>
                </div>
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
}

export default function PlanPage() {
  return (
    <Suspense fallback={<div className="p-6 text-[14px] text-zinc-500">加载中...</div>}>
      <PlanWorkspaceInner />
    </Suspense>
  );
}
