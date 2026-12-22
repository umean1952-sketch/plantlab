"use client";

import { Suspense, useCallback, useEffect, useMemo, useState } from "react";
import { useSearchParams } from "next/navigation";
import {
  Clock,
  ListChecks,
  Plus,
  ScanLine,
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
import { OcrUploadModal } from "@/components/OcrUploadModal";
import SmartSchedulerPanel from "@/components/SmartSchedulerPanel";
import WatchIngestPanel from "@/components/WatchIngestPanel";
import { NoticeBanner, SelectField, TopBar } from "@/components/ui";

type PlanTab = "schedule" | "protocols" | "inventory" | "watch";

const PLAN_TABS: { id: PlanTab; label: string }[] = [
  { id: "schedule", label: "一周排程" },
  { id: "protocols", label: "路线与步骤" },
  { id: "inventory", label: "试剂与仪器" },
  { id: "watch", label: "仪器回传" },
];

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

  const [activeTab, setActiveTab] = useState<PlanTab>("schedule");
  const [protocols, setProtocols] = useState<Protocol[]>([]);
  const [reagents, setReagents] = useState<Reagent[]>([]);
  const [instruments, setInstruments] = useState<Instrument[]>([]);
  const [runs, setRuns] = useState<ExperimentRun[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [statusMsg, setStatusMsg] = useState<string | null>(null);

  // Protocol generator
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

  // Schedule run
  const [runTitle, setRunTitle] = useState("");
  const [runProtocolId, setRunProtocolId] = useState("");
  const [runInstrumentId, setRunInstrumentId] = useState("");
  const [runStart, setRunStart] = useState(() => {
    const now = new Date();
    now.setMinutes(0, 0, 0);
    now.setHours(now.getHours() + 1);
    const pad = (n: number) => String(n).padStart(2, "0");
    return `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(
      now.getDate()
    )}T${pad(now.getHours())}:${pad(now.getMinutes())}`;
  });
  const [runDurationMin, setRunDurationMin] = useState(90);

  // Text OCR Staging Modal
  const [ocrOpen, setOcrOpen] = useState(false);
  const [ocrType, setOcrType] = useState<"reagent" | "instrument">("reagent");
  const [ocrText, setOcrText] = useState("");
  const [ocrFilename, setOcrFilename] = useState<string | null>(null);
  const [ocrPreview, setOcrPreview] = useState<OcrPreviewItem[]>([]);
  const [ocrEngine, setOcrEngine] = useState<string | null>(null);

  // Vision OCR Modal
  const [visionOcrOpen, setVisionOcrOpen] = useState(false);

  useEffect(() => {
    const qTitle = searchParams.get("title");
    const qMethods = searchParams.get("methods");
    const qCardId = searchParams.get("cardId");
    if (qTitle || qMethods) {
      setActiveTab("protocols");
    }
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
  const todayKey = useMemo(() => isoDateKey(new Date()), []);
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
      setStatusMsg("已生成实验步骤");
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
      setStatusMsg("已排入本周计划");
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
      const formatted = `${localDt.getFullYear()}-${pad(
        localDt.getMonth() + 1
      )}-${pad(localDt.getDate())}T${pad(localDt.getHours())}:${pad(
        localDt.getMinutes()
      )}`;
      setRunStart(formatted);
      setStatusMsg(
        suggestion.shifted ? "已顺延至最近空闲时段" : "当前时段无冲突"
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
      const resp = await apiFetch<OcrPreviewResponse>(
        "/api/planning/ocr/preview",
        {
          method: "POST",
          body: JSON.stringify({
            target_type: ocrType,
            raw_text: ocrText.trim(),
            filename: ocrFilename,
          }),
        }
      );
      setOcrPreview(resp.items);
      setOcrEngine(resp.engine);
    } catch (err) {
      setError(err instanceof Error ? err.message : "OCR 预览失败");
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
      setStatusMsg("已写入台账");
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "写入台账失败");
    }
  };

  const tabCount = (id: PlanTab) => {
    if (id === "schedule") return runs.length;
    if (id === "protocols") return protocols.length;
    if (id === "inventory") return reagents.length + instruments.length;
    return null;
  };

  return (
    <div className="flex flex-col min-h-screen">
      <TopBar
        title="实验规划"
        actions={
          <>
            <button
              type="button"
              onClick={() => setVisionOcrOpen(true)}
              className="btn-ghost"
            >
              <ScanLine size={14} strokeWidth={1.5} className="text-accent" />
              <span>拍照 OCR</span>
            </button>
            <button
              type="button"
              onClick={() => setOcrOpen(true)}
              className="btn-secondary"
            >
              <ScanText size={14} strokeWidth={1.5} className="text-accent" />
              <span>标签入库</span>
            </button>
          </>
        }
      />

      {/* Segmented View Tab Strip */}
      <div
        className="border-b border-[#EAEAEA] bg-[#FAFAFA] px-8 flex items-center gap-6"
        role="tablist"
        aria-label="实验规划视图"
      >
        {PLAN_TABS.map((tab) => {
          const active = activeTab === tab.id;
          const count = tabCount(tab.id);
          return (
            <button
              key={tab.id}
              type="button"
              role="tab"
              aria-selected={active}
              onClick={() => setActiveTab(tab.id)}
              className={`h-12 inline-flex items-center gap-2 border-b-2 -mb-px text-[14px] transition-colors duration-150 ${
                active
                  ? "border-accent text-[#0A0A0A] font-medium"
                  : "border-transparent text-[#737373] hover:text-[#171717]"
              }`}
            >
              <span>{tab.label}</span>
              {count !== null && count > 0 && (
                <span className="text-[12px] text-[#737373] tabular-nums">
                  {count}
                </span>
              )}
            </button>
          );
        })}
      </div>

      {/* Main Tab Body */}
      <div className="flex-1 px-8 py-8 space-y-8 max-w-[1120px] w-full mx-auto">
        {error && (
          <NoticeBanner
            tone="error"
            message={error}
            onDismiss={() => setError(null)}
          />
        )}
        {statusMsg && (
          <NoticeBanner
            tone="success"
            message={statusMsg}
            onDismiss={() => setStatusMsg(null)}
          />
        )}

        {/* TAB 1: Weekly Schedule */}
        {activeTab === "schedule" && (
          <div className="space-y-8">
            <section className="space-y-6">
              <form
                onSubmit={handleScheduleRun}
                className="grid grid-cols-1 md:grid-cols-12 gap-2"
              >
                <input
                  value={runTitle}
                  onChange={(e) => setRunTitle(e.target.value)}
                  placeholder="实验任务名称"
                  required
                  className="control-input md:col-span-3"
                />
                <SelectField
                  value={runProtocolId}
                  onChange={(e) => setRunProtocolId(e.target.value)}
                  aria-label="关联方案"
                  wrapperClassName="md:col-span-2"
                >
                  <option value="">不关联方案</option>
                  {protocols.map((p) => (
                    <option key={p.id} value={p.id}>
                      {p.title}
                    </option>
                  ))}
                </SelectField>
                <SelectField
                  value={runInstrumentId}
                  onChange={(e) => setRunInstrumentId(e.target.value)}
                  aria-label="选择仪器"
                  wrapperClassName="md:col-span-2"
                >
                  <option value="">不占仪器</option>
                  {instruments.map((inst) => (
                    <option key={inst.id} value={inst.id}>
                      {inst.name}
                    </option>
                  ))}
                </SelectField>
                <input
                  type="datetime-local"
                  value={runStart}
                  onChange={(e) => setRunStart(e.target.value)}
                  aria-label="开始时间"
                  className="control-input md:col-span-2 font-mono text-[12px] tabular-nums"
                />
                <input
                  type="number"
                  min={15}
                  step={15}
                  value={runDurationMin}
                  onChange={(e) => setRunDurationMin(Number(e.target.value) || 60)}
                  aria-label="时长(分钟)"
                  className="control-input md:col-span-1 font-mono text-[12px] tabular-nums"
                />
                <div className="md:col-span-2 flex items-center gap-2">
                  <button
                    type="button"
                    onClick={handleSuggestSlot}
                    disabled={!runInstrumentId}
                    title="检测仪器冲突"
                    className="btn-secondary px-2 shrink-0"
                  >
                    <Clock size={14} strokeWidth={1.5} />
                  </button>
                  <button type="submit" className="btn-primary flex-1">
                    排入
                  </button>
                </div>
              </form>

              {/* Crisp 7-Day Calendar Grid */}
              <div className="grid grid-cols-1 md:grid-cols-7 border-t border-l border-[#EAEAEA] rounded-md overflow-hidden">
                {weekDays.map((day, idx) => {
                  const key = isoDateKey(day);
                  const isToday = key === todayKey;
                  const dayRuns = runs.filter(
                    (r) => isoDateKey(new Date(r.start_time)) === key
                  );
                  return (
                    <div
                      key={key}
                      className="min-h-[240px] border-r border-b border-[#EAEAEA] bg-white flex flex-col"
                    >
                      <div className="h-10 px-2 border-b border-[#EFEFEF] bg-[#FAFAFA] flex items-center justify-between text-[12px]">
                        <span className="inline-flex items-center gap-2">
                          {isToday && (
                            <span className="h-[6px] w-[6px] rounded-full bg-accent" />
                          )}
                          <span
                            className={
                              isToday
                                ? "font-semibold text-[#0A0A0A]"
                                : "font-medium text-[#525252]"
                            }
                          >
                            {WEEKDAY_LABELS[idx]}
                          </span>
                        </span>
                        <span
                          className={`font-mono tabular-nums ${
                            isToday ? "text-accent font-medium" : "text-[#A3A3A3]"
                          }`}
                        >
                          {key.slice(5)}
                        </span>
                      </div>

                      <div className="flex-1 p-2 space-y-2">
                        {dayRuns.map((run) => {
                          const inst = run.instrument_id
                            ? instrumentMap.get(run.instrument_id)
                            : null;
                          return (
                            <div
                              key={run.id}
                              className="group border-l-2 border-accent bg-[#FAFAFA] hover:bg-[#F5F5F5] rounded-r pl-2 pr-2 py-2 space-y-2 transition-colors duration-150"
                            >
                              <div className="flex items-start justify-between gap-2">
                                <span className="text-[12px] font-medium text-[#0A0A0A] leading-snug">
                                  {run.title}
                                </span>
                                <button
                                  type="button"
                                  onClick={async () => {
                                    await apiFetch(
                                      `/api/planning/runs/${run.id}`,
                                      { method: "DELETE" }
                                    );
                                    await loadAll();
                                  }}
                                  aria-label="删除排班"
                                  className="opacity-0 group-hover:opacity-100 text-[#A3A3A3] hover:text-[#0A0A0A] transition-opacity duration-150 shrink-0"
                                >
                                  <X size={12} strokeWidth={1.5} />
                                </button>
                              </div>
                              <div className="text-[12px] font-mono text-[#737373] tabular-nums">
                                {new Date(run.start_time)
                                  .toTimeString()
                                  .slice(0, 5)}
                                –
                                {new Date(run.end_time)
                                  .toTimeString()
                                  .slice(0, 5)}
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
                    </div>
                  );
                })}
              </div>
            </section>

            {/* Smart Auto-Scheduler integrated cleanly below hairline */}
            <div className="border-t border-[#EFEFEF] pt-8">
              <SmartSchedulerPanel protocols={protocols} onCommitted={loadAll} />
            </div>
          </div>
        )}

        {/* TAB 2: Protocols & Steps */}
        {activeTab === "protocols" && (
          <div className="space-y-8">
            <form
              onSubmit={handleGenerateProtocol}
              className="grid grid-cols-1 md:grid-cols-12 gap-2"
            >
              <input
                value={protoTitle}
                onChange={(e) => setProtoTitle(e.target.value)}
                placeholder="实验方案标题"
                className="control-input md:col-span-4"
              />
              <input
                value={methodsInput}
                onChange={(e) => setMethodsInput(e.target.value)}
                placeholder="方法列表（逗号分隔，如 CRISPR-Cas9, RT-qPCR）"
                className="control-input md:col-span-6"
              />
              <button type="submit" className="btn-primary md:col-span-2">
                生成步骤
              </button>
            </form>

            {protocols.length === 0 ? (
              <div className="py-16 text-center space-y-2">
                <div className="mx-auto flex h-10 w-10 items-center justify-center rounded-lg bg-[#F5F5F5] text-[#737373]">
                  <ListChecks size={16} strokeWidth={1.5} />
                </div>
                <div className="text-[14px] font-medium text-[#171717]">
                  暂无实验方案
                </div>
              </div>
            ) : (
              <div className="divide-y divide-[#EFEFEF] border-t border-[#EFEFEF]">
                {protocols.map((proto) => (
                  <div key={proto.id} className="py-6 space-y-4">
                    <div className="flex items-center justify-between gap-4">
                      <div className="flex items-center gap-2 min-w-0">
                        <h3 className="text-[16px] font-semibold text-[#0A0A0A] truncate">
                          {proto.title}
                        </h3>
                        <span className="text-[12px] text-[#737373] tabular-nums shrink-0">
                          {proto.steps.length} 步
                        </span>
                      </div>
                      <button
                        type="button"
                        onClick={async () => {
                          await apiFetch(
                            `/api/planning/protocols/${proto.id}`,
                            { method: "DELETE" }
                          );
                          await loadAll();
                        }}
                        aria-label="删除方案"
                        className="btn-ghost h-8 w-8 p-0 text-[#A3A3A3] hover:text-[#0A0A0A]"
                      >
                        <Trash2 size={14} strokeWidth={1.5} />
                      </button>
                    </div>

                    <div className="divide-y divide-[#EFEFEF] border-l-2 border-[#EAEAEA] pl-4">
                      {proto.steps.map((s, idx) => (
                        <div
                          key={s.id}
                          className="py-2 flex items-center justify-between gap-4 text-[14px]"
                        >
                          <div className="flex items-center gap-4 min-w-0">
                            <span className="font-mono text-[12px] text-[#A3A3A3] tabular-nums shrink-0">
                              {String(idx + 1).padStart(2, "0")}
                            </span>
                            <span className="text-[#171717] truncate">
                              {s.title}
                            </span>
                          </div>
                          <div className="flex items-center gap-4 text-[12px] text-[#737373] shrink-0">
                            {s.instrument_category && (
                              <span className="text-accent">
                                {s.instrument_category}
                              </span>
                            )}
                            <span className="font-mono tabular-nums">
                              {s.duration_minutes} min
                            </span>
                          </div>
                        </div>
                      ))}
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
        )}

        {/* TAB 3: Reagents & Instruments */}
        {activeTab === "inventory" && (
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-12">
            {/* Reagents */}
            <section className="space-y-4">
              <div className="flex items-center justify-between">
                <h2 className="text-[16px] font-semibold text-[#0A0A0A]">
                  试剂库存
                </h2>
                <span className="text-[12px] text-[#737373] tabular-nums">
                  {reagents.length}
                </span>
              </div>

              <form onSubmit={handleAddReagent} className="grid grid-cols-2 gap-2">
                <input
                  value={reagentName}
                  onChange={(e) => setReagentName(e.target.value)}
                  placeholder="试剂名称"
                  required
                  className="control-input"
                />
                <input
                  value={reagentCat}
                  onChange={(e) => setReagentCat(e.target.value)}
                  placeholder="货号"
                  className="control-input font-mono text-[12px]"
                />
                <input
                  value={reagentVendor}
                  onChange={(e) => setReagentVendor(e.target.value)}
                  placeholder="品牌"
                  className="control-input"
                />
                <div className="flex gap-2">
                  <input
                    value={reagentLoc}
                    onChange={(e) => setReagentLoc(e.target.value)}
                    placeholder="位置"
                    className="control-input flex-1 min-w-0"
                  />
                  <button
                    type="submit"
                    aria-label="添加试剂"
                    className="btn-dark px-2 shrink-0"
                  >
                    <Plus size={14} strokeWidth={1.5} />
                  </button>
                </div>
              </form>

              {reagents.length === 0 ? (
                <div className="py-8 text-[12px] text-[#A3A3A3]">
                  暂无试剂记录
                </div>
              ) : (
                <table className="w-full text-left border-collapse">
                  <thead>
                    <tr className="border-b border-[#EAEAEA] text-[12px] text-[#737373]">
                      <th className="py-2 font-medium">名称</th>
                      <th className="py-2 font-medium">货号 / 品牌</th>
                      <th className="py-2 font-medium">位置</th>
                      <th className="py-2 w-8" />
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[#EFEFEF] text-[14px]">
                    {reagents.map((r) => (
                      <tr key={r.id} className="group">
                        <td className="py-2 text-[#0A0A0A] font-medium">
                          {r.name}
                        </td>
                        <td className="py-2 text-[12px] text-[#737373]">
                          {[r.catalog_number, r.vendor]
                            .filter(Boolean)
                            .join(" · ") || "—"}
                        </td>
                        <td className="py-2 text-[12px] text-[#525252]">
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
                            className="opacity-0 group-hover:opacity-100 text-[#A3A3A3] hover:text-[#0A0A0A] transition-opacity duration-150"
                          >
                            <Trash2 size={14} strokeWidth={1.5} />
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
            </section>

            {/* Instruments */}
            <section className="space-y-4">
              <div className="flex items-center justify-between">
                <h2 className="text-[16px] font-semibold text-[#0A0A0A]">
                  仪器台账
                </h2>
                <span className="text-[12px] text-[#737373] tabular-nums">
                  {instruments.length}
                </span>
              </div>

              <form
                onSubmit={handleAddInstrument}
                className="grid grid-cols-3 gap-2"
              >
                <input
                  value={instName}
                  onChange={(e) => setInstName(e.target.value)}
                  placeholder="仪器名称"
                  required
                  className="control-input"
                />
                <input
                  value={instCategory}
                  onChange={(e) => setInstCategory(e.target.value)}
                  placeholder="类别"
                  className="control-input"
                />
                <div className="flex gap-2">
                  <input
                    value={instLocation}
                    onChange={(e) => setInstLocation(e.target.value)}
                    placeholder="房间"
                    className="control-input flex-1 min-w-0"
                  />
                  <button
                    type="submit"
                    aria-label="添加仪器"
                    className="btn-dark px-2 shrink-0"
                  >
                    <Plus size={14} strokeWidth={1.5} />
                  </button>
                </div>
              </form>

              {instruments.length === 0 ? (
                <div className="py-8 text-[12px] text-[#A3A3A3]">
                  暂无仪器记录
                </div>
              ) : (
                <table className="w-full text-left border-collapse">
                  <thead>
                    <tr className="border-b border-[#EAEAEA] text-[12px] text-[#737373]">
                      <th className="py-2 font-medium">仪器</th>
                      <th className="py-2 font-medium">类别</th>
                      <th className="py-2 font-medium">位置</th>
                      <th className="py-2 w-8" />
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[#EFEFEF] text-[14px]">
                    {instruments.map((inst) => (
                      <tr key={inst.id} className="group">
                        <td className="py-2 text-[#0A0A0A] font-medium">
                          {inst.name}
                        </td>
                        <td className="py-2 text-[12px] text-[#737373]">
                          {inst.category || "—"}
                        </td>
                        <td className="py-2 text-[12px] text-[#525252]">
                          {inst.location || "—"}
                        </td>
                        <td className="py-2 text-right">
                          <button
                            type="button"
                            onClick={async () => {
                              await apiFetch(
                                `/api/planning/instruments/${inst.id}`,
                                { method: "DELETE" }
                              );
                              await loadAll();
                            }}
                            aria-label="删除仪器"
                            className="opacity-0 group-hover:opacity-100 text-[#A3A3A3] hover:text-[#0A0A0A] transition-opacity duration-150"
                          >
                            <Trash2 size={14} strokeWidth={1.5} />
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
            </section>
          </div>
        )}

        {/* TAB 4: Watch Folder Instrument Ingest */}
        {activeTab === "watch" && <WatchIngestPanel runs={runs} />}
      </div>

      {/* Vision OCR Modal */}
      <OcrUploadModal
        open={visionOcrOpen}
        onClose={() => setVisionOcrOpen(false)}
        defaultTarget="reagent_label"
        onReagentSaved={() => {
          loadAll();
        }}
      />

      {/* Text/Label OCR Staging Modal */}
      {ocrOpen && (
        <div
          className="fixed inset-0 z-50 bg-[#0A0A0A]/30 backdrop-blur-[1px] flex items-center justify-center p-6"
          role="dialog"
          aria-modal="true"
          aria-label="标签预览入库"
          onClick={() => setOcrOpen(false)}
        >
          <div
            className="w-full max-w-[640px] bg-white rounded-lg border border-[#EAEAEA] shadow-xl overflow-hidden"
            onClick={(e) => e.stopPropagation()}
          >
            <header className="h-12 px-6 border-b border-[#EAEAEA] flex items-center justify-between">
              <div className="flex items-center gap-2 text-[14px] font-semibold text-[#0A0A0A]">
                <ScanText size={16} strokeWidth={1.5} className="text-accent" />
                <span>标签识别入库</span>
              </div>
              <button
                type="button"
                onClick={() => setOcrOpen(false)}
                aria-label="关闭"
                className="btn-ghost h-8 w-8 p-0"
              >
                <X size={16} strokeWidth={1.5} />
              </button>
            </header>

            <div className="p-6 space-y-6">
              <form onSubmit={handleOcrPreview} className="space-y-4">
                <div className="flex flex-wrap items-center gap-4">
                  <SelectField
                    value={ocrType}
                    onChange={(e) =>
                      setOcrType(e.target.value as "reagent" | "instrument")
                    }
                    wrapperClassName="w-[144px]"
                  >
                    <option value="reagent">试剂标签</option>
                    <option value="instrument">仪器铭牌</option>
                  </SelectField>
                  <input
                    type="file"
                    accept="image/*"
                    onChange={(e) => {
                      const f = e.target.files?.[0];
                      if (f) setOcrFilename(f.name);
                    }}
                    className="text-[12px] text-[#737373]"
                  />
                </div>

                <textarea
                  value={ocrText}
                  onChange={(e) => setOcrText(e.target.value)}
                  rows={4}
                  placeholder="粘贴标签文本，每行一条（如 名称 | Cat: 货号 | Brand: 品牌 | Loc: -20C）"
                  className="control-textarea"
                />

                <div className="flex justify-end">
                  <button type="submit" className="btn-secondary">
                    生成预览
                  </button>
                </div>
              </form>

              {ocrPreview.length > 0 && (
                <div className="space-y-4 border-t border-[#EFEFEF] pt-6">
                  <div className="flex items-center justify-between text-[12px] text-[#737373]">
                    <span className="font-mono">{ocrEngine}</span>
                    <span>核对后确认写入</span>
                  </div>

                  <div className="space-y-2 max-h-[224px] overflow-y-auto">
                    {ocrPreview.map((item, idx) => (
                      <div key={idx} className="grid grid-cols-3 gap-2">
                        <input
                          value={item.name}
                          onChange={(e) => {
                            const next = [...ocrPreview];
                            next[idx] = { ...next[idx], name: e.target.value };
                            setOcrPreview(next);
                          }}
                          className="control-input text-[12px]"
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
                                ? {
                                    ...next[idx],
                                    catalog_number: e.target.value,
                                  }
                                : { ...next[idx], category: e.target.value };
                            setOcrPreview(next);
                          }}
                          placeholder={
                            item.target_type === "reagent" ? "货号" : "类别"
                          }
                          className="control-input text-[12px]"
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
                                ? {
                                    ...next[idx],
                                    storage_location: e.target.value,
                                  }
                                : { ...next[idx], location: e.target.value };
                            setOcrPreview(next);
                          }}
                          placeholder="位置"
                          className="control-input text-[12px]"
                        />
                      </div>
                    ))}
                  </div>

                  <div className="flex justify-end gap-2 pt-2">
                    <button
                      type="button"
                      onClick={() => setOcrPreview([])}
                      className="btn-secondary"
                    >
                      清空
                    </button>
                    <button
                      type="button"
                      onClick={handleOcrConfirm}
                      className="btn-primary"
                    >
                      确认写入
                    </button>
                  </div>
                </div>
              )}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

export default function PlanPage() {
  return (
    <Suspense
      fallback={
        <div className="px-8 py-8 text-[14px] text-[#737373]">加载中...</div>
      }
    >
      <PlanWorkspaceInner />
    </Suspense>
  );
}
