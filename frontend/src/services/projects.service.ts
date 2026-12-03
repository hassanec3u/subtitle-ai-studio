import { apiFetch } from "@/lib/api-client";
import type {
  Project,
  ProjectCreateInput,
  ProjectStatus,
  ProjectUpdateInput,
} from "@/types";

export const projectsService = {
  list: (params?: { status?: ProjectStatus | "all"; search?: string }) => {
    const query = new URLSearchParams();
    if (params?.status && params.status !== "all") {
      query.set("status", params.status);
    }
    if (params?.search?.trim()) {
      query.set("search", params.search.trim());
    }
    const qs = query.toString();
    return apiFetch<Project[]>(`/projects${qs ? `?${qs}` : ""}`);
  },
  get: (id: string) => apiFetch<Project>(`/projects/${id}`),
  create: (payload: ProjectCreateInput) =>
    apiFetch<Project>("/projects", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  update: (id: string, payload: ProjectUpdateInput) =>
    apiFetch<Project>(`/projects/${id}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),
  remove: (id: string) =>
    apiFetch<void>(`/projects/${id}`, {
      method: "DELETE",
    }),
};
