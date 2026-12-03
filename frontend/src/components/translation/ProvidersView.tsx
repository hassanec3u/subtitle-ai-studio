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
        title="Moteur IA · OpenAI GPT-6"
        description="Configurez votre clé API OpenAI et choisissez votre modèle GPT-6 par défaut (Luna, Terra, Sol, Astra)."
      />

      {error && <ApiErrorBanner message={error} onRetry={loadProviders} />}

      {/* Security guarantee */}
      <div className="flex items-start gap-3 rounded-lg border border-border bg-card/80 px-4 py-3 text-xs text-muted-foreground">
        <Lock className="mt-0.5 h-4 w-4 shrink-0 text-primary" />
        <p className="leading-relaxed">
          <span className="font-medium text-foreground">
            Stockage chiffré côté serveur :
          </span>{" "}
          votre clé API OpenAI est chiffrée avec Fernet (`ENCRYPTION_KEY`) dans PostgreSQL et n&apos;est jamais renvoyée en clair au navigateur. Seul un aperçu masqué est affiché dans l&apos;interface.
        </p>
      </div>

      {/* Single OpenAI GPT-6 provider card */}
      <div className="max-w-2xl">
        {loading ? (
          <Skeleton className="h-[340px] rounded-lg" />
        ) : (
          providers.map((provider) => (
            <ProviderCard
              key={provider.provider_name}
              provider={provider}
              onUpdated={handleUpdated}
            />
          ))
        )}
      </div>
    </div>
  );
}
