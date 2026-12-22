export const API_BASE_URL =
  process.env.NEXT_PUBLIC_API_URL?.replace(/\/$/, "") || "http://localhost:8000";

const TOKEN_STORAGE_KEY = "plantlab_auth_token";
const WORKSPACE_STORAGE_KEY = "plantlab_workspace_id";
const LOCAL_SETTINGS_KEY = "plantlab_local_prefs";

export interface LocalClientPrefs {
  llmBaseUrl: string;
  llmApiKey: string;
  llmModel: string;
  visionBaseUrl: string;
  visionModel: string;
  ollamaBaseUrl: string;
  ollamaModel: string;
  ollamaVisionModel: string;
  zoteroLocalApiUrl: string;
  retainPdfDefault: boolean;
}

export const DEFAULT_LOCAL_PREFS: LocalClientPrefs = {
  llmBaseUrl: "",
  llmApiKey: "",
  llmModel: "gpt-4o-mini",
  visionBaseUrl: "",
  visionModel: "qwen2.5-vl",
  ollamaBaseUrl: "",
  ollamaModel: "qwen2.5:7b",
  ollamaVisionModel: "qwen2.5vl",
  zoteroLocalApiUrl: "http://127.0.0.1:23119/api/users/0",
  retainPdfDefault: false,
};

export function getStoredToken(): string | null {
  if (typeof window === "undefined") return null;
  return window.localStorage.getItem(TOKEN_STORAGE_KEY);
}

export function setStoredToken(token: string | null): void {
  if (typeof window === "undefined") return;
  if (token) {
    window.localStorage.setItem(TOKEN_STORAGE_KEY, token);
  } else {
    window.localStorage.removeItem(TOKEN_STORAGE_KEY);
  }
}

export function getStoredWorkspaceId(): string | null {
  if (typeof window === "undefined") return null;
  return window.localStorage.getItem(WORKSPACE_STORAGE_KEY);
}

export function setStoredWorkspaceId(id: string | null): void {
  if (typeof window === "undefined") return;
  if (id) {
    window.localStorage.setItem(WORKSPACE_STORAGE_KEY, id);
  } else {
    window.localStorage.removeItem(WORKSPACE_STORAGE_KEY);
  }
}

export function getLocalPrefs(): LocalClientPrefs {
  if (typeof window === "undefined") return DEFAULT_LOCAL_PREFS;
  try {
    const raw = window.localStorage.getItem(LOCAL_SETTINGS_KEY);
    if (!raw) return DEFAULT_LOCAL_PREFS;
    return { ...DEFAULT_LOCAL_PREFS, ...JSON.parse(raw) };
  } catch {
    return DEFAULT_LOCAL_PREFS;
  }
}

export function saveLocalPrefs(prefs: LocalClientPrefs): void {
  if (typeof window === "undefined") return;
  window.localStorage.setItem(LOCAL_SETTINGS_KEY, JSON.stringify(prefs));
}

function buildHeaders(extra?: Record<string, string>): HeadersInit {
  const headers: Record<string, string> = { ...(extra || {}) };
  const token = getStoredToken();
  const wsId = getStoredWorkspaceId();
  if (token) headers["Authorization"] = `Bearer ${token}`;
  if (wsId) headers["X-Workspace-Id"] = wsId;
  return headers;
}

export async function apiFetch<T>(
  path: string,
  options: RequestInit = {}
): Promise<T> {
  const isFormData =
    typeof FormData !== "undefined" && options.body instanceof FormData;
  const baseHeaders: Record<string, string> = isFormData
    ? {}
    : { "Content-Type": "application/json" };

  const resp = await fetch(`${API_BASE_URL}${path}`, {
    ...options,
    headers: buildHeaders({
      ...baseHeaders,
      ...(options.headers as Record<string, string> | undefined),
    }),
  });

  if (!resp.ok) {
    let detail = `HTTP ${resp.status}`;
    try {
      const body = await resp.json();
      if (body?.detail) {
        detail =
          typeof body.detail === "string"
            ? body.detail
            : JSON.stringify(body.detail);
      }
    } catch {
      // ignore non-JSON error
    }
    throw new Error(detail);
  }

  if (resp.status === 204) {
    return undefined as T;
  }
  return (await resp.json()) as T;
}

// --- API Types ---

export interface HealthInfo {
  status: string;
  auth_mode: "single" | "multi";
  ai_mode: "byok" | "ollama" | "fallback";
  retain_pdf_default: boolean;
  digest_paper_count: number;
  digest_generated_at: string | null;
}

export interface UserOut {
  id: string;
  email: string;
  display_name: string;
}

export interface WorkspaceOut {
  id: string;
  name: string;
  owner_id: string;
}

export interface AuthMeResponse {
  auth_mode: "single" | "multi";
  user: UserOut;
  workspace: WorkspaceOut;
  workspaces: WorkspaceOut[];
}

