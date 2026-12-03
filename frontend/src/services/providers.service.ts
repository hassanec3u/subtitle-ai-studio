import { apiFetch } from "@/lib/api-client";
import type {
  AIProvider,
  AIProviderTestResult,
  AIProviderUpdateInput,
} from "@/types";

export const providersService = {
  list: () => apiFetch<AIProvider[]>("/providers"),
  update: (providerName: string, payload: AIProviderUpdateInput) =>
    apiFetch<AIProvider>(`/providers/${providerName}`, {
      method: "PUT",
      body: JSON.stringify(payload),
    }),
  toggle: (providerName: string, active: boolean) =>
    apiFetch<AIProvider>(`/providers/${providerName}/toggle`, {
      method: "PATCH",
      body: JSON.stringify({ active }),
    }),
  testConnection: (providerName: string) =>
    apiFetch<AIProviderTestResult>(`/providers/${providerName}/test`, {
      method: "POST",
    }),
  refreshModels: (providerName: string) =>
    apiFetch<AIProvider>(`/providers/${providerName}/refresh-models`, {
      method: "POST",
    }),
};
