export type ProjectSourceType = "srt" | "video";

export type ProjectStatus = "pending" | "processing" | "completed" | "error";

export type TranslationStyle = "natural" | "faithful" | "cinematic";

export type TranslationRegister = "casual" | "neutral" | "formal";

export type JobType =
  | "srt_parse"
  | "audio_extract"
  | "transcription"
  | "translation"
  | "export";

export type JobStatus = "queued" | "running" | "completed" | "failed" | "cancelled";

export interface HealthResponse {
  status: "ok" | "degraded";
  service: string;
  environment: string;
  phase: string;
  database: "connected" | "disconnected";
}

export interface Project {
  id: string;
  series_id?: string | null;
  series_name?: string | null;
  episode_number?: number | null;
  is_linked_library?: boolean;
  prev_episode_id?: string | null;
  prev_episode_name?: string | null;
  next_episode_id?: string | null;
  next_episode_name?: string | null;
  name: string;
  source_file: string;
  source_type: ProjectSourceType;
  source_language: string;
  target_language: string;
  ai_provider: string;
  translation_style: TranslationStyle;
  translation_register: TranslationRegister;
  translation_bible: string;
  status: ProjectStatus;
  subtitle_count: number;
  translated_count: number;
  created_at: string;
  updated_at: string;
}

export interface ProjectCreateInput {
  name: string;
  source_file: string;
  source_type: ProjectSourceType;
  source_language: string;
  target_language: string;
  ai_provider: string;
  translation_style: TranslationStyle;
  translation_register: TranslationRegister;
}

export interface ProjectUpdateInput {
  name?: string;
  source_language?: string;
  target_language?: string;
  ai_provider?: string;
  translation_style?: TranslationStyle;
  translation_register?: TranslationRegister;
  translation_bible?: string;
}

export interface DashboardStats {
  total_projects: number;
  translated_files: number;
  pending_projects: number;
  processing_projects: number;
  completed_projects: number;
  error_projects: number;
  configured_providers: number;
}

export interface DashboardSummary {
  stats: DashboardStats;
  recent_projects: Project[];
}

export interface AIProvider {
  provider_name: string;
  display_name: string;
  vendor: string;
  description: string;
  active: boolean;
  has_api_key: boolean;
  masked_api_key: string | null;
  default_model: string;
  selected_model: string;
  available_models: string[];
  supports_transcription: boolean;
  configuration: Record<string, unknown>;
  connection_status: "unconfigured" | "key_saved" | "disabled" | "key_error" | string;
  docs_url: string;
  updated_at: string | null;
}

export interface AIProviderUpdateInput {
  api_key?: string;
  clear_api_key?: boolean;
  active?: boolean;
  selected_model?: string;
  configuration?: Record<string, unknown>;
}

export interface AIProviderTestResult {
  provider_name: string;
  ok: boolean;
  status: string;
  message: string;
  phase_notice: string | null;
}

export interface ProcessingJob {
  id: string;
  project_id: string;
  project_name: string | null;
  job_type: JobType;
  status: JobStatus;
  progress: number;
  error_message: string | null;
  created_at: string;
  updated_at: string;
}

export interface AppSettings {
  default_source_language: string;
  default_target_language: string;
  default_ai_provider: string;
  default_translation_style: TranslationStyle;
  default_translation_register: TranslationRegister;
  system_prompt: string;
  max_chars_per_line: number;
  batch_size: number;
  autosave_interval_seconds: number;
  updated_at: string;
}

export type AppSettingsUpdateInput = Partial<Omit<AppSettings, "updated_at">>;

export interface LocalSrtCuePreview {
  sequence: number;
  startTime: string;
  endTime: string;
  text: string;
  validTiming: boolean;
}

export interface LocalSrtInspection {
  fileName: string;
  fileSize: number;
  totalCues: number;
  invalidTimings: number;
  detectedLanguage: string;
  previewCues: LocalSrtCuePreview[];
  errors: string[];
}

export type ReviewStatus =
  | "untranslated"
  | "draft"
  | "needs_review"
  | "approved";

export interface SubtitleEntry {
  id: string;
  project_id: string;
  sequence_number: number;
  start_time: number;
  end_time: number;
  start_timecode: string;
  end_timecode: string;
  duration_ms: number;
  original_text: string;
  translated_text: string;
  review_status: ReviewStatus;
  has_overlap: boolean;
  max_line_length: number;
  chars_per_second: number;
}

export interface SubtitleStats {
  total_cues: number;
  translated_cues: number;
  needs_review_cues: number;
  approved_cues: number;
  overlap_count: number;
  long_line_count: number;
  empty_original_count: number;
  total_duration_ms: number;
  max_chars_threshold: number;
}