export interface AuthTokenResponse {
  access_token: string;
  token_type: string;
  user: UserOut;
  workspace: WorkspaceOut;
}

export type AccessMode = "none" | "vpn" | "carsi" | "ezproxy" | "zotero";

export interface InstitutionProfile {
  id: string;
  workspace_id: string;
  access_mode: AccessMode;
  institution_name: string | null;
  ezproxy_template: string | null;
  vpn_portal_url: string | null;
  carsi_idp_hint: string | null;
  zotero_enabled: boolean;
  updated_at: string | null;
  warnings: string[];
}

export interface InstitutionResolveResponse {
  access_mode: AccessMode;
  resolved_url: string | null;
  action_label: string;
  guidance: string;
  warnings: string[];
}

export interface ResearchTopic {
  id: string;
  workspace_id: string;
  name: string;
  keywords: string[];
  species: string[];
  methods: string[];
  gene_ids: string[];
  created_at: string;
}

export interface PaperAccessAction {
  state: "oa_direct" | "preprint_direct" | "institutional_only";
  primary_url: string | null;
  primary_label: string;
  institutional_url: string | null;
  guidance: string | null;
  warnings: string[];
}

export interface DigestPaper {
  id: string;
  title: string;
  abstract: string | null;
  authors: string[];
  venue: string | null;
  published_date: string | null;
  doi: string | null;
  pmid: string | null;
  pmcid: string | null;
  source: string;
  sources: string[];
  species: string[];
  methods: string[];
  gene_ids: string[];
  is_oa: boolean;
  oa_url: string | null;
  preprint_url: string | null;
  publisher_url: string | null;
  access_state: "oa_direct" | "preprint_direct" | "institutional_only";
  relevance_score: number;
  matched_topics: string[];
  access_action: PaperAccessAction;
}

export interface DigestResponse {
  generated_at: string | null;
  sources: string[];
  total: number;
  papers: DigestPaper[];
}

export interface GeneLink {
  gene_id: string;
  species: string;
  links: {
    tair?: string | null;
    ensembl_plants?: string | null;
    plantcare?: string | null;
  };
}

export interface PaperCard {
  id: string;
  workspace_id: string;
  paper_id: string | null;
  title: string;
  doi: string | null;
  research_question: string;
  model_and_materials: string;
  core_methods: string;
  key_findings: string;
  reusable_methods: string[];
  caveats_and_gaps: string;
  detected_gene_ids: GeneLink[];
  extractor_mode: "byok" | "ollama" | "fallback";
  retain_pdf: boolean;
  retained_filename: string | null;
  created_at: string;
}

export interface ProtocolStep {
  id: string;
  step_order: number;
  title: string;
  description: string | null;
  duration_minutes: number;
  instrument_category: string | null;
  reagents_needed: string[];
}

export interface Protocol {
  id: string;
  workspace_id: string;
  title: string;
  source_card_id: string | null;
  summary: string | null;
  steps: ProtocolStep[];
  created_at: string;
}

export interface Reagent {
  id: string;
  workspace_id: string;
  name: string;
  catalog_number: string | null;
  vendor: string | null;
  quantity: number | null;
  unit: string | null;
  storage_location: string | null;
  expiry_date: string | null;
  notes: string | null;
  created_at: string;
}

export interface Instrument {
  id: string;
  workspace_id: string;
  name: string;
  category: string | null;
  location: string | null;
  booking_slot_minutes: number;
  notes: string | null;
  created_at: string;
}

export interface OcrPreviewItem {
  target_type: "reagent" | "instrument";
  name: string;
  catalog_number?: string | null;
  vendor?: string | null;
  quantity?: number | null;
  unit?: string | null;
  storage_location?: string | null;
  expiry_date?: string | null;
  category?: string | null;
  location?: string | null;
  notes?: string | null;
}

export interface OcrPreviewResponse {
  engine: string;
  committed: boolean;
  items: OcrPreviewItem[];
}

export interface ExperimentRun {
  id: string;
  workspace_id: string;
  protocol_id: string | null;
  title: string;
  instrument_id: string | null;
  start_time: string;
  end_time: string;
  status: "planned" | "in_progress" | "completed" | "cancelled";
  notes: string | null;
  created_at: string;
}

// --- V2 Track B: OR-Tools Scheduler & Watch Folder Ingest ---

export interface ScheduledItem {
  step_id: string;
  title: string;
  phase: string;
  day_index: number;
  start_time: string;
  end_time: string;
  wait_end_time: string;
  duration_min: number;
  wait_min: number;
  parallelizable: boolean;
  depends_on: string[];
  instrument_type: string | null;
  instrument_id: string | null;
  instrument_name: string | null;
  overlaps_wait_of: string[];
  carryover: boolean;
}

