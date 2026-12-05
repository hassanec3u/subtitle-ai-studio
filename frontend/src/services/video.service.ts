import { API_BASE_URL, ApiError, apiFetch } from "@/lib/api-client";
import type {
  MediaStreamInfo,
  SubtitleTrack,
  TranslationRegister,
  TranslationStyle,
  VideoImportResponse,
} from "@/types";

export const videoService = {
  getMediaUrl: (projectId: string, startSeconds?: number) => {
    const base = `${API_BASE_URL}/projects/${projectId}/media`;
    if (startSeconds && startSeconds > 0.1) {
      return `${base}?start=${startSeconds.toFixed(2)}`;
    }
    return base;
  },

  getMediaInfo: (projectId: string) =>
    apiFetch<MediaStreamInfo>(`/projects/${projectId}/media/info`),

  listSubtitleTracks: (projectId: string) =>
    apiFetch<SubtitleTrack[]>(`/projects/${projectId}/subtitle-tracks`),

  extractTrack: (projectId: string, subtitleIndex: number) =>
    apiFetch<VideoImportResponse>(`/projects/${projectId}/extract-track`, {
      method: "POST",
      body: JSON.stringify({ subtitle_index: subtitleIndex }),
    }),

  importVideo: (
    params: {
      file: File;
      srt_file?: File | null;
      name: string;
      source_language: string;
      target_language: string;
      ai_provider: string;
      translation_style: TranslationStyle;
      translation_register: TranslationRegister;
    },
    onUploadProgress?: (percent: number) => void
  ): Promise<VideoImportResponse> => {
    return new Promise((resolve, reject) => {
      const formData = new FormData();
      formData.append("file", params.file);
      if (params.srt_file) {
        formData.append("srt_file", params.srt_file);
      }
      formData.append("name", params.name);
      formData.append("source_language", params.source_language);
      formData.append("target_language", params.target_language);
      formData.append("ai_provider", params.ai_provider);
      formData.append("translation_style", params.translation_style);
      formData.append("translation_register", params.translation_register);

      const xhr = new XMLHttpRequest();
      xhr.open("POST", `${API_BASE_URL}/projects/import-video`);

      xhr.upload.onprogress = (event) => {
        if (event.lengthComputable && onUploadProgress) {
          const pct = Math.min(100, Math.round((event.loaded / event.total) * 100));
          onUploadProgress(pct);
        }
      };

      xhr.onerror = () => {
        reject(
          new ApiError(
            0,
            "Erreur réseau pendant l'envoi de la vidéo vers FastAPI."
          )
        );
      };

      xhr.onload = () => {
        let parsed: unknown = null;
        try {
          parsed = JSON.parse(xhr.responseText);
        } catch {
          parsed = xhr.responseText;
        }

        if (xhr.status >= 200 && xhr.status < 300) {
          resolve(parsed as VideoImportResponse);
        } else {
          const detail =
            typeof parsed === "object" && parsed !== null && "detail" in parsed
              ? String((parsed as { detail: unknown }).detail)
              : `Erreur serveur (${xhr.status})`;
          reject(new ApiError(xhr.status, detail));
        }
      };

      xhr.send(formData);
    });
  },
};
