import { apiFetch } from "@/lib/api-client";
import type { JobStatus, ProcessingJob } from "@/types";

export const jobsService = {
  list: (params?: {
    status?: JobStatus | "all";
    project_id?: string;
    limit?: number;
  }) => {
    const query = new URLSearchParams();
    if (params?.status && params.status !== "all") {
      query.set("status", params.status);
    }
    if (params?.project_id) {
      query.set("project_id", params.project_id);
    }
    if (params?.limit !== undefined) {
      query.set("limit", String(params.limit));
    }
    const qs = query.toString();
    return apiFetch<ProcessingJob[]>(`/jobs${qs ? `?${qs}` : ""}`);
  },
  remove: (jobId: string) =>
    apiFetch<void>(`/jobs/${jobId}`, {
      method: "DELETE",
    }),
  clearFinished: () =>
    apiFetch<{ deleted_count: number }>("/jobs", {
      method: "DELETE",
    }),
};