export interface PrepChecklistItem {
  category: string;
  item: string;
  status: string;
  location: string | null;
  detail: string;
  step_ids: string[];
}

export interface ReagentWarning {
  severity: "missing" | "low_stock" | "expired";
  reagent_name: string;
  required_quantity: number | null;
  required_unit: string | null;
  available_quantity: number | null;
  available_unit: string | null;
  step_ids: string[];
  message: string;
}

export interface InstrumentConflict {
  step_id: string | null;
  step_title: string | null;
  instrument_type: string | null;
  severity: string;
  message: string;
}

export interface SchedulerOptimizeResponse {
  solver: "ortools_cp_sat" | "greedy_fallback";
  status: "optimal" | "feasible" | "infeasible";
  fallback_reason: string | null;
  week_start: string;
  workday_start: string;
  workday_end: string;
  scheduled_items: ScheduledItem[];
  next_week_carryover: ScheduledItem[];
  prep_checklist: PrepChecklistItem[];
  reagent_warnings: ReagentWarning[];
  instrument_conflicts: InstrumentConflict[];
  committed: boolean;
  committed_runs: ExperimentRun[];
}

export interface WatchMetricStats {
  count: number;
  min: number;
  max: number;
  mean: number;
}

export interface WatchIngestRecord {
  id: string;
  workspace_id: string;
  experiment_run_id: string | null;
  linked_run_updated: boolean;
  schema_version: string;
  parser: string;
  instrument_name: string | null;
  instrument_type: string | null;
  source_filename: string;
  file_sha256: string;
  byte_size: number;
  mime_type: string;
  detected_at: string;
  summary_stats: {
    row_count: number;
    sample_count: number;
    target_count: number;
    metrics: Record<string, WatchMetricStats>;
  };
  ai_review: {
    mode: "deterministic" | "byok" | "ollama";
    summary: string;
    highlights: string[];
    created_at: string;
  };
  created_at: string;
}

// --- V2 Track A: Vision OCR, Zotero Local Bridge & Clipper ---

export type OcrTargetType =
  | "reagent_label"
  | "instrument_readout"
  | "scanned_pdf_page";

export type OcrProvider =
  | "openai_compat_vision"
  | "ollama_vision"
  | "manual_fallback";

export interface OcrReagentLabelData {
  name: string | null;
  cas: string | null;
  lot: string | null;
  concentration: string | null;
  qty: number | null;
  unit: string | null;
  storage_temp: string | null;
  expiry: string | null;
  hazard_notes: string | null;
  field_confidence: Record<string, number>;
}

export interface OcrInstrumentReadoutData {
  instrument: string | null;
  metric: string | null;
  value: string | number | null;
  unit: string | null;
  recorded_at: string | null;
  field_confidence: Record<string, number>;
}

export interface OcrScannedPdfData {
  markdown: string;
  text: string;
  field_confidence: Record<string, number>;
}

export interface OcrAnalyzeResponse {
  target_type: OcrTargetType;
  provider: OcrProvider;
  model: string | null;
  committed: boolean;
  filename: string | null;
  warning: string | null;
  data: Record<string, unknown>;
  field_confidence: Record<string, number>;
}

export interface OcrConfirmReagentRequest {
  name: string;
  cas?: string | null;
  lot?: string | null;
  concentration?: string | null;
  qty?: number | null;
  unit?: string | null;
  storage_temp?: string | null;
  expiry?: string | null;
  hazard_notes?: string | null;
  vendor?: string | null;
  catalog_number?: string | null;
  notes?: string | null;
  provider?: string | null;
}

export interface OcrConfirmReagentResponse {
  committed: boolean;
  reagent: Reagent;
}

export interface ZoteroCollection {
  key: string;
  name: string;
  num_items: number;
}

export interface ZoteroAttachment {
  key: string;
  parent_key: string | null;
  filename: string;
  content_type: string;
  file_url: string;
}

export interface ZoteroItem {
  key: string;
  item_type: string;
  title: string;
  authors: string[];
  doi: string | null;
  url: string | null;
  abstract: string | null;
  venue: string | null;
  date: string | null;
  pdf_attachments: ZoteroAttachment[];
}

export interface ZoteroStatusResponse {
  status: "connected" | "zotero_unreachable";
  reachable: boolean;
  base_url: string;
  collections_count: number;
  collections: ZoteroCollection[];
  setup_note: string | null;
  error: string | null;
}

export interface ZoteroItemsResponse {
  status: "connected" | "zotero_unreachable";
  reachable: boolean;
  base_url: string;
  collections: ZoteroCollection[];
  items: ZoteroItem[];
  setup_note: string | null;
  error: string | null;
}

export interface ZoteroImportResponse {
  status: "imported";
  item_key: string;
  used_local_pdf: boolean;
  card: PaperCard;
}