export interface SubtitleListResponse {
  project: Project;
  stats: SubtitleStats;
  items: SubtitleEntry[];
  filtered_count: number;
}

export interface SubtitleEntryUpdateInput {
  original_text?: string;
  translated_text?: string;
  start_timecode?: string;
  end_timecode?: string;
  review_status?: ReviewStatus;
}

export interface TimingShiftInput {
  offset_ms: number;
  entry_ids?: string[];
  from_sequence?: number;
  to_sequence?: number;
}

export interface TimingShiftResponse {
  updated_count: number;
  offset_ms: number;
  overlap_count: number;
}

export interface SrtImportResponse {
  project: Project;
  subtitle_count: number;
  detected_language: string;
  encoding_used: string;
  overlap_count: number;
  total_duration_ms: number;
  warnings: string[];
}

export interface SubtitleTrack {
  stream_index: number;
  subtitle_index: number;
  codec_name: string;
  language: string | null;
  title: string | null;
  is_text_based: boolean;
  is_default: boolean;
}

export interface VideoImportResponse {
  project: Project;
  subtitle_count: number;
  subtitle_source: "embedded" | "manual_srt" | "none" | string;
  detected_language: string;
  overlap_count: number;
  total_duration_ms: number;
  file_size_bytes: number;
  selected_track: SubtitleTrack | null;
  available_tracks: SubtitleTrack[];
  warnings: string[];
}

export interface SubtitleReplaceInput {
  find_text: string;
  replace_text: string;
  field: "translated_text" | "original_text";
  case_sensitive?: boolean;
}

export interface SubtitleReplaceResponse {
  updated_cues: number;
  total_replacements: number;
}

export type ExportFormat = "srt" | "vtt";
export type ExportTrack = "translated" | "original" | "bilingual";
export type VideoExportContainer = "mkv" | "mp4";

export type StreamingMode = "direct" | "cached" | "live_transcode";

export interface MediaStreamInfo {
  video_codec: string | null;
  video_pix_fmt: string | null;
  audio_codec: string | null;
  duration_ms: number;
  file_size_bytes: number;
  is_10bit: boolean;
  streaming_mode: StreamingMode;
}

export interface VideoSoftSubExportResponse {
  filename: string;
  container: VideoExportContainer;
  file_size_bytes: number;
  subtitle_tracks_added: number;
  download_url: string;
}

export interface SaveSiblingSrtResponse {
  filename: string;
  relative_path: string;
  host_display_path: string;
  exported_cues: number;
}

export interface ExportCheckItem {
  key: string;
  label: string;
  passed: boolean;
  severity: "ok" | "warning" | "error";
  detail: string;
}

export interface ExportCheckReport {
  valid: boolean;
  can_export: boolean;
  format: ExportFormat;
  track: ExportTrack;
  filename: string;
  total_cues: number;
  exported_cues: number;
  empty_cues: number;
  untranslated_cues: number;
  overlap_count: number;
  out_of_order_count: number;
  invalid_timing_count: number;
  encoding: string;
  checks: ExportCheckItem[];
  warnings: string[];
  errors: string[];
  preview: string;
}

export interface ModelCostEstimate {
  provider_name: string;
  provider_label: string;
  model: string;
  tier: "eco" | "balanced" | "cinema" | "premium" | string;
  notes: string;
  pricing_known: boolean;
  provider_active: boolean;
  is_selected: boolean;
  input_price_per_1m: number;
  output_price_per_1m: number;
  input_tokens: number;
  output_tokens: number;
  estimated_cost_usd: number;
  estimated_cost_eur: number;
  estimated_cost_cached_usd: number;
  estimated_cost_cached_eur: number;
  estimated_duration_seconds: number;
}

export interface ProjectCostEstimate {
  project_id: string;
  project_name: string;
  mode: "resume" | "all";
  use_two_pass: boolean;
  has_existing_bible: boolean;
  includes_pass1_bible: boolean;
  total_cues: number;
  translated_cues: number;
  cues_to_translate: number;
  batch_size: number;
  batch_count: number;
  total_source_chars: number;
  pass1_input_tokens: number;
  pass1_output_tokens: number;
  pass2_input_tokens: number;
  pass2_output_tokens: number;
  selected: ModelCostEstimate;
  comparisons: ModelCostEstimate[];
}

export interface Series {
  id: string;
  name: string;
  description: string;
  source_language: string;
  target_language: string;
  translation_style: TranslationStyle;
  translation_register: TranslationRegister;
  translation_bible: string;
  library_folder: string | null;
  episode_count: number;
  completed_episodes: number;
  total_cues: number;
  translated_cues: number;
  created_at: string;
  updated_at: string;
}

