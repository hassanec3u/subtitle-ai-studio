import { API_BASE_URL, apiFetch } from "@/lib/api-client";
import type {
  AnalyticsOverview,
  AnalyticsPeriod,
  BackfillLegacyResponse,
} from "@/types";

export const analyticsService = {
  getOverview: (params: {
    period?: AnalyticsPeriod;
    model?: string;
    series_id?: string;
    include_estimated?: boolean;
  } = {}) => {
    const query = new URLSearchParams();
    if (params.period) query.set("period", params.period);
    if (params.model && params.model !== "all") query.set("model", params.model);
    if (params.series_id) query.set("series_id", params.series_id);
    if (params.include_estimated !== undefined) {
      query.set("include_estimated", String(params.include_estimated));
    }
    const qs = query.toString();
    return apiFetch<AnalyticsOverview>(`/analytics/overview${qs ? `?${qs}` : ""}`);
  },

  backfillLegacy: () =>
    apiFetch<BackfillLegacyResponse>("/analytics/backfill-legacy", {
      method: "POST",
    }),

  clearLogs: (onlyEstimated = true) =>
    apiFetch<{ deleted: number }>(
      `/analytics/logs?only_estimated=${String(onlyEstimated)}`,
      { method: "DELETE" }
    ),

  getExportCsvUrl: (params: {
    period?: AnalyticsPeriod;
    model?: string;
    include_estimated?: boolean;
  } = {}) => {
    const query = new URLSearchParams();
    if (params.period) query.set("period", params.period);
    if (params.model && params.model !== "all") query.set("model", params.model);
    if (params.include_estimated !== undefined) {
      query.set("include_estimated", String(params.include_estimated));
    }
    const qs = query.toString();
    return `${API_BASE_URL}/analytics/export-csv${qs ? `?${qs}` : ""}`;
  },
};
