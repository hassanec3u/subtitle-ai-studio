"use client";

import { useEffect, useState } from "react";
import {
  CheckCircle2,
  ExternalLink,
  KeyRound,
  Loader2,
  PlugZap,
  RefreshCw,
  ShieldCheck,
  Trash2,
} from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { Switch } from "@/components/ui/switch";
import { formatRelativeDate } from "@/lib/utils";
import { providersService } from "@/services/providers.service";
import type { AIProvider, AIProviderTestResult } from "@/types";

interface ProviderCardProps {
  provider: AIProvider;
  onUpdated: (updated: AIProvider) => void;
}

const CONNECTION_BADGE: Record<
  string,
  { label: string; variant: "secondary" | "success" | "warning" | "danger" | "info" }
> = {
  unconfigured: { label: "Non configuré", variant: "secondary" },
  key_saved: { label: "Clé chiffrée · Actif", variant: "success" },
  disabled: { label: "Clé chiffrée · Désactivé", variant: "warning" },
  key_error: { label: "Erreur de déchiffrement", variant: "danger" },
};

export function ProviderCard({ provider, onUpdated }: ProviderCardProps) {
  const [apiKeyInput, setApiKeyInput] = useState("");
  const [selectedModel, setSelectedModel] = useState(provider.selected_model);
  const [customModelInput, setCustomModelInput] = useState("");
  const [useCustomModel, setUseCustomModel] = useState(false);
  const [saving, setSaving] = useState(false);
  const [toggling, setToggling] = useState(false);
  const [testing, setTesting] = useState(false);
  const [refreshingModels, setRefreshingModels] = useState(false);
  const [feedback, setFeedback] = useState<{
    tone: "success" | "warning" | "error";
    text: string;
  } | null>(null);
  const [testResult, setTestResult] = useState<AIProviderTestResult | null>(
    null
  );

  useEffect(() => {
    setSelectedModel(provider.selected_model);
  }, [provider.selected_model]);

  const badgeCfg =
    CONNECTION_BADGE[provider.connection_status] ?? CONNECTION_BADGE.unconfigured;

  const effectiveModel =
    useCustomModel && customModelInput.trim()
      ? customModelInput.trim()
      : selectedModel;

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    setSaving(true);
    setFeedback(null);
    setTestResult(null);
    try {
      const payload: {
        api_key?: string;
        selected_model?: string;
        active?: boolean;
      } = {
        selected_model: effectiveModel,
      };
      if (apiKeyInput.trim()) {
        payload.api_key = apiKeyInput.trim();
        if (!provider.has_api_key) {
          payload.active = true;
        }
      }
      const updated = await providersService.update(
        provider.provider_name,
        payload
      );
      onUpdated(updated);
      setApiKeyInput("");
      setCustomModelInput("");
      setUseCustomModel(false);
      setFeedback({
        tone: "success",
        text: `Enregistré (modèle actif : ${updated.selected_model}).`,
      });
    } catch (err) {
      setFeedback({
        tone: "error",
        text:
          err instanceof Error
            ? err.message
            : "Impossible d'enregistrer la configuration.",
      });
    } finally {
      setSaving(false);
    }
  };

  const handleRefreshModels = async () => {
    setRefreshingModels(true);
    setFeedback(null);
    try {
      const updated = await providersService.refreshModels(
        provider.provider_name
      );
      onUpdated(updated);
      setFeedback({
        tone: "success",
        text: `${updated.available_models.length} modèles récupérés en direct depuis ${provider.display_name}.`,
      });
    } catch (err) {
      setFeedback({
        tone: "error",
        text:
          err instanceof Error
            ? err.message
            : "Impossible de récupérer les modèles distants.",
      });
    } finally {
      setRefreshingModels(false);
    }
  };

  const handleClearKey = async () => {
    setSaving(true);
    setFeedback(null);
    setTestResult(null);
    try {
      const updated = await providersService.update(provider.provider_name, {
        clear_api_key: true,
      });
      onUpdated(updated);
      setFeedback({
        tone: "warning",
        text: "Clé API supprimée. Le fournisseur a été désactivé.",
      });
    } catch (err) {
      setFeedback({
        tone: "error",
        text:
          err instanceof Error
            ? err.message
            : "Impossible de supprimer la clé API.",
      });
    } finally {
      setSaving(false);
    }
  };

  const handleToggle = async (nextActive: boolean) => {
    setToggling(true);
    setFeedback(null);
    try {
      const updated = await providersService.toggle(
        provider.provider_name,
        nextActive
      );
      onUpdated(updated);
    } catch (err) {
      setFeedback({
        tone: "error",
        text:
          err instanceof Error
            ? err.message
            : "Impossible de modifier l'état du moteur.",
      });
    } finally {
      setToggling(false);
    }
  };

  const handleTest = async () => {
    setTesting(true);
    setFeedback(null);
    try {
      const result = await providersService.testConnection(
        provider.provider_name
      );
      setTestResult(result);
      if (result.ok) {
        const refreshed = await providersService.list();
        const found = refreshed.find(
          (p) => p.provider_name === provider.provider_name
        );
        if (found) onUpdated(found);
      }
    } catch (err) {
      setFeedback({
        tone: "error",
        text:
          err instanceof Error
            ? err.message
            : "Échec lors de la vérification du moteur IA.",
      });
    } finally {
      setTesting(false);
    }
  };

  return (
    <Card className="flex flex-col justify-between">
      <CardHeader className="border-b border-border pb-4">
        <div className="flex items-start justify-between gap-3">
          <div className="space-y-1">
            <div className="flex flex-wrap items-center gap-2">
              <CardTitle className="text-base">{provider.display_name}</CardTitle>
              <Badge variant={badgeCfg.variant}>{badgeCfg.label}</Badge>
            </div>
            <CardDescription>{provider.description}</CardDescription>
          </div>

          <div className="flex items-center gap-2">
            <Switch
              checked={provider.active}
              disabled={toggling || !provider.has_api_key}
              onCheckedChange={handleToggle}
              aria-label={`Activer ${provider.display_name}`}
            />
          </div>
        </div>
      </CardHeader>

      <CardContent className="space-y-4 pt-5">
        <form onSubmit={handleSave} className="space-y-4">
          {/* API Key Input */}
          <div className="space-y-1.5">
            <div className="flex items-center justify-between">
              <Label htmlFor={`key-${provider.provider_name}`}>Clé API</Label>
              {provider.has_api_key && provider.masked_api_key && (
                <span className="inline-flex items-center gap-1 font-mono text-[11px] text-emerald-400">
                  <ShieldCheck className="h-3 w-3" />
                  {provider.masked_api_key}
                </span>
              )}
            </div>
            <div className="flex gap-2">
              <div className="relative flex-1">
                <KeyRound className="pointer-events-none absolute left-3 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-muted-foreground" />
                <Input
                  id={`key-${provider.provider_name}`}
                  type="password"
                  autoComplete="off"
                  value={apiKeyInput}
                  onChange={(e) => setApiKeyInput(e.target.value)}
                  placeholder={
                    provider.has_api_key
                      ? "Saisir une nouvelle clé pour remplacer…"
                      : "Collez votre clé API secrète…"
                  }
                  className="pl-8 font-mono text-xs"
                />
              </div>
              {provider.has_api_key && (
                <Button
                  type="button"
                  variant="destructive"
                  size="icon"
                  disabled={saving}
                  onClick={handleClearKey}
                  title="Supprimer la clé enregistrée"
                  aria-label={`Supprimer la clé ${provider.display_name}`}
                >
                  <Trash2 className="h-3.5 w-3.5" />
                </Button>
              )}
            </div>
          </div>

          {/* Model Selection + Live Refresh + Custom Model ID */}
          <div className="space-y-2">
            <div className="flex items-center justify-between gap-2">
              <Label>
                Modèle par défaut ({provider.available_models.length})
              </Label>
              <div className="flex items-center gap-2">
                {provider.has_api_key && (
                  <button
                    type="button"
                    disabled={refreshingModels}
                    onClick={handleRefreshModels}
                    className="inline-flex items-center gap-1 text-[11px] text-primary hover:underline disabled:opacity-50"
                  >
                    {refreshingModels ? (
                      <Loader2 className="h-3 w-3 animate-spin" />
                    ) : (
                      <RefreshCw className="h-3 w-3" />
                    )}
                    Synchroniser API
                  </button>
                )}
                <button
                  type="button"
                  onClick={() => setUseCustomModel((prev) => !prev)}
                  className="text-[11px] text-muted-foreground hover:text-foreground"
                >
                  {useCustomModel ? "Liste" : "ID libre"}
                </button>
              </div>
            </div>

            {useCustomModel ? (
              <Input
                value={customModelInput}
                onChange={(e) => setCustomModelInput(e.target.value)}
                placeholder={`Ex. ${provider.default_model}`}
                className="font-mono text-xs"
              />
            ) : (
              <Select value={selectedModel} onValueChange={setSelectedModel}>
                <SelectTrigger className="font-mono text-xs">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent className="max-h-72 overflow-y-auto">
                  {provider.available_models.map((model) => (
                    <SelectItem
                      key={model}
                      value={model}
                      className="font-mono text-xs"
                    >
                      {model}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            )}
          </div>

          {/* Actions */}
          <div className="flex flex-wrap items-center gap-2 pt-1">
            <Button type="submit" size="sm" disabled={saving}>
              {saving ? "Enregistrement…" : "Enregistrer"}
            </Button>
            <Button
              type="button"
              variant="outline"
              size="sm"
              disabled={testing}
              onClick={handleTest}
            >
              <PlugZap className="h-3.5 w-3.5" />
              {testing ? "Vérification…" : "Tester la connexion"}
            </Button>
            <a
              href={provider.docs_url}
              target="_blank"
              rel="noreferrer"
              className="ml-auto inline-flex items-center gap-1 text-xs text-muted-foreground hover:text-foreground"
            >
              Docs API
              <ExternalLink className="h-3 w-3" />
            </a>
          </div>
        </form>

        {/* Feedback banner */}
        {feedback && (
          <div
            className={`rounded-md border px-3 py-2 text-xs ${
              feedback.tone === "success"
                ? "border-emerald-500/25 bg-emerald-500/10 text-emerald-300"
                : feedback.tone === "warning"
                  ? "border-amber-500/25 bg-amber-500/10 text-amber-200"
                  : "border-rose-500/25 bg-rose-500/10 text-rose-300"
            }`}
          >
            {feedback.text}
          </div>
        )}

        {/* Test result banner */}
        {testResult && (
          <div
            className={`space-y-1 rounded-md border px-3 py-2.5 text-xs ${
              testResult.ok
                ? "border-emerald-500/25 bg-emerald-500/10 text-emerald-300"
                : "border-rose-500/25 bg-rose-500/10 text-rose-300"
            }`}
          >
            <div className="flex items-center gap-1.5 font-medium">
              <CheckCircle2 className="h-3.5 w-3.5 shrink-0" />
              <span>{testResult.message}</span>
            </div>
          </div>
        )}

        {provider.updated_at && (
          <p className="font-mono text-[10px] text-muted-foreground/75">
            Mis à jour : {formatRelativeDate(provider.updated_at)}
          </p>
        )}
      </CardContent>
    </Card>
  );
}