export interface SeriesDetail extends Series {
  episodes: Project[];
}

export interface SeriesTranslateResponse {
  series_id: string;
  queued_count: number;
  skipped_count: number;
  job_ids: string[];
  messages: string[];
}

export interface SeriesBatchUploadResponse {
  series: SeriesDetail;
  imported_count: number;
  warnings: string[];
}

export interface LibraryEntry {
  name: string;
  relative_path: string;
  is_dir: boolean;
  size_bytes: number;
  video_count: number;
  srt_count: number;
  has_sibling_srt: boolean;
  sibling_srt_name: string | null;
  already_imported_project_id: string | null;
  already_imported_series_id: string | null;
}

export interface LibraryBrowseResponse {
  available: boolean;
  host_display_path: string;
  current_path: string;
  parent_path: string | null;
  entries: LibraryEntry[];
}

export type AnalyticsPeriod = "all" | "7d" | "30d" | "90d";

export interface AnalyticsSummaryKPI {
  total_cost_usd: number;
  total_cost_eur: number;
  exact_cost_usd: number;
  estimated_cost_usd: number;
  cache_savings_usd: number;
  cache_savings_eur: number;
  total_tokens: number;
  prompt_tokens: number;
  uncached_prompt_tokens: number;
  cached_tokens: number;
  completion_tokens: number;
  reasoning_tokens: number;
  cache_hit_rate_pct: number;
  total_calls: number;
  total_cues: number;
  avg_cost_per_1k_cues_usd: number;
  avg_tokens_per_cue: number;
  avg_latency_ms: number;
}

export interface DailyUsagePoint {
  date: string;
  calls: number;
  cues: number;
  prompt_tokens: number;
  cached_tokens: number;
  completion_tokens: number;
  total_tokens: number;
  cost_usd: number;
  cost_eur: number;
}

export interface ModelUsageBreakdown {
  model: string;
  calls: number;
  cues: number;
  prompt_tokens: number;
  cached_tokens: number;
  completion_tokens: number;
  reasoning_tokens: number;
  total_tokens: number;
  cost_usd: number;
  cost_eur: number;
  cache_savings_usd: number;
  share_pct: number;
  input_per_1m: number;
  output_per_1m: number;
  cached_input_per_1m: number | null;
}

export interface OperationUsageBreakdown {
  operation: string;
  label: string;
  calls: number;
  cues: number;
  total_tokens: number;
  cost_usd: number;
  cost_eur: number;
  share_pct: number;
}

export interface ProjectUsageBreakdown {
  project_id: string | null;
  project_name: string;
  series_id: string | null;
  series_name: string | null;
  models: string[];
  calls: number;
  cues: number;
  prompt_tokens: number;
  cached_tokens: number;
  completion_tokens: number;
  total_tokens: number;
  cost_usd: number;
  cost_eur: number;
  cache_savings_usd: number;
  is_estimated_only: boolean;
  last_activity: string;
}

export interface SeriesUsageBreakdown {
  series_id: string | null;
  series_name: string;
  episode_count: number;
  calls: number;
  cues: number;
  total_tokens: number;
  cached_tokens: number;
  cost_usd: number;
  cost_eur: number;
  avg_cost_per_episode_usd: number;
}

export interface TokenUsageCall {
  id: string;
  project_id: string | null;
  project_name: string;
  series_id: string | null;
  series_name: string | null;
  provider: string;
  model: string;
  operation: string;
  operation_label: string;
  cues_count: number;
  prompt_tokens: number;
  cached_tokens: number;
  completion_tokens: number;
  reasoning_tokens: number;
  total_tokens: number;
  cost_usd: number;
  cost_eur: number;
  cache_savings_usd: number;
  duration_ms: number;
  is_estimated: boolean;
  created_at: string;
}

export interface AnalyticsOverview {
  period: AnalyticsPeriod;
  usd_to_eur: number;
  summary: AnalyticsSummaryKPI;
  daily: DailyUsagePoint[];
  by_model: ModelUsageBreakdown[];
  by_operation: OperationUsageBreakdown[];
  by_series: SeriesUsageBreakdown[];
  by_project: ProjectUsageBreakdown[];
  recent_calls: TokenUsageCall[];
  available_models: string[];
  untracked_legacy_projects: number;
  has_estimated_rows: boolean;
}

export interface BackfillLegacyResponse {
  backfilled_projects: number;
  estimated_total_usd: number;
  estimated_total_eur: number;
}
