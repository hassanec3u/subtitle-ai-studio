import { API_BASE_URL, apiFetch } from "@/lib/api-client";
import type {
  ExportCheckReport,
  ExportFormat,
  ExportTrack,
  ProcessingJob,
  ProjectCostEstimate,
  ReviewStatus,
  SrtImportResponse,
  SubtitleEntry,
  SubtitleEntryUpdateInput,
  SubtitleListResponse,
  SubtitleReplaceInput,
  SubtitleReplaceResponse,
  TimingShiftInput,
  TimingShiftResponse,
  TranslationRegister,
  TranslationStyle,
  VideoExportContainer,
  VideoSoftSubExportResponse,
} from "@/types";

export const subtitlesService = {
  importSrt: (params: {
    file: File;
    name: string;
    source_language: string;
    target_language: string;
    ai_provider: string;
    translation_style: TranslationStyle;
    translation_register: TranslationRegister;
  }) => {
    const formData = new FormData();
    formData.append("file", params.file);
    formData.append("name", params.name);
    formData.append("source_language", params.source_language);
    formData.append("target_language", params.target_language);
    formData.append("ai_provider", params.ai_provider);
    formData.append("translation_style", params.translation_style);
    formData.append("translation_register", params.translation_register);

    return apiFetch<SrtImportResponse>("/projects/import-srt", {
      method: "POST",
      body: formData,
    });
  },

  attachSrt: (projectId: string, file: File) => {
    const formData = new FormData();
    formData.append("file", file);
    return apiFetch<SrtImportResponse>(`/projects/${projectId}/subtitles/import-srt`, {
      method: "POST",
      body: formData,
    });
  },

  list: (
    projectId: string,
    params?: {
      search?: string;
      review_status?: ReviewStatus | "all";
      only_issues?: boolean;
      offset?: number;
      limit?: number;
    }
  ) => {
    const query = new URLSearchParams();
    if (params?.search?.trim()) query.set("search", params.search.trim());
    if (params?.review_status && params.review_status !== "all") {
      query.set("review_status", params.review_status);
    }
    if (params?.only_issues) query.set("only_issues", "true");
    if (params?.offset !== undefined) query.set("offset", String(params.offset));
    if (params?.limit !== undefined) query.set("limit", String(params.limit));

    const qs = query.toString();
    return apiFetch<SubtitleListResponse>(
      `/projects/${projectId}/subtitles${qs ? `?${qs}` : ""}`
    );
  },

  updateEntry: (
    projectId: string,
    entryId: string,
    payload: SubtitleEntryUpdateInput
  ) =>
    apiFetch<SubtitleEntry>(`/projects/${projectId}/subtitles/${entryId}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),

  createEntry: (
    projectId: string,
    payload: {
      start_timecode?: string;
      end_timecode?: string;
      start_time?: number;
      end_time?: number;
      original_text?: string;
      translated_text?: string;
    }
  ) =>
    apiFetch<SubtitleEntry>(`/projects/${projectId}/subtitles`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  deleteEntry: (projectId: string, entryId: string) =>
    apiFetch<void>(`/projects/${projectId}/subtitles/${entryId}`, {
      method: "DELETE",
    }),

  shiftTimings: (projectId: string, payload: TimingShiftInput) =>
    apiFetch<TimingShiftResponse>(`/projects/${projectId}/subtitles/shift`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  startTranslation: (
    projectId: string,
    payload: {
      mode?: "resume" | "all";
      ai_provider?: string;
      model?: string;
      use_two_pass?: boolean;
      entry_ids?: string[];
    } = {}
  ) =>
    apiFetch<ProcessingJob>(`/projects/${projectId}/translate`, {
      method: "POST",
      body: JSON.stringify({
        mode: payload.mode ?? "resume",
        use_two_pass: payload.use_two_pass ?? true,
        ...payload,
      }),
    }),

  retranslateEntry: (
    projectId: string,
    entryId: string,
    payload: { ai_provider?: string; model?: string } = {}
  ) =>
    apiFetch<SubtitleEntry>(
      `/projects/${projectId}/subtitles/${entryId}/retranslate`,
      {
        method: "POST",
        body: JSON.stringify(payload),
      }
    ),

  generateBible: (
    projectId: string,
    payload: { ai_provider?: string; model?: string } = {}
  ) =>
    apiFetch<{ translation_bible: string }>(
      `/projects/${projectId}/bible/generate`,
      {
        method: "POST",
        body: JSON.stringify(payload),
      }
    ),

  getCostEstimate: (
    projectId: string,
    params: {
      provider?: string;
      model?: string;
      mode?: "resume" | "all";
      use_two_pass?: boolean;
    } = {}
  ) => {
    const query = new URLSearchParams();
    if (params.provider) query.set("provider", params.provider);
    if (params.model) query.set("model", params.model);
    if (params.mode) query.set("mode", params.mode);
    if (params.use_two_pass !== undefined) {
      query.set("use_two_pass", String(params.use_two_pass));
    }
    const qs = query.toString();
    return apiFetch<ProjectCostEstimate>(
      `/projects/${projectId}/cost-estimate${qs ? `?${qs}` : ""}`
    );
  },

  replaceText: (projectId: string, payload: SubtitleReplaceInput) =>
    apiFetch<SubtitleReplaceResponse>(`/projects/${projectId}/subtitles/replace`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  checkExport: (
    projectId: string,
    params: {
      format: ExportFormat;
      track: ExportTrack;
      fallback_to_original: boolean;
      strip_sdh?: boolean;
    }
  ) => {
    const query = new URLSearchParams({
      format: params.format,
      track: params.track,
      fallback_to_original: String(params.fallback_to_original),
      strip_sdh: String(Boolean(params.strip_sdh)),
    });
    return apiFetch<ExportCheckReport>(
      `/projects/${projectId}/export/check?${query.toString()}`
    );
  },

  getExportDownloadUrl: (
    projectId: string,
    params: {
      format: ExportFormat;
      track: ExportTrack;
      fallback_to_original: boolean;
      strip_sdh?: boolean;
    }
  ) => {
    const query = new URLSearchParams({
      format: params.format,
      track: params.track,
      fallback_to_original: String(params.fallback_to_original),
      strip_sdh: String(Boolean(params.strip_sdh)),
    });
    return `${API_BASE_URL}/projects/${projectId}/export?${query.toString()}`;
  },

  exportVideoSoftSub: (
    projectId: string,
    payload: {
      container: VideoExportContainer;
      track: ExportTrack;
      include_original_track: boolean;
      fallback_to_original: boolean;
      strip_sdh?: boolean;
    }
  ) =>
    apiFetch<VideoSoftSubExportResponse>(`/projects/${projectId}/export/video`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  getVideoExportDownloadUrl: (projectId: string, filename: string) =>
    `${API_BASE_URL}/projects/${projectId}/export/video/download/${encodeURIComponent(filename)}`,

  saveSiblingSrt: (
    projectId: string,
    payload: {
      format: ExportFormat;
      track: ExportTrack;
      fallback_to_original: boolean;
      strip_sdh?: boolean;
    }
  ) =>
    apiFetch<import("@/types").SaveSiblingSrtResponse>(
      `/projects/${projectId}/export/save-sibling-srt`,
      {
        method: "POST",
        body: JSON.stringify(payload),
      }
    ),
};
