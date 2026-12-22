"use client";

import { useState } from "react";
import {
  AlertTriangle,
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
import { NoticeBanner } from "@/components/ui";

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
  { value: "scanned_pdf_page", label: "扫描 PDF" },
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

  const [rName, setRName] = useState("");
  const [rCas, setRCas] = useState("");
  const [rLot, setRLot] = useState("");
  const [rConc, setRConc] = useState("");
  const [rQty, setRQty] = useState("");
  const [rUnit, setRUnit] = useState("");
  const [rTemp, setRTemp] = useState("");
  const [rExpiry, setRExpiry] = useState("");
  const [rHazard, setRHazard] = useState("");

  const [iInstrument, setIInstrument] = useState("");
  const [iMetric, setIMetric] = useState("");
  const [iValue, setIValue] = useState("");
  const [iUnit, setIUnit] = useState("");
  const [iRecordedAt, setIRecordedAt] = useState("");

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
      setError(err instanceof Error ? err.message : "OCR 识别失败");
    } finally {
      setAnalyzing(false);
    }
  };

  const handleConfirmReagent = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!rName.trim()) {
      setError("请填写试剂名称");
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
      setError(err instanceof Error ? err.message : "写入失败");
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
      setNotice("已复制读数 JSON");
    } catch {
      setError("复制失败");
    }
  };

  return (
    <div
      className="fixed inset-0 z-50 bg-[#0A0A0A]/30 backdrop-blur-[1px] flex items-center justify-center p-6"
      role="dialog"
      aria-modal="true"
      aria-label="OCR 识别"
      onClick={onClose}
    >
      <div
        className="bg-white border border-[#EAEAEA] rounded-lg shadow-xl max-w-[640px] w-full max-h-[88vh] overflow-y-auto"
        onClick={(e) => e.stopPropagation()}
      >
        <header className="h-12 px-6 border-b border-[#EAEAEA] flex items-center justify-between">
          <div className="flex items-center gap-2 text-[14px] font-semibold text-[#0A0A0A]">
            <ScanLine size={16} strokeWidth={1.5} className="text-accent" />
            <span>OCR 识别</span>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="关闭"
            className="btn-ghost h-8 w-8 p-0"
          >
            <X size={16} strokeWidth={1.5} />
          </button>
        </header>

        <div className="p-6 space-y-6">
          <form onSubmit={handleAnalyze} className="space-y-4">
            <div className="flex items-center gap-4 border-b border-[#EFEFEF]">
              {TARGET_OPTIONS.map((opt) => {
                const active = targetType === opt.value;
                return (
                  <button
                    key={opt.value}
                    type="button"
                    onClick={() => {
                      setTargetType(opt.value);
                      setResult(null);
                      setNotice(null);
                      setError(null);
                    }}
                    className={`pb-2 text-[14px] transition-colors duration-150 border-b-2 -mb-px ${
                      active
                        ? "border-accent text-[#0A0A0A] font-medium"
                        : "border-transparent text-[#737373] hover:text-[#171717]"
                    }`}
                  >
                    {opt.label}
                  </button>
                );
              })}
            </div>

            <label className="flex items-center justify-between gap-4 rounded-md border border-dashed border-[#D4D4D4] bg-[#FAFAFA] px-4 py-4 cursor-pointer transition-colors duration-150 hover:border-accent">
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
              <div className="flex items-center gap-2 min-w-0 text-[14px] text-[#171717]">
                <FileUp size={16} strokeWidth={1.5} className="text-accent shrink-0" />
                <span className="truncate">
                  {file ? file.name : "选择图片或扫描 PDF"}
                </span>
              </div>
              <span className="text-[12px] text-[#737373] shrink-0">
                PNG · JPG · PDF
              </span>
            </label>

            <div className="flex justify-end">
              <button
                type="submit"
                disabled={!file || analyzing}
                className="btn-primary"
              >
                <ScanLine size={14} strokeWidth={1.5} />
                <span>{analyzing ? "识别中..." : "识别预览"}</span>
              </button>
            </div>
          </form>

          {error && <NoticeBanner tone="error" message={error} />}
          {notice && <NoticeBanner tone="success" message={notice} />}

          {result && (
            <div className="space-y-4 border-t border-[#EFEFEF] pt-6">
              <div className="flex items-center justify-between text-[12px] text-[#737373]">
                <span className="font-mono">
                  {result.model || result.provider}
                </span>
                <span>待确认</span>
              </div>

              {result.warning && (
                <div className="border-l-2 border-[#737373] pl-4 py-2 flex items-start gap-2 text-[12px] text-[#525252]">
                  <AlertTriangle size={14} strokeWidth={1.5} className="shrink-0 mt-[2px]" />
                  <span>{result.warning}</span>
                </div>
              )}

              {result.target_type === "reagent_label" && (
                <form onSubmit={handleConfirmReagent} className="space-y-4">
                  <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                    <div className="space-y-2 md:col-span-2">
                      <div className="flex justify-between text-[12px] text-[#737373]">
                        <span>试剂名称</span>
                        {confidenceLabel("name") && (
                          <span className="font-mono text-accent">
                            {confidenceLabel("name")}
                          </span>
                        )}
                      </div>
                      <input
                        value={rName}
                        onChange={(e) => setRName(e.target.value)}
                        required
                        className="control-input"
                      />
                    </div>

                    <div className="space-y-2">
                      <div className="flex justify-between text-[12px] text-[#737373]">
                        <span>CAS</span>
                        {confidenceLabel("cas") && (
                          <span className="font-mono text-accent">
                            {confidenceLabel("cas")}
                          </span>
                        )}
                      </div>
                      <input
                        value={rCas}
                        onChange={(e) => setRCas(e.target.value)}
                        className="control-input font-mono"
                      />
                    </div>

                    <div className="space-y-2">
                      <div className="flex justify-between text-[12px] text-[#737373]">
                        <span>批号</span>
                        {confidenceLabel("lot") && (
                          <span className="font-mono text-accent">
                            {confidenceLabel("lot")}
                          </span>
                        )}
                      </div>
                      <input
                        value={rLot}
                        onChange={(e) => setRLot(e.target.value)}
                        className="control-input font-mono"
                      />
                    </div>

                    <div className="space-y-2">
                      <div className="flex justify-between text-[12px] text-[#737373]">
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
                        className="control-input"
                      />
                    </div>

                    <div className="grid grid-cols-2 gap-2">
                      <div className="space-y-2">
                        <span className="block text-[12px] text-[#737373]">数量</span>
                        <input
                          value={rQty}
                          onChange={(e) => setRQty(e.target.value)}
                          type="number"
                          step="any"
                          className="control-input"
                        />
                      </div>
                      <div className="space-y-2">
                        <span className="block text-[12px] text-[#737373]">单位</span>
                        <input
                          value={rUnit}
                          onChange={(e) => setRUnit(e.target.value)}
                          placeholder="mL / g"
                          className="control-input"
                        />
                      </div>
                    </div>

                    <div className="space-y-2">
                      <span className="block text-[12px] text-[#737373]">存储温度</span>
                      <input
                        value={rTemp}
                        onChange={(e) => setRTemp(e.target.value)}
                        placeholder="-20C / 4C"
                        className="control-input"
                      />
                    </div>

                    <div className="space-y-2">
                      <span className="block text-[12px] text-[#737373]">有效期</span>
                      <input
                        value={rExpiry}
                        onChange={(e) => setRExpiry(e.target.value)}
                        placeholder="YYYY-MM"
                        className="control-input font-mono"
                      />
                    </div>

                    <div className="space-y-2 md:col-span-2">
                      <span className="block text-[12px] text-[#737373]">危化备注</span>
                      <input
                        value={rHazard}
                        onChange={(e) => setRHazard(e.target.value)}
                        className="control-input"
                      />
                    </div>
                  </div>

                  <div className="flex justify-end gap-2 pt-2">
                    <button
                      type="button"
                      onClick={onClose}
                      className="btn-secondary"
                    >
                      取消
                    </button>
                    <button
                      type="submit"
                      disabled={saving || !rName.trim()}
                      className="btn-primary"
                    >
                      {saving ? "写入中..." : "确认入库"}
                    </button>
                  </div>
                </form>
              )}

              {result.target_type === "instrument_readout" && (
                <div className="space-y-4">
                  <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                    <div className="space-y-2">
                      <span className="block text-[12px] text-[#737373]">仪器</span>
                      <input
                        value={iInstrument}
                        onChange={(e) => setIInstrument(e.target.value)}
                        className="control-input"
                      />
                    </div>
                    <div className="space-y-2">
                      <span className="block text-[12px] text-[#737373]">指标</span>
                      <input
                        value={iMetric}
                        onChange={(e) => setIMetric(e.target.value)}
                        className="control-input"
                      />
                    </div>
                    <div className="space-y-2">
                      <span className="block text-[12px] text-[#737373]">数值</span>
                      <input
                        value={iValue}
                        onChange={(e) => setIValue(e.target.value)}
                        className="control-input font-mono"
                      />
                    </div>
                    <div className="space-y-2">
                      <span className="block text-[12px] text-[#737373]">单位</span>
                      <input
                        value={iUnit}
                        onChange={(e) => setIUnit(e.target.value)}
                        className="control-input"
                      />
                    </div>
                    <div className="space-y-2 md:col-span-2">
                      <span className="block text-[12px] text-[#737373]">记录时间</span>
                      <input
                        value={iRecordedAt}
                        onChange={(e) => setIRecordedAt(e.target.value)}
                        className="control-input font-mono"
                      />
                    </div>
                  </div>
                  <div className="flex justify-end">
                    <button
                      type="button"
                      onClick={handleCopyReadout}
                      className="btn-primary"
                    >
                      <Copy size={14} strokeWidth={1.5} />
                      <span>复制 JSON</span>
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
                    className="control-textarea font-mono text-[12px]"
                  />
                  <div className="flex justify-end gap-2">
                    <button
                      type="button"
                      onClick={onClose}
                      className="btn-secondary"
                    >
                      取消
                    </button>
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
                        className="btn-primary"
                      >
                        填入精读
                      </button>
                    )}
                  </div>
                </div>
              )}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
