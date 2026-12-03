"use client";

import { useEffect, useMemo, useState } from "react";
import {
  BarChart3,
  Check,
  Clock,
  Coins,
  Cpu,
  Layers,
  Loader2,
  Sparkles,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { subtitlesService } from "@/services/subtitles.service";
import { cn } from "@/lib/utils";
import type { ModelCostEstimate, ProjectCostEstimate } from "@/types";

interface CostEstimateDialogProps {
  projectId: string;
  aiProvider: string;
  selectedModel: string;
  hasUntranslated: boolean;
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onSelectModel: (providerName: string, model: string) => void;
}

const TIER_META: Record<string, { label: string; className: string }> = {
  eco: {
    label: "Éco",
    className: "border-emerald-500/30 bg-emerald-500/10 text-emerald-300",
  },
  balanced: {
    label: "Équilibré",
    className: "border-sky-500/30 bg-sky-500/10 text-sky-300",
  },
  cinema: {
    label: "Cinéma",
    className: "border-violet-500/30 bg-violet-500/10 text-violet-300",
  },
  premium: {
    label: "Premium",
    className: "border-amber-500/30 bg-amber-500/10 text-amber-300",
  },
};

export function formatUsd(amount: number): string {
  if (amount <= 0) return "0,00 $";
  if (amount < 0.01) return `< 0,01 $`;
  return `${amount.toFixed(2).replace(".", ",")} $`;
}

export function formatEur(amount: number): string {
  if (amount <= 0) return "0,00 €";
  if (amount < 0.01) return `< 0,01 €`;
  return `${amount.toFixed(2).replace(".", ",")} €`;
}

function formatTokens(count: number): string {
  if (count >= 1_000_000) return `${(count / 1_000_000).toFixed(2)}M`;
  if (count >= 1_000) return `${Math.round(count / 1_000)}k`;
  return String(count);
}

function formatEta(seconds: number): string {
  if (seconds <= 0) return "0 s";
  if (seconds < 60) return `~${seconds} s`;
  const mins = Math.floor(seconds / 60);
  const rem = seconds % 60;
  return rem > 0 ? `~${mins} min ${rem} s` : `~${mins} min`;
}

export function CostEstimateDialog({
  projectId,
  aiProvider,
  selectedModel,
  hasUntranslated,
  open,
  onOpenChange,
  onSelectModel,
}: CostEstimateDialogProps) {
  const [mode, setMode] = useState<"resume" | "all">(
    hasUntranslated ? "resume" : "all"
  );
  const [useTwoPass, setUseTwoPass] = useState(true);
  const [onlyActiveProviders, setOnlyActiveProviders] = useState(false);
  const [estimate, setEstimate] = useState<ProjectCostEstimate | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (open) {
      setMode(hasUntranslated ? "resume" : "all");
    }
  }, [open, hasUntranslated]);

  useEffect(() => {
    if (!open) return;
    let cancelled = false;
    setLoading(true);
    setError(null);
    subtitlesService
      .getCostEstimate(projectId, {
        provider: aiProvider,
        model: selectedModel || undefined,
        mode,
        use_two_pass: useTwoPass,
      })
      .then((res) => {
        if (!cancelled) setEstimate(res);
      })
      .catch((err) => {
        if (!cancelled) {
          setError(
            err instanceof Error
              ? err.message
              : "Impossible de calculer l'estimation de coût."
          );
        }
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [open, projectId, aiProvider, selectedModel, mode, useTwoPass]);

  const rows = useMemo(() => {
    if (!estimate) return [];
    if (!onlyActiveProviders) return estimate.comparisons;
    return estimate.comparisons.filter((c) => c.provider_active || c.is_selected);
  }, [estimate, onlyActiveProviders]);

  const maxCost = useMemo(() => {
    const values = rows.map((r) => r.estimated_cost_usd);
    return Math.max(0.01, ...values);
  }, [rows]);

  const handlePickModel = (item: ModelCostEstimate) => {
    onSelectModel(item.provider_name, item.model);
    onOpenChange(false);
  };

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-w-4xl max-h-[88vh] flex flex-col">
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2">
            <BarChart3 className="h-4 w-4 text-primary" />
            Analytique & Estimation de coût · OpenAI GPT-6
          </DialogTitle>
          <DialogDescription>
            Calculé à partir des sous-titres réels de cette vidéo (caractères sources,
            contexte 8+5, taille des lots et Passe 1 Bible).
          </DialogDescription>
        </DialogHeader>

        {/* Controls */}
        <div className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-border bg-secondary/20 px-3 py-2">
          <div className="flex flex-wrap items-center gap-1.5">
            <Button
              size="sm"
              variant={mode === "resume" ? "default" : "outline"}
              className="h-7 text-xs"
              onClick={() => setMode("resume")}
            >
              Lignes restantes
              {estimate ? ` (${estimate.total_cues - estimate.translated_cues})` : ""}
            </Button>
            <Button
              size="sm"
              variant={mode === "all" ? "default" : "outline"}
              className="h-7 text-xs"
              onClick={() => setMode("all")}
            >
              Tout l&apos;épisode
              {estimate ? ` (${estimate.total_cues})` : ""}
            </Button>
          </div>

          <div className="flex flex-wrap items-center gap-3 text-xs text-muted-foreground">
            <label className="inline-flex cursor-pointer items-center gap-1.5">
              <input
                type="checkbox"
                checked={useTwoPass}
                onChange={(e) => setUseTwoPass(e.target.checked)}
                className="h-3.5 w-3.5 rounded border-border accent-primary"
              />
              <span>Inclure Passe 1 (Bible)</span>
            </label>
            <label className="inline-flex cursor-pointer items-center gap-1.5">
              <input
                type="checkbox"
                checked={onlyActiveProviders}
                onChange={(e) => setOnlyActiveProviders(e.target.checked)}
                className="h-3.5 w-3.5 rounded border-border accent-primary"
              />
              <span>Moteurs actifs uniquement</span>
            </label>
          </div>
        </div>

        {loading && !estimate ? (
          <div className="flex items-center justify-center py-12 text-sm text-muted-foreground gap-2">
            <Loader2 className="h-4 w-4 animate-spin" />
            Calcul de l&apos;estimation sur la vidéo…
          </div>
        ) : error ? (
          <div className="rounded-md border border-rose-500/30 bg-rose-500/10 px-3 py-2 text-xs text-rose-300">
            {error}
          </div>
        ) : estimate ? (
          <div className="flex-1 overflow-y-auto space-y-4 pr-1">
            {/* KPI Summary Cards */}
            <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-4">
              <div className="rounded-md border border-border bg-background/60 p-3">
                <div className="flex items-center gap-1.5 text-[11px] text-muted-foreground">
                  <Coins className="h-3.5 w-3.5 text-emerald-400" />
                  Coût estimé ({estimate.selected.model})
                </div>
                <div className="mt-1 flex items-baseline gap-2">
                  <span className="font-mono text-lg font-semibold text-foreground">
                    {formatUsd(estimate.selected.estimated_cost_usd)}
                  </span>
                  <span className="font-mono text-xs text-muted-foreground">
                    ({formatEur(estimate.selected.estimated_cost_eur)})
                  </span>
                </div>
                {estimate.selected.estimated_cost_cached_usd <
                  estimate.selected.estimated_cost_usd && (
                  <p className="mt-0.5 text-[10px] text-emerald-400">
                    Avec cache prompt :{" "}
                    {formatUsd(estimate.selected.estimated_cost_cached_usd)}
                  </p>
                )}
              </div>

              <div className="rounded-md border border-border bg-background/60 p-3">
                <div className="flex items-center gap-1.5 text-[11px] text-muted-foreground">
                  <Layers className="h-3.5 w-3.5 text-sky-400" />
                  Volume à traduire
                </div>
                <div className="mt-1 font-mono text-lg font-semibold text-foreground">
                  {estimate.cues_to_translate} lignes
                </div>
                <p className="mt-0.5 text-[10px] text-muted-foreground">
                  {estimate.batch_count} lots de {estimate.batch_size} ·{" "}
                  {(estimate.total_source_chars / 1000).toFixed(1)}k car.
                </p>
              </div>

              <div className="rounded-md border border-border bg-background/60 p-3">
                <div className="flex items-center gap-1.5 text-[11px] text-muted-foreground">
                  <Cpu className="h-3.5 w-3.5 text-violet-400" />
                  Tokens estimés
                </div>
                <div className="mt-1 font-mono text-sm font-semibold text-foreground">
                  {formatTokens(estimate.selected.input_tokens)} in /{" "}
                  {formatTokens(estimate.selected.output_tokens)} out
                </div>
                <p className="mt-0.5 text-[10px] text-muted-foreground">
                  {estimate.includes_pass1_bible
                    ? `Inclut Passe 1 Bible (${formatTokens(estimate.pass1_input_tokens)} in)`
                    : estimate.has_existing_bible
                      ? "Bible déjà générée (0 $ Passe 1)"
                      : "Passe 1 désactivée"}
                </p>
              </div>

              <div className="rounded-md border border-border bg-background/60 p-3">
                <div className="flex items-center gap-1.5 text-[11px] text-muted-foreground">
                  <Clock className="h-3.5 w-3.5 text-amber-400" />
                  Durée estimée
                </div>
                <div className="mt-1 font-mono text-lg font-semibold text-foreground">
                  {formatEta(estimate.selected.estimated_duration_seconds)}
                </div>
                <p className="mt-0.5 text-[10px] text-muted-foreground">
                  Hors pauses éventuelles HTTP 429
                </p>
              </div>
            </div>

            {estimate.cues_to_translate === 0 && (
              <div className="rounded-md border border-emerald-500/30 bg-emerald-500/10 px-3 py-2 text-xs text-emerald-300">
                Toutes les lignes sont déjà traduites. Basculez sur{" "}
                <strong>Tout l&apos;épisode</strong> ci-dessus pour simuler le coût
                d&apos;une traduction complète.
              </div>
            )}

            {/* Multi-model comparison table */}
            <div className="overflow-hidden rounded-md border border-border">
              <div className="grid grid-cols-[minmax(175px,1.5fr)_84px_110px_minmax(130px,1.1fr)_90px] items-center gap-2 border-b border-border bg-secondary/40 px-3 py-2 text-[10px] font-semibold uppercase tracking-wider text-muted-foreground">
                <span>Modèle & Moteur</span>
                <span>Profil</span>
                <span className="text-right">Tarif / 1M</span>
                <span>Coût estimé vidéo</span>
                <span className="text-right">Action</span>
              </div>

              <div className="divide-y divide-border/60">
                {rows.map((row) => {
                  const tierInfo = TIER_META[row.tier] ?? TIER_META.balanced;
                  const barPct =
                    estimate.cues_to_translate === 0
                      ? 0
                      : Math.max(
                          3,
                          Math.min(100, Math.round((row.estimated_cost_usd / maxCost) * 100))
                        );

                  return (
                    <div
                      key={`${row.provider_name}:${row.model}`}
                      className={cn(
                        "grid grid-cols-[minmax(175px,1.5fr)_84px_110px_minmax(130px,1.1fr)_90px] items-center gap-2 px-3 py-2 text-xs transition-colors hover:bg-secondary/20",
                        row.is_selected && "bg-primary/10"
                      )}
                    >
                      <div className="min-w-0">
                        <div className="flex items-center gap-1.5">
                          <span className="truncate font-mono text-[12px] font-medium text-foreground">
                            {row.model}
                          </span>
                          {!row.pricing_known && (
                            <span
                              className="rounded bg-secondary px-1 py-0.5 text-[9px] text-muted-foreground"
                              title="Tarif approximatif pour un modèle personnalisé"
                            >
                              est.
                            </span>
                          )}
                        </div>
                        <div className="mt-0.5 flex items-center gap-1.5 text-[10px] text-muted-foreground">
                          <span
                            className={cn(
                              "h-1.5 w-1.5 rounded-full",
                              row.provider_active ? "bg-emerald-400" : "bg-muted-foreground/40"
                            )}
                          />
                          <span className="truncate">
                            {row.provider_label} · {row.notes}
                          </span>
                        </div>
                      </div>

                      <div>
                        <span
                          className={cn(
                            "inline-flex items-center rounded border px-1.5 py-0.5 text-[10px] font-medium",
                            tierInfo.className
                          )}
                        >
                          {tierInfo.label}
                        </span>
                      </div>

                      <div className="text-right font-mono text-[10px] text-muted-foreground">
                        <div>{row.input_price_per_1m.toFixed(2)} $ in</div>
                        <div>{row.output_price_per_1m.toFixed(2)} $ out</div>
                      </div>

                      <div className="space-y-1">
                        <div className="flex items-baseline justify-between gap-1 font-mono text-[11px]">
                          <span className="font-semibold text-foreground">
                            {formatUsd(row.estimated_cost_usd)}
                          </span>
                          <span className="text-[10px] text-muted-foreground">
                            {formatEur(row.estimated_cost_eur)}
                          </span>
                        </div>
                        <div className="h-1.5 w-full overflow-hidden rounded-full bg-secondary">
                          <div
                            className={cn(
                              "h-full rounded-full transition-all",
                              row.tier === "eco" && "bg-emerald-400",
                              row.tier === "balanced" && "bg-sky-400",
                              row.tier === "cinema" && "bg-violet-400",
                              row.tier === "premium" && "bg-amber-400"
                            )}
                            style={{ width: `${barPct}%` }}
                          />
                        </div>
                      </div>

                      <div className="flex justify-end">
                        {row.is_selected ? (
                          <span className="inline-flex items-center gap-1 rounded-md border border-primary/40 bg-primary/15 px-2 py-1 text-[11px] font-medium text-primary">
                            <Check className="h-3 w-3" />
                            Actif
                          </span>
                        ) : (
                          <Button
                            size="sm"
                            variant="outline"
                            className="h-7 px-2 text-[11px]"
                            onClick={() => handlePickModel(row)}
                          >
                            <Sparkles className="h-3 w-3" />
                            Choisir
                          </Button>
                        )}
                      </div>
                    </div>
                  );
                })}
              </div>
            </div>

            <p className="text-[11px] text-muted-foreground">
              * Estimation basée sur les tarifs publics pay-as-you-go (taux 1 $ ≈ 0,92 €).
              Le coût réel peut être inférieur grâce au cache automatique des prompts système
              et de la Bible (jusqu&apos;à −80 % sur les tokens d&apos;entrée répétés).
            </p>
          </div>
        ) : null}

        <DialogFooter>
          <Button variant="outline" onClick={() => onOpenChange(false)}>
            Fermer
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
