"use client";

import { useState } from "react";
import {
  AlertTriangle,
  Check,
  Copy,
  FileUp,
  ScanLine,
  X,
} from "lucide-react";
import {
  apiFetch,
  getLocalPrefs,
  type OcrAnalyzeResponse,
  type OcrConfirmReagentResponse,
  type OcrTargetType,
  type Reagent,
} from "@/lib/api";

interface OcrUploadModalProps {
  open: boolean;
  onClose: () => void;
  defaultTarget?: OcrTargetType;
  onReagentSaved?: (reagent: Reagent) => void;
  onScannedTextExtracted?: (text: string, filename: string) => void;
}

const TARGET_OPTIONS: { value: OcrTargetType; label: string }[] = [
  { value: "reagent_label", label: "试剂标签" },
  { value: "instrument_readout", label: "仪器读数" },
  { value: "scanned_pdf_page", label: "扫描 PDF 页" },
];

export function OcrUploadModal({
  open,
  onClose,
  defaultTarget = "reagent_label",
  onReagentSaved,
  onScannedTextExtracted,
}: OcrUploadModalProps) {
  const [targetType, setTargetType] = useState<OcrTargetType>(defaultTarget);
  const [file, setFile] = useState<File | null>(null);
  const [analyzing, setAnalyzing] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [result, setResult] = useState<OcrAnalyzeResponse | null>(null);

  // Editable reagent fields
  const [rName, setRName] = useState("");
  const [rCas, setRCas] = useState("");
  const [rLot, setRLot] = useState("");
  const [rConc, setRConc] = useState("");
  const [rQty, setRQty] = useState("");
  const [rUnit, setRUnit] = useState("");
  const [rTemp, setRTemp] = useState("");
  const [rExpiry, setRExpiry] = useState("");
  const [rHazard, setRHazard] = useState("");

  // Editable instrument readout fields
  const [iInstrument, setIInstrument] = useState("");
  const [iMetric, setIMetric] = useState("");
  const [iValue, setIValue] = useState("");
  const [iUnit, setIUnit] = useState("");
  const [iRecordedAt, setIRecordedAt] = useState("");

  // Editable scanned page markdown
  const [scannedText, setScannedText] = useState("");

  if (!open) return null;

  const strVal = (v: unknown) =>
    v === null || v === undefined ? "" : String(v);

  const handleAnalyze = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!file) return;
    setAnalyzing(true);
    setError(null);
    setNotice(null);

    try {
      const prefs = getLocalPrefs();
      const form = new FormData();
      form.append("file", file);
      form.append("target_type", targetType);
      if (prefs.visionBaseUrl) form.append("vision_base_url", prefs.visionBaseUrl);
      if (prefs.llmBaseUrl) form.append("llm_base_url", prefs.llmBaseUrl);
      if (prefs.llmApiKey) form.append("llm_api_key", prefs.llmApiKey);
      if (prefs.visionModel) form.append("vision_model", prefs.visionModel);
      if (prefs.ollamaBaseUrl) form.append("ollama_base_url", prefs.ollamaBaseUrl);
      if (prefs.ollamaVisionModel) {
        form.append("ollama_vision_model", prefs.ollamaVisionModel);
      }

      const res = await apiFetch<OcrAnalyzeResponse>("/api/ocr/analyze", {
        method: "POST",
        body: form,
      });
      setResult(res);

      const d = res.data || {};
      if (res.target_type === "reagent_label") {
        setRName(strVal(d.name));
        setRCas(strVal(d.cas));
        setRLot(strVal(d.lot));
        setRConc(strVal(d.concentration));
        setRQty(strVal(d.qty));
        setRUnit(strVal(d.unit));
        setRTemp(strVal(d.storage_temp));
        setRExpiry(strVal(d.expiry));
        setRHazard(strVal(d.hazard_notes));
      } else if (res.target_type === "instrument_readout") {
        setIInstrument(strVal(d.instrument));
        setIMetric(strVal(d.metric));
        setIValue(strVal(d.value));
        setIUnit(strVal(d.unit));
        setIRecordedAt(strVal(d.recorded_at));
      } else {
        setScannedText(strVal(d.markdown || d.text));
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Vision OCR 识别失败");
    } finally {
      setAnalyzing(false);
    }
  };

  const handleConfirmReagent = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!rName.trim()) {
      setError("请填写试剂名称后再确认入库。");
      return;
    }
    setSaving(true);
    setError(null);
    setNotice(null);

    try {
      const parsedQty = rQty.trim() ? Number(rQty) : null;
      const res = await apiFetch<OcrConfirmReagentResponse>("/api/ocr/confirm", {
        method: "POST",
        body: JSON.stringify({
          name: rName.trim(),
          cas: rCas.trim() || null,
          lot: rLot.trim() || null,
          concentration: rConc.trim() || null,
          qty: parsedQty !== null && !Number.isNaN(parsedQty) ? parsedQty : null,
          unit: rUnit.trim() || null,
          storage_temp: rTemp.trim() || null,
          expiry: rExpiry.trim() || null,
          hazard_notes: rHazard.trim() || null,
          provider: result?.provider || null,
        }),
      });
      setNotice(`已写入试剂库存：${res.reagent.name}`);
      if (onReagentSaved) onReagentSaved(res.reagent);
    } catch (err) {
      setError(err instanceof Error ? err.message : "写入试剂库存失败");
    } finally {
      setSaving(false);
    }
  };

  const confidenceLabel = (field: string) => {
    const score = result?.field_confidence?.[field];
    if (typeof score !== "number") return null;
    return `${Math.round(score * 100)}%`;
  };

  const handleCopyReadout = async () => {
    const payload = {
      instrument: iInstrument || null,
      metric: iMetric || null,
      value: iValue || null,
      unit: iUnit || null,
      recorded_at: iRecordedAt || null,
    };
    try {
      await navigator.clipboard.writeText(JSON.stringify(payload, null, 2));
      setNotice("已复制读数 JSON。");
    } catch {
      setError("复制失败。");
    }
  };

  return (
    <div
      className="fixed inset-0 z-50 bg-zinc-950/40 flex items-center justify-center p-4"
      role="dialog"
      aria-modal="true"
      aria-label="Vision OCR 识别"
    >
      <div className="bg-white border border-zinc-200 rounded shadow-lg max-w-[640px] w-full max-h-[90vh] overflow-y-auto p-6 space-y-6">
        <header className="flex items-center justify-between border-b border-zinc-200 pb-4">
          <div className="flex items-center gap-2 text-[16px] font-semibold text-zinc-950">
            <ScanLine size={16} className="text-accent" />
            <span>Vision OCR 识别与核对</span>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="关闭弹窗"
            className="p-2 text-zinc-500 hover:text-zinc-950"
          >
            <X size={16} />
          </button>
        </header>

        <form onSubmit={handleAnalyze} className="space-y-4 border-b border-zinc-200 pb-6">
          <div className="flex flex-wrap gap-2">
            {TARGET_OPTIONS.map((opt) => (
              <button
                key={opt.value}
                type="button"
                onClick={() => {
                  setTargetType(opt.value);
                  setResult(null);
                  setNotice(null);
                  setError(null);
                }}
                className={`px-4 py-2 rounded border text-[12px] font-medium ${
                  targetType === opt.value
                    ? "border-accent bg-accent-subtle text-accent"
                    : "border-zinc-200 text-zinc-700 hover:bg-zinc-50"
                }`}
              >
                {opt.label}
              </button>
            ))}
          </div>

          <label className="block border border-dashed border-zinc-300 rounded p-4 cursor-pointer hover:border-accent">
            <input
              type="file"
              accept="image/png,image/jpeg,image/webp,application/pdf"
              className="hidden"
              onChange={(e) => {
                setFile(e.target.files?.[0] || null);
                setResult(null);
                setNotice(null);
                setError(null);
              }}
            />
            <div className="flex items-center gap-2 text-[14px] text-zinc-950">
              <FileUp size={16} className="text-accent shrink-0" />
              <span>{file ? file.name : "选择试剂标签照片、仪器屏幕截图或扫描 PDF"}</span>
            </div>
          </label>

          <button
            type="submit"
            disabled={!file || analyzing}
            className="w-full inline-flex items-center justify-center gap-2 px-4 py-2 rounded bg-accent text-white text-[14px] font-medium hover:bg-accent-hover disabled:opacity-40"
          >
            <ScanLine size={16} />
            <span>{analyzing ? "识别中..." : "生成可编辑预览（不写入数据库）"}</span>
          </button>
        </form>

        {error && (
          <div className="p-4 border border-zinc-950 rounded text-[12px] text-zinc-950 bg-zinc-50">
            {error}
          </div>
        )}

        {notice && (
          <div className="p-4 border border-accent rounded flex items-center gap-2 text-[12px] text-accent bg-accent-subtle">
            <Check size={14} />
            <span>{notice}</span>
          </div>
        )}

        {result && (
          <div className="space-y-4">
            <div className="flex flex-wrap items-center gap-4 text-[12px] text-zinc-500">
              <span>
                Provider:{" "}
                <strong className="font-mono text-zinc-950">{result.provider}</strong>
              </span>
              {result.model && (
                <span>
                  Model: <strong className="font-mono text-zinc-950">{result.model}</strong>
                </span>
              )}
              <span>状态: 预览未落库</span>
            </div>

            {result.warning && (
              <div className="p-4 border border-zinc-200 rounded flex items-start gap-2 text-[12px] text-zinc-700 bg-zinc-50">
                <AlertTriangle size={14} className="shrink-0 text-zinc-950" />
                <span>{result.warning}</span>
              </div>
            )}

            {result.target_type === "reagent_label" && (
              <form onSubmit={handleConfirmReagent} className="space-y-4">
                <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                  <div className="space-y-2 md:col-span-2">
                    <div className="flex justify-between text-[12px] text-zinc-500">
                      <span>试剂名称 *</span>
                      {confidenceLabel("name") && (
                        <span className="font-mono text-accent">{confidenceLabel("name")}</span>
                      )}
                    </div>
                    <input
                      value={rName}
                      onChange={(e) => setRName(e.target.value)}
                      required
                      placeholder="例如：Murashige & Skoog Basal Medium"
                      className="w-full px-2 py-2 rounded border border-zinc-200 text-[14px]"
                    />
                  </div>

                  <div className="space-y-2">
                    <div className="flex justify-between text-[12px] text-zinc-500">
                      <span>CAS 号</span>
                      {confidenceLabel("cas") && (
                        <span className="font-mono text-accent">{confidenceLabel("cas")}</span>
                      )}
                    </div>
                    <input
                      value={rCas}
                      onChange={(e) => setRCas(e.target.value)}
                      className="w-full px-2 py-2 rounded border border-zinc-200 text-[14px] font-mono"
                    />
                  </div>

                  <div className="space-y-2">
                    <div className="flex justify-between text-[12px] text-zinc-500">
                      <span>批号 (Lot)</span>
                      {confidenceLabel("lot") && (
                        <span className="font-mono text-accent">{confidenceLabel("lot")}</span>
                      )}
                    </div>
                    <input
                      value={rLot}
                      onChange={(e) => setRLot(e.target.value)}
                      className="w-full px-2 py-2 rounded border border-zinc-200 text-[14px] font-mono"
                    />
                  </div>

                  <div className="space-y-2">
                    <div className="flex justify-between text-[12px] text-zinc-500">
                      <span>浓度</span>
                      {confidenceLabel("concentration") && (
                        <span className="font-mono text-accent">
                          {confidenceLabel("concentration")}
                        </span>
                      )}
                    </div>
                    <input
                      value={rConc}
                      onChange={(e) => setRConc(e.target.value)}
                      className="w-full px-2 py-2 rounded border border-zinc-200 text-[14px]"
                    />
                  </div>

                  <div className="grid grid-cols-2 gap-2">
                    <div className="space-y-2">
                      <div className="flex justify-between text-[12px] text-zinc-500">
                        <span>数量</span>
                        {confidenceLabel("qty") && (
                          <span className="font-mono text-accent">{confidenceLabel("qty")}</span>
                        )}
                      </div>
                      <input
                        value={rQty}
                        onChange={(e) => setRQty(e.target.value)}
                        type="number"
                        step="any"
                        className="w-full px-2 py-2 rounded border border-zinc-200 text-[14px]"
                      />
                    </div>
                    <div className="space-y-2">
                      <div className="flex justify-between text-[12px] text-zinc-500">
                        <span>单位</span>
                        {confidenceLabel("unit") && (
                          <span className="font-mono text-accent">{confidenceLabel("unit")}</span>
                        )}
                      </div>
                      <input
                        value={rUnit}
                        onChange={(e) => setRUnit(e.target.value)}
                        placeholder="mL / g"
                        className="w-full px-2 py-2 rounded border border-zinc-200 text-[14px]"
                      />
                    </div>
                  </div>

                  <div className="space-y-2">
                    <div className="flex justify-between text-[12px] text-zinc-500">
                      <span>存储温度 / 位置</span>
                      {confidenceLabel("storage_temp") && (
                        <span className="font-mono text-accent">
                          {confidenceLabel("storage_temp")}
                        </span>
                      )}
                    </div>
                    <input
                      value={rTemp}
                      onChange={(e) => setRTemp(e.target.value)}
                      placeholder="例如：-20C / 4C"
                      className="w-full px-2 py-2 rounded border border-zinc-200 text-[14px]"
                    />
                  </div>

                  <div className="space-y-2">
                    <div className="flex justify-between text-[12px] text-zinc-500">
                      <span>有效期</span>
                      {confidenceLabel("expiry") && (
                        <span className="font-mono text-accent">{confidenceLabel("expiry")}</span>
                      )}
                    </div>
                    <input
                      value={rExpiry}
                      onChange={(e) => setRExpiry(e.target.value)}
                      placeholder="YYYY-MM"
                      className="w-full px-2 py-2 rounded border border-zinc-200 text-[14px] font-mono"
                    />
                  </div>

                  <div className="space-y-2 md:col-span-2">
                    <div className="flex justify-between text-[12px] text-zinc-500">
                      <span>危化与安全提示</span>
                      {confidenceLabel("hazard_notes") && (
                        <span className="font-mono text-accent">
                          {confidenceLabel("hazard_notes")}
                        </span>
                      )}
                    </div>
                    <input
                      value={rHazard}
                      onChange={(e) => setRHazard(e.target.value)}
                      className="w-full px-2 py-2 rounded border border-zinc-200 text-[14px]"
                    />
                  </div>
                </div>

                <div className="flex justify-end gap-2 pt-2">
                  <button
                    type="button"
                    onClick={onClose}
                    className="px-4 py-2 rounded border border-zinc-200 text-[14px] text-zinc-700 hover:bg-zinc-50"
                  >
                    取消
                  </button>
                  <button
                    type="submit"
                    disabled={saving || !rName.trim()}
                    className="px-4 py-2 rounded bg-accent text-white text-[14px] font-medium hover:bg-accent-hover disabled:opacity-40"
                  >
                    {saving ? "写入中..." : "确认写入试剂库存"}
                  </button>
                </div>
              </form>
            )}

            {result.target_type === "instrument_readout" && (
              <div className="space-y-4">
                <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                  <input
                    value={iInstrument}
                    onChange={(e) => setIInstrument(e.target.value)}
                    placeholder="仪器名称"
                    className="px-2 py-2 rounded border border-zinc-200 text-[14px]"
                  />
                  <input
                    value={iMetric}
                    onChange={(e) => setIMetric(e.target.value)}
                    placeholder="指标 (如 A260/A280, OD600)"
                    className="px-2 py-2 rounded border border-zinc-200 text-[14px]"
                  />
                  <input
                    value={iValue}
                    onChange={(e) => setIValue(e.target.value)}
                    placeholder="读数值"
                    className="px-2 py-2 rounded border border-zinc-200 text-[14px] font-mono"
                  />
                  <input
                    value={iUnit}
                    onChange={(e) => setIUnit(e.target.value)}
                    placeholder="单位 (如 ng/uL)"
                    className="px-2 py-2 rounded border border-zinc-200 text-[14px]"
                  />
                  <input
                    value={iRecordedAt}
                    onChange={(e) => setIRecordedAt(e.target.value)}
                    placeholder="记录时间"
                    className="md:col-span-2 px-2 py-2 rounded border border-zinc-200 text-[14px] font-mono"
                  />
                </div>
                <div className="flex justify-end gap-2">
                  <button
                    type="button"
                    onClick={handleCopyReadout}
                    className="inline-flex items-center gap-2 px-4 py-2 rounded bg-accent text-white text-[14px] font-medium hover:bg-accent-hover"
                  >
                    <Copy size={14} />
                    <span>复制读数 JSON</span>
                  </button>
                </div>
              </div>
            )}

            {result.target_type === "scanned_pdf_page" && (
              <div className="space-y-4">
                <textarea
                  value={scannedText}
                  onChange={(e) => setScannedText(e.target.value)}
                  rows={8}
                  placeholder="识别出的 Markdown / 文本内容"
                  className="w-full p-2 rounded border border-zinc-200 text-[14px] font-mono"
                />
                <div className="flex justify-end gap-2">
                  {onScannedTextExtracted && (
                    <button
                      type="button"
                      disabled={!scannedText.trim()}
                      onClick={() => {
                        onScannedTextExtracted(
                          scannedText.trim(),
                          file?.name || "scanned-page"
                        );
                        onClose();
                      }}
                      className="px-4 py-2 rounded bg-accent text-white text-[14px] font-medium hover:bg-accent-hover disabled:opacity-40"
                    >
                      填入精读文本区
                    </button>
                  )}
                </div>
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  );
}
