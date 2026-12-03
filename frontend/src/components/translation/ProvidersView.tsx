"use client";

import { useCallback, useEffect, useState } from "react";
import { Lock } from "lucide-react";
import { ApiErrorBanner } from "@/components/common/ApiErrorBanner";
import { PageHeader } from "@/components/common/PageHeader";
import { ProviderCard } from "@/components/translation/ProviderCard";
import { Skeleton } from "@/components/ui/skeleton";
import { providersService } from "@/services/providers.service";
import type { AIProvider } from "@/types";

export function ProvidersView() {
  const [providers, setProviders] = useState<AIProvider[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadProviders = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const list = await providersService.list();
      setProviders(list);
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Impossible de charger les moteurs IA."
      );
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadProviders();
  }, [loadProviders]);

  const handleUpdated = (updated: AIProvider) => {
    setProviders((prev) =>
      prev.map((item) =>
        item.provider_name === updated.provider_name ? updated : item
      )
    );
  };

  return (
    <div className="space-y-6">
      <PageHeader
        title="Moteurs IA"
        description="Configurez vos fournisseurs de traduction (Google Gemini, OpenAI, Anthropic Claude) de façon indépendante selon le Provider Pattern."
      />

      {error && <ApiErrorBanner message={error} onRetry={loadProviders} />}

      {/* Security guarantee */}
      <div className="flex items-start gap-3 rounded-lg border border-border bg-card/80 px-4 py-3 text-xs text-muted-foreground">
        <Lock className="mt-0.5 h-4 w-4 shrink-0 text-primary" />
        <p className="leading-relaxed">
          <span className="font-medium text-foreground">
            Stockage chiffré côté serveur :
          </span>{" "}
          vos clés API sont chiffrées avec Fernet (`ENCRYPTION_KEY`) dans PostgreSQL et ne sont jamais renvoyées en clair au navigateur. Seul un aperçu masqué est affiché dans l&apos;interface.
        </p>
      </div>

      {/* Providers grid */}
      <div className="grid grid-cols-1 gap-5 lg:grid-cols-3">
        {loading
          ? Array.from({ length: 3 }).map((_, idx) => (
              <Skeleton key={idx} className="h-[320px] rounded-lg" />
            ))
          : providers.map((provider) => (
              <ProviderCard
                key={provider.provider_name}
                provider={provider}
                onUpdated={handleUpdated}
              />
            ))}
      </div>
    </div>
  );
}
