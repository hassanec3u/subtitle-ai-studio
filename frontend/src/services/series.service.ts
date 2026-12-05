import { apiFetch } from "@/lib/api-client";
import type {
  Series,
  SeriesBatchUploadResponse,
  SeriesDetail,
  SeriesTranslateResponse,
  TranslationRegister,
  TranslationStyle,
} from "@/types";

export const seriesService = {
  list: (search?: string) => {
    const query = new URLSearchParams();
    if (search?.trim()) query.set("search", search.trim());
    const qs = query.toString();
    return apiFetch<Series[]>(`/series${qs ? `?${qs}` : ""}`);
  },

  get: (seriesId: string) => apiFetch<SeriesDetail>(`/series/${seriesId}`),

  create: (payload: {
    name: string;
    description?: string;
    source_language?: string;
    target_language?: string;
    translation_style?: TranslationStyle;
    translation_register?: TranslationRegister;
    translation_bible?: string;
  }) =>
    apiFetch<SeriesDetail>("/series", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  update: (
    seriesId: string,
    payload: {
      name?: string;
      description?: string;
      source_language?: string;
      target_language?: string;
      translation_style?: TranslationStyle;
      translation_register?: TranslationRegister;
      translation_bible?: string;
    }
  ) =>
    apiFetch<SeriesDetail>(`/series/${seriesId}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),

  delete: (seriesId: string, deleteEpisodes = false) =>
    apiFetch<void>(`/series/${seriesId}?delete_episodes=${deleteEpisodes}`, {
      method: "DELETE",
    }),

  uploadEpisodes: (seriesId: string, files: File[]) => {
    const formData = new FormData();
    for (const file of files) {
      formData.append("files", file);
    }
    return apiFetch<SeriesBatchUploadResponse>(
      `/series/${seriesId}/episodes/upload`,
      {
        method: "POST",
        body: formData,
      }
    );
  },

  translate: (
    seriesId: string,
    payload: {
      mode?: "resume" | "all";
      model?: string;
      use_two_pass?: boolean;
      episode_ids?: string[];
    } = {}
  ) =>
    apiFetch<SeriesTranslateResponse>(`/series/${seriesId}/translate`, {
      method: "POST",
      body: JSON.stringify({
        mode: payload.mode ?? "resume",
        use_two_pass: payload.use_two_pass ?? true,
        ...payload,
      }),
    }),

  generateBible: (
    seriesId: string,
    payload: { model?: string; episode_id?: string } = {}
  ) =>
    apiFetch<{ translation_bible: string }>(
      `/series/${seriesId}/bible/generate`,
      {
        method: "POST",
        body: JSON.stringify(payload),
      }
    ),
};
