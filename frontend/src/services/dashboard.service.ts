import { apiFetch } from "@/lib/api-client";
import type { DashboardSummary, HealthResponse } from "@/types";

export const dashboardService = {
  getHealth: () => apiFetch<HealthResponse>("/health"),
  getSummary: () => apiFetch<DashboardSummary>("/dashboard/summary"),
};
