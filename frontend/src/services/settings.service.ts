import { apiFetch } from "@/lib/api-client";
import type { AppSettings, AppSettingsUpdateInput } from "@/types";

export const settingsService = {
  get: () => apiFetch<AppSettings>("/settings"),
  update: (payload: AppSettingsUpdateInput) =>
    apiFetch<AppSettings>("/settings", {
      method: "PUT",
      body: JSON.stringify(payload),
    }),
  resetPrompt: () =>
    apiFetch<AppSettings>("/settings/reset-prompt", {
      method: "POST",
    }),
};
