import { apiFetch } from "@/lib/api-client";
import type {
  LibraryBrowseResponse,
  Project,
  SeriesDetail,
  TranslationRegister,
  TranslationStyle,
} from "@/types";

export const libraryService = {
  browse: (path = "") => {
    const query = new URLSearchParams();
    if (path) query.set("path", path);
    const qs = query.toString();
    return apiFetch<LibraryBrowseResponse>(`/library/browse${qs ? `?${qs}` : ""}`);
  },

  createFolder: (parentPath: string, folderName: string) =>
    apiFetch<{ relative_path: string; name: string }>("/library/folders", {
      method: "POST",
      body: JSON.stringify({
        parent_path: parentPath,
        folder_name: folderName,
      }),
    }),

  importFolder: (payload: {
    folder_path: string;
    series_name?: string;
    series_id?: string;
    source_language?: string;
    target_language?: string;
    translation_style?: TranslationStyle;
    translation_register?: TranslationRegister;
  }) =>
    apiFetch<{
      series: SeriesDetail;
      imported_count: number;
      skipped_count: number;
      warnings: string[];
    }>("/library/import-folder", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  importFiles: (payload: {
    file_paths: string[];
    series_id?: string;
    create_series_name?: string;
    source_language?: string;
    target_language?: string;
    translation_style?: TranslationStyle;
    translation_register?: TranslationRegister;
  }) =>
    apiFetch<{
      series: SeriesDetail | null;
      projects: Project[];
      imported_count: number;
      warnings: string[];
    }>("/library/import-files", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
};
