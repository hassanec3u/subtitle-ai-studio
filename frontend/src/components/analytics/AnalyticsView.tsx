"use client";

import Link from "next/link";
import { useCallback, useEffect, useMemo, useState } from "react";
import {
  Activity,
  ArrowUpRight,
  BarChart3,
  Clock,
  Coins,
  Cpu,
  Download,
  FolderOpen,
  History,
  Layers,
  Loader2,
  RefreshCw,
  Sparkles,
  Trash2,
  Zap,
} from "lucide-react";
import { ApiErrorBanner } from "@/components/common/ApiErrorBanner";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import { Switch } from "@/components/ui/switch";
import { cn, formatRelativeDate } from "@/lib/utils";
import { analyticsService } from "@/services/analytics.service";
import type { AnalyticsOverview, AnalyticsPeriod } from "@/types";

function formatUsd(val: number): string {
  if (val === 0) return "$0.00";
  if (val < 0.001) return `$${val.toFixed(5)}`;
  if (val < 0.1) return `$${val.toFixed(4)}`;
  return `$${val.toFixed(3)}`;
}

function formatEur(val: number): string {
  if (val === 0) return "0,00 €";
  if (val < 0.001) return `${val.toFixed(5).replace(".", ",")} €`;
  if (val < 0.1) return `${val.toFixed(4).replace(".", ",")} €`;
  return `${val.toFixed(3).replace(".", ",")} €`;
}

function formatTokens(n: number): string {
  if (n >= 1_000_000) return `${(n / 1_000_000).toFixed(2)} M`;
  if (n >= 10_000) return `${(n / 1_000).toFixed(1)} k`;
  return n.toLocaleString("fr-FR");
}

function formatFullNumber(n: number): string {
  return n.toLocaleString("fr-FR");
}

type DetailTab = "projects" | "series" | "models" | "calls";
type ChartMetric = "cost" | "tokens";

export function AnalyticsView() {
  const [period, setPeriod] = useState<AnalyticsPeriod>("all");
  const [selectedModel, setSelectedModel] = useState<string>("all");
  const [includeEstimated, setIncludeEstimated] = useState<boolean>(true);
  const [chartMetric, setChartMetric] = useState<ChartMetric>("cost");
  const [detailTab, setDetailTab] = useState<DetailTab>("projects");

  const [data, setData] = useState<AnalyticsOverview | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [backfilling, setBackfilling] = useState(false);
  const [clearing, setClearing] = useState(false);
  const [feedback, setFeedback] = useState<string | null>(null);

  const loadAnalytics = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await analyticsService.getOverview({
        period,
        model: selectedModel,
        include_estimated: includeEstimated,
      });
      setData(res);
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Impossible de charger les statistiques de consommation."
      );
    } finally {
      setLoading(false);
    }
  }, [period, selectedModel, includeEstimated]);

  useEffect(() => {
    loadAnalytics();
  }, [loadAnalytics]);

  const handleBackfillLegacy = async () => {
    setBackfilling(true);
    setFeedback(null);
    setError(null);
    try {
      const res = await analyticsService.backfillLegacy();
      setFeedback(
        `${res.backfilled_projects} projet(s) antérieur(s) estimé(s) (~${formatUsd(res.estimated_total_usd)} / ${formatEur(res.estimated_total_eur)}). Ces lignes sont clairement marquées « Estimé ».`
      );
      await loadAnalytics();
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Impossible d'estimer l'historique antérieur."
      );
    } finally {
      setBackfilling(false);
    }
  };

  const handleClearEstimated = async () => {
    setClearing(true);
    setFeedback(null);
    try {
      const res = await analyticsService.clearLogs(true);
      setFeedback(`${res.deleted} ligne(s) d'estimation historique supprimée(s).`);
      await loadAnalytics();
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Impossible de supprimer les estimations."
      );
    } finally {
      setClearing(false);
    }
  };

  const summary = data?.summary;

  const dailyMaxValue = useMemo(() => {
    if (!data || data.daily.length === 0) return 1;
    if (chartMetric === "cost") {
      return Math.max(...data.daily.map((d) => d.cost_usd), 0.00001);
    }
    return Math.max(...data.daily.map((d) => d.total_tokens), 1);
  }, [data, chartMetric]);

  const tokenMix = useMemo(() => {
    if (!summary || summary.total_tokens <= 0) {
      return { uncachedPct: 0, cachedPct: 0, outputTextPct: 0, reasoningPct: 0 };
    }
    const total = summary.total_tokens;
    const outputText = Math.max(0, summary.completion_tokens - summary.reasoning_tokens);
    return {
      uncachedPct: (summary.uncached_prompt_tokens / total) * 100,
      cachedPct: (summary.cached_tokens / total) * 100,
      outputTextPct: (outputText / total) * 100,
      reasoningPct: (summary.reasoning_tokens / total) * 100,
    };
  }, [summary]);

  return (
    <div className="space-y-6">
      {/* Page Header & Controls */}
      <div className="flex flex-col gap-4 lg:flex-row lg:items-center lg:justify-between">
        <div>
          <div className="flex items-center gap-2">
            <BarChart3 className="h-5 w-5 text-primary" />
            <h1 className="text-xl font-semibold tracking-tight text-foreground">
              Analytique Tokens & Coûts IA
            </h1>
          </div>
          <p className="mt-1 text-xs text-muted-foreground">
            Suivi précis à la requête des tokens OpenAI GPT-6 (Entrée, Cache Prompt, Sortie, Raisonnement) et du coût réel en $ et €.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {/* Period Switch */}
          <div className="inline-flex items-center rounded-md border border-border bg-secondary/40 p-0.5 text-xs">
            {(
              [
                { id: "7d", label: "7 j" },
                { id: "30d", label: "30 j" },
                { id: "90d", label: "90 j" },
                { id: "all", label: "Tout" },
              ] as { id: AnalyticsPeriod; label: string }[]
            ).map((opt) => (
              <button
                key={opt.id}
                type="button"
                onClick={() => setPeriod(opt.id)}
                className={cn(
                  "rounded px-2.5 py-1 font-medium transition-colors",
                  period === opt.id
                    ? "bg-primary text-primary-foreground"
                    : "text-muted-foreground hover:text-foreground"
                )}
              >
                {opt.label}
              </button>
            ))}
          </div>

          {/* Model Filter */}
          <Select value={selectedModel} onValueChange={setSelectedModel}>
            <SelectTrigger className="h-8 w-40 font-mono text-xs">
              <SelectValue placeholder="Tous modèles" />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="all">Tous les modèles</SelectItem>
              {(data?.available_models ?? []).map((m) => (
                <SelectItem key={m} value={m} className="font-mono text-xs">
                  {m}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>

          {/* Export CSV */}
          <Button variant="outline" size="sm" className="h-8 text-xs" asChild>
            <a
              href={analyticsService.getExportCsvUrl({
                period,
                model: selectedModel,
                include_estimated: includeEstimated,
              })}
              download="subtitle_studio_analytics_tokens.csv"
            >
              <Download className="h-3.5 w-3.5" />
              Exporter CSV
            </a>
          </Button>

          <Button
            variant="ghost"
            size="icon"
            className="h-8 w-8"
            onClick={loadAnalytics}
            disabled={loading}
            title="Actualiser"
          >
            <RefreshCw className={cn("h-3.5 w-3.5", loading && "animate-spin")} />
          </Button>
        </div>
      </div>

      {error && <ApiErrorBanner message={error} onRetry={loadAnalytics} />}

      {feedback && (
        <div className="rounded-lg border border-emerald-500/30 bg-emerald-500/10 px-4 py-2.5 text-xs text-emerald-200">
          {feedback}
        </div>
      )}

      {/* Optional Legacy Backfill Banner */}
      {data && data.untracked_legacy_projects > 0 && (
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-indigo-500/30 bg-indigo-500/[0.07] px-4 py-3 text-xs">
          <div className="flex items-start gap-2.5">
            <History className="mt-0.5 h-4 w-4 shrink-0 text-indigo-300" />
            <div>
              <p className="font-medium text-indigo-100">
                {data.untracked_legacy_projects} projet(s) traduit(s) avant l&apos;activation du compteur exact
              </p>
              <p className="mt-0.5 text-indigo-200/80">
                Tous vos prochains appels OpenAI sont mesurés au token près. Vous pouvez aussi inclure une estimation de ces anciens projets (marquée « Estimé ») pour avoir votre total global.
              </p>
            </div>
          </div>
          <Button
            size="sm"
            variant="secondary"
            className="h-8 text-xs"
            disabled={backfilling}
            onClick={handleBackfillLegacy}
          >
            {backfilling ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin" />
            ) : (
              <Sparkles className="h-3.5 w-3.5" />
            )}
            Estimer les {data.untracked_legacy_projects} anciens projets
          </Button>
        </div>
      )}

      {/* Toggle to hide/remove estimated historical rows if present */}
      {data?.has_estimated_rows && (
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-border bg-secondary/25 px-4 py-2 text-xs">
          <div className="flex items-center gap-2.5">
            <Switch
              checked={includeEstimated}
              onCheckedChange={setIncludeEstimated}
            />
            <span className="text-muted-foreground">
              Inclure les estimations historiques dans les totaux{" "}
              <span className="font-mono text-foreground">
                (Exact API : {formatUsd(summary?.exact_cost_usd ?? 0)} · Estimé :{" "}
                {formatUsd(summary?.estimated_cost_usd ?? 0)})
              </span>
            </span>
          </div>
          <Button
            variant="ghost"
            size="sm"
            className="h-7 text-[11px] text-muted-foreground hover:text-rose-400"
            disabled={clearing}
            onClick={handleClearEstimated}
          >
            <Trash2 className="h-3 w-3" />
            Purger les estimations
          </Button>
        </div>
      )}

      {/* TOP 5 KPI CARDS */}
      {loading && !data ? (
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-5">
          {Array.from({ length: 5 }).map((_, i) => (
            <Skeleton key={i} className="h-28 rounded-lg" />
          ))}
        </div>
      ) : (
        summary && (
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-5">
            <Card className="border-emerald-500/25 bg-emerald-500/[0.04]">
              <CardContent className="p-4">
                <div className="flex items-center justify-between text-[11px] font-medium uppercase tracking-wider text-emerald-300/90">
                  <span>Coût total</span>
                  <Coins className="h-4 w-4 text-emerald-400" />
                </div>
                <p className="mt-2 font-mono text-2xl font-bold text-foreground">
                  {formatUsd(summary.total_cost_usd)}
                </p>
                <p className="mt-0.5 font-mono text-xs text-emerald-300">
                  ≈ {formatEur(summary.total_cost_eur)}
                </p>
                <p className="mt-1.5 text-[11px] text-muted-foreground">
                  Exact : {formatUsd(summary.exact_cost_usd)}
                  {summary.estimated_cost_usd > 0
                    ? ` · Est. : ${formatUsd(summary.estimated_cost_usd)}`
                    : ""}
                </p>
              </CardContent>
            </Card>

            <Card>
              <CardContent className="p-4">
                <div className="flex items-center justify-between text-[11px] font-medium uppercase tracking-wider text-muted-foreground">
                  <span>Tokens totaux</span>
                  <Layers className="h-4 w-4 text-indigo-400" />
                </div>
                <p className="mt-2 font-mono text-2xl font-bold text-foreground">
                  {formatTokens(summary.total_tokens)}
                </p>
                <p className="mt-0.5 font-mono text-[11px] text-muted-foreground">
                  In : {formatTokens(summary.prompt_tokens)} · Out :{" "}
                  {formatTokens(summary.completion_tokens)}
                </p>
                <p className="mt-1.5 text-[11px] text-muted-foreground">
                  {summary.avg_tokens_per_cue > 0
                    ? `~${summary.avg_tokens_per_cue} tok / réplique`
                    : "Aucune requête"}
                </p>
              </CardContent>
            </Card>

            <Card>
              <CardContent className="p-4">
                <div className="flex items-center justify-between text-[11px] font-medium uppercase tracking-wider text-muted-foreground">
                  <span>Cache Prompt</span>
                  <Zap className="h-4 w-4 text-amber-400" />
                </div>
                <p className="mt-2 font-mono text-2xl font-bold text-foreground">
                  {summary.cache_hit_rate_pct.toFixed(1)} %
                </p>
                <p className="mt-0.5 font-mono text-xs text-amber-300">
                  Économie : {formatUsd(summary.cache_savings_usd)}
                </p>
                <p className="mt-1.5 text-[11px] text-muted-foreground">
                  {formatTokens(summary.cached_tokens)} tokens servis du cache
                </p>
              </CardContent>
            </Card>

            <Card>
              <CardContent className="p-4">
                <div className="flex items-center justify-between text-[11px] font-medium uppercase tracking-wider text-muted-foreground">
                  <span>Répliques traduites</span>
                  <Activity className="h-4 w-4 text-sky-400" />
                </div>
                <p className="mt-2 font-mono text-2xl font-bold text-foreground">
                  {formatFullNumber(summary.total_cues)}
                </p>
                <p className="mt-0.5 font-mono text-xs text-sky-300">
                  {formatUsd(summary.avg_cost_per_1k_cues_usd)} / 1 000 lignes
                </p>
                <p className="mt-1.5 text-[11px] text-muted-foreground">
                  ≈ {formatEur(summary.avg_cost_per_1k_cues_usd * (data?.usd_to_eur ?? 0.92))} / 1 000 lignes
                </p>
              </CardContent>
            </Card>

            <Card>
              <CardContent className="p-4">
                <div className="flex items-center justify-between text-[11px] font-medium uppercase tracking-wider text-muted-foreground">
                  <span>Appels API & Vitesse</span>
                  <Clock className="h-4 w-4 text-purple-400" />
                </div>
                <p className="mt-2 font-mono text-2xl font-bold text-foreground">
                  {formatFullNumber(summary.total_calls)}
                </p>
                <p className="mt-0.5 font-mono text-xs text-purple-300">
                  {summary.avg_latency_ms > 0
                    ? `${(summary.avg_latency_ms / 1000).toFixed(2)} s / appel`
                    : "—"}
                </p>
                <p className="mt-1.5 text-[11px] text-muted-foreground">
                  Raisonnement : {formatTokens(summary.reasoning_tokens)} tok
                </p>
              </CardContent>
            </Card>
          </div>
        )
      )}

      {/* MIDDLE CHARTS ROW: Daily Activity + Token Anatomy & Operations */}
      {data && summary && (
        <div className="grid grid-cols-1 gap-4 xl:grid-cols-12">
          {/* Daily Spend / Token Bar Chart */}
          <Card className="xl:col-span-8">
            <CardHeader className="flex flex-row flex-wrap items-center justify-between gap-2 pb-3">
              <div>
                <CardTitle className="text-sm">Évolution quotidienne</CardTitle>
                <CardDescription className="text-xs">
                  Consommation jour par jour sur la période sélectionnée
                </CardDescription>
              </div>
              <div className="inline-flex rounded-md border border-border bg-secondary/40 p-0.5 text-[11px]">
                <button
                  type="button"
                  onClick={() => setChartMetric("cost")}
                  className={cn(
                    "rounded px-2.5 py-1 font-medium transition-colors",
                    chartMetric === "cost"
                      ? "bg-primary text-primary-foreground"
                      : "text-muted-foreground hover:text-foreground"
                  )}
                >
                  Coût ($ / €)
                </button>
                <button
                  type="button"
                  onClick={() => setChartMetric("tokens")}
                  className={cn(
                    "rounded px-2.5 py-1 font-medium transition-colors",
                    chartMetric === "tokens"
                      ? "bg-primary text-primary-foreground"
                      : "text-muted-foreground hover:text-foreground"
                  )}
                >
                  Tokens
                </button>
              </div>
            </CardHeader>
            <CardContent>
              {data.daily.length === 0 ? (
                <div className="flex h-52 flex-col items-center justify-center rounded-md border border-dashed border-border text-center text-xs text-muted-foreground">
                  <BarChart3 className="mb-2 h-6 w-6 opacity-40" />
                  <p>Aucune consommation enregistrée sur cette période.</p>
                  <p className="mt-1 text-[11px]">
                    Lancez une traduction (ou cliquez sur « Estimer les anciens projets » ci-dessus) pour voir vos courbes ici.
                  </p>
                </div>
              ) : (
                <div className="space-y-2">
                  <div className="flex h-52 items-end gap-1.5 overflow-x-auto pb-1 pt-6">
                    {data.daily.map((day) => {
                      const val =
                        chartMetric === "cost" ? day.cost_usd : day.total_tokens;
                      const heightPct = Math.max(4, (val / dailyMaxValue) * 100);
                      const uncachedRatio =
                        day.total_tokens > 0
                          ? (Math.max(0, day.prompt_tokens - day.cached_tokens) /
                              day.total_tokens) *
                            100
                          : 0;
                      const cachedRatio =
                        day.total_tokens > 0
                          ? (day.cached_tokens / day.total_tokens) * 100
                          : 0;
                      const outRatio =
                        day.total_tokens > 0
                          ? (day.completion_tokens / day.total_tokens) * 100
                          : 0;

                      return (
                        <div
                          key={day.date}
                          className="group relative flex h-full min-w-[34px] flex-1 flex-col items-center justify-end"
                        >
                          {/* Hover Tooltip */}
                          <div className="pointer-events-none absolute -top-2 z-20 hidden w-44 -translate-y-full rounded-md border border-border bg-zinc-950/95 p-2 text-[10px] text-zinc-200 shadow-xl group-hover:block">
                            <p className="font-mono font-semibold text-white">
                              {day.date}
                            </p>
                            <p className="mt-1 font-mono text-emerald-300">
                              {formatUsd(day.cost_usd)} ({formatEur(day.cost_eur)})
                            </p>
                            <p className="mt-0.5 text-zinc-400">
                              Total : {formatFullNumber(day.total_tokens)} tok
                            </p>
                            <p className="text-zinc-400">
                              In : {formatTokens(day.prompt_tokens)} (cache{" "}
                              {formatTokens(day.cached_tokens)}) · Out :{" "}
                              {formatTokens(day.completion_tokens)}
                            </p>
                            <p className="text-zinc-400">
                              {day.calls} appels · {formatFullNumber(day.cues)} lignes
                            </p>
                          </div>

                          {/* Bar */}
                          <div
                            className="flex w-full max-w-[44px] flex-col-reverse overflow-hidden rounded-t-md bg-secondary/50 transition-all group-hover:brightness-110"
                            style={{ height: `${heightPct}%` }}
                          >
                            {chartMetric === "cost" ? (
                              <div className="h-full w-full bg-gradient-to-t from-emerald-600/90 to-emerald-400/90" />
                            ) : (
                              <>
                                <div
                                  className="w-full bg-indigo-500"
                                  style={{ height: `${uncachedRatio}%` }}
                                />
                                <div
                                  className="w-full bg-amber-400"
                                  style={{ height: `${cachedRatio}%` }}
                                />
                                <div
                                  className="w-full bg-emerald-400"
                                  style={{ height: `${outRatio}%` }}
                                />
                              </>
                            )}
                          </div>

                          <span className="mt-1.5 font-mono text-[10px] text-muted-foreground">
                            {day.date.slice(5)}
                          </span>
                        </div>
                      );
                    })}
                  </div>

                  {chartMetric === "tokens" && (
                    <div className="flex flex-wrap items-center gap-4 border-t border-border pt-2 text-[11px] text-muted-foreground">
                      <span className="inline-flex items-center gap-1.5">
                        <span className="h-2.5 w-2.5 rounded-sm bg-indigo-500" />
                        Entrée neuve
                      </span>
                      <span className="inline-flex items-center gap-1.5">
                        <span className="h-2.5 w-2.5 rounded-sm bg-amber-400" />
                        Entrée en cache (tarif réduit)
                      </span>
                      <span className="inline-flex items-center gap-1.5">
                        <span className="h-2.5 w-2.5 rounded-sm bg-emerald-400" />
                        Sortie (traduction + raisonnement)
                      </span>
                    </div>
                  )}
                </div>
              )}
            </CardContent>
          </Card>

          {/* Right Column: Token Anatomy + By Operation */}
          <Card className="xl:col-span-4">
            <CardHeader className="pb-3">
              <CardTitle className="text-sm">Anatomie des tokens & opérations</CardTitle>
              <CardDescription className="text-xs">
                Répartition exacte de votre consommation
              </CardDescription>
            </CardHeader>
            <CardContent className="space-y-5">
              {/* Token Anatomy Stacked Bar */}
              <div className="space-y-2">
                <div className="flex h-3 w-full overflow-hidden rounded-full bg-secondary">
                  {tokenMix.uncachedPct > 0 && (
                    <div
                      className="h-full bg-indigo-500"
                      style={{ width: `${tokenMix.uncachedPct}%` }}
                      title={`Entrée neuve : ${tokenMix.uncachedPct.toFixed(1)} %`}
                    />
                  )}
                  {tokenMix.cachedPct > 0 && (
                    <div
                      className="h-full bg-amber-400"
                      style={{ width: `${tokenMix.cachedPct}%` }}
                      title={`Entrée cachée : ${tokenMix.cachedPct.toFixed(1)} %`}
                    />
                  )}
                  {tokenMix.outputTextPct > 0 && (
                    <div
                      className="h-full bg-emerald-400"
                      style={{ width: `${tokenMix.outputTextPct}%` }}
                      title={`Sortie texte : ${tokenMix.outputTextPct.toFixed(1)} %`}
                    />
                  )}
                  {tokenMix.reasoningPct > 0 && (
                    <div
                      className="h-full bg-purple-400"
                      style={{ width: `${tokenMix.reasoningPct}%` }}
                      title={`Raisonnement : ${tokenMix.reasoningPct.toFixed(1)} %`}
                    />
                  )}
                </div>

                <div className="grid grid-cols-2 gap-2 text-[11px]">
                  <div className="rounded border border-border bg-secondary/25 px-2.5 py-1.5">
                    <span className="inline-flex items-center gap-1.5 text-muted-foreground">
                      <span className="h-2 w-2 rounded-full bg-indigo-500" />
                      Entrée neuve
                    </span>
                    <p className="mt-0.5 font-mono font-semibold text-foreground">
                      {formatFullNumber(summary.uncached_prompt_tokens)}
                    </p>
                  </div>
                  <div className="rounded border border-border bg-secondary/25 px-2.5 py-1.5">
                    <span className="inline-flex items-center gap-1.5 text-muted-foreground">
                      <span className="h-2 w-2 rounded-full bg-amber-400" />
                      Entrée cachée
                    </span>
                    <p className="mt-0.5 font-mono font-semibold text-amber-300">
                      {formatFullNumber(summary.cached_tokens)}
                    </p>
                  </div>
                  <div className="rounded border border-border bg-secondary/25 px-2.5 py-1.5">
                    <span className="inline-flex items-center gap-1.5 text-muted-foreground">
                      <span className="h-2 w-2 rounded-full bg-emerald-400" />
                      Sortie (texte)
                    </span>
                    <p className="mt-0.5 font-mono font-semibold text-emerald-300">
                      {formatFullNumber(
                        Math.max(0, summary.completion_tokens - summary.reasoning_tokens)
                      )}
                    </p>
                  </div>
                  <div className="rounded border border-border bg-secondary/25 px-2.5 py-1.5">
                    <span className="inline-flex items-center gap-1.5 text-muted-foreground">
                      <span className="h-2 w-2 rounded-full bg-purple-400" />
                      Raisonnement
                    </span>
                    <p className="mt-0.5 font-mono font-semibold text-purple-300">
                      {formatFullNumber(summary.reasoning_tokens)}
                    </p>
                  </div>
                </div>
              </div>

              {/* By Operation */}
              <div className="space-y-2 border-t border-border pt-3">
                <p className="text-[11px] font-medium uppercase tracking-wider text-muted-foreground">
                  Par type d&apos;opération
                </p>
                {data.by_operation.length === 0 ? (
                  <p className="text-xs text-muted-foreground">Aucune donnée.</p>
                ) : (
                  <div className="space-y-2">
                    {data.by_operation.map((op) => (
                      <div key={op.operation} className="space-y-1">
                        <div className="flex items-center justify-between text-xs">
                          <span className="truncate pr-2 text-foreground">
                            {op.label}
                          </span>
                          <span className="shrink-0 font-mono text-[11px] text-emerald-300">
                            {formatUsd(op.cost_usd)} ({op.share_pct}%)
                          </span>
                        </div>
                        <div className="h-1.5 w-full overflow-hidden rounded-full bg-secondary">
                          <div
                            className="h-full rounded-full bg-primary"
                            style={{ width: `${Math.max(2, op.share_pct)}%` }}
                          />
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </CardContent>
          </Card>
        </div>
      )}

      {/* DETAILED TABLES TABS */}
      {data && (
        <Card>
          <CardHeader className="flex flex-col gap-3 border-b border-border pb-3 sm:flex-row sm:items-center sm:justify-between">
            <div className="inline-flex flex-wrap items-center gap-1 rounded-md border border-border bg-secondary/35 p-0.5 text-xs">
              {(
                [
                  { id: "projects", label: `Par Projet (${data.by_project.length})` },
                  { id: "series", label: `Par Série (${data.by_series.length})` },
                  { id: "models", label: `Par Modèle (${data.by_model.length})` },
                  { id: "calls", label: `Journal API (${data.recent_calls.length})` },
                ] as { id: DetailTab; label: string }[]
              ).map((tab) => (
                <button
                  key={tab.id}
                  type="button"
                  onClick={() => setDetailTab(tab.id)}
                  className={cn(
                    "rounded px-3 py-1.5 font-medium transition-colors",
                    detailTab === tab.id
                      ? "bg-primary text-primary-foreground"
                      : "text-muted-foreground hover:text-foreground"
                  )}
                >
                  {tab.label}
                </button>
              ))}
            </div>
            <span className="font-mono text-[11px] text-muted-foreground">
              Taux de change indicatif : 1 $ = {data.usd_to_eur.toFixed(2)} €
            </span>
          </CardHeader>

          <CardContent className="p-0">
            {/* TAB 1: BY PROJECT */}
            {detailTab === "projects" && (
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead className="border-b border-border bg-secondary/25 text-[11px] uppercase tracking-wider text-muted-foreground">
                    <tr>
                      <th className="px-4 py-2.5">Projet / Épisode</th>
                      <th className="px-4 py-2.5">Modèle(s)</th>
                      <th className="px-4 py-2.5 text-right">Appels</th>
                      <th className="px-4 py-2.5 text-right">Répliques</th>
                      <th className="px-4 py-2.5 text-right">Entrée (Cache)</th>
                      <th className="px-4 py-2.5 text-right">Sortie</th>
                      <th className="px-4 py-2.5 text-right">Total Tokens</th>
                      <th className="px-4 py-2.5 text-right">Coût ($ / €)</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border">
                    {data.by_project.length === 0 ? (
                      <tr>
                        <td
                          colSpan={8}
                          className="px-4 py-8 text-center text-muted-foreground"
                        >
                          Aucun projet comptabilisé pour le moment.
                        </td>
                      </tr>
                    ) : (
                      data.by_project.map((p, idx) => (
                        <tr
                          key={`${p.project_id ?? p.project_name}-${idx}`}
                          className="hover:bg-secondary/20"
                        >
                          <td className="px-4 py-3">
                            <div className="flex items-center gap-2">
                              {p.project_id ? (
                                <Link
                                  href={`/projects/${p.project_id}`}
                                  className="inline-flex items-center gap-1 font-medium text-foreground hover:text-primary"
                                >
                                  <span className="max-w-xs truncate">
                                    {p.project_name}
                                  </span>
                                  <ArrowUpRight className="h-3 w-3 shrink-0 opacity-60" />
                                </Link>
                              ) : (
                                <span className="max-w-xs truncate text-muted-foreground">
                                  {p.project_name}
                                </span>
                              )}
                              {p.is_estimated_only && (
                                <Badge variant="warning" className="text-[10px]">
                                  Estimé
                                </Badge>
                              )}
                            </div>
                            {p.series_name && (
                              <p className="mt-0.5 flex items-center gap-1 text-[11px] text-muted-foreground">
                                <FolderOpen className="h-3 w-3" />
                                {p.series_name}
                              </p>
                            )}
                          </td>
                          <td className="px-4 py-3 font-mono text-[11px] text-muted-foreground">
                            {p.models.join(", ")}
                          </td>
                          <td className="px-4 py-3 text-right font-mono">
                            {p.calls}
                          </td>
                          <td className="px-4 py-3 text-right font-mono">
                            {formatFullNumber(p.cues)}
                          </td>
                          <td className="px-4 py-3 text-right font-mono">
                            <span>{formatTokens(p.prompt_tokens)}</span>
                            {p.cached_tokens > 0 && (
                              <span className="ml-1 text-[10px] text-amber-300">
                                ({formatTokens(p.cached_tokens)})
                              </span>
                            )}
                          </td>
                          <td className="px-4 py-3 text-right font-mono">
                            {formatTokens(p.completion_tokens)}
                          </td>
                          <td className="px-4 py-3 text-right font-mono font-medium">
                            {formatFullNumber(p.total_tokens)}
                          </td>
                          <td className="px-4 py-3 text-right font-mono">
                            <p className="font-semibold text-emerald-300">
                              {formatUsd(p.cost_usd)}
                            </p>
                            <p className="text-[10px] text-muted-foreground">
                              {formatEur(p.cost_eur)}
                            </p>
                          </td>
                        </tr>
                      ))
                    )}
                  </tbody>
                </table>
              </div>
            )}

            {/* TAB 2: BY SERIES */}
            {detailTab === "series" && (
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead className="border-b border-border bg-secondary/25 text-[11px] uppercase tracking-wider text-muted-foreground">
                    <tr>
                      <th className="px-4 py-2.5">Série / Dossier</th>
                      <th className="px-4 py-2.5 text-right">Épisodes</th>
                      <th className="px-4 py-2.5 text-right">Appels</th>
                      <th className="px-4 py-2.5 text-right">Répliques</th>
                      <th className="px-4 py-2.5 text-right">Tokens (Cache)</th>
                      <th className="px-4 py-2.5 text-right">Moy. / Épisode</th>
                      <th className="px-4 py-2.5 text-right">Coût Total</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border">
                    {data.by_series.length === 0 ? (
                      <tr>
                        <td
                          colSpan={7}
                          className="px-4 py-8 text-center text-muted-foreground"
                        >
                          Aucune donnée par série pour le moment.
                        </td>
                      </tr>
                    ) : (
                      data.by_series.map((s, idx) => (
                        <tr
                          key={`${s.series_id ?? "standalone"}-${idx}`}
                          className="hover:bg-secondary/20"
                        >
                          <td className="px-4 py-3 font-medium">
                            {s.series_id ? (
                              <Link
                                href={`/series/${s.series_id}`}
                                className="inline-flex items-center gap-1.5 text-foreground hover:text-primary"
                              >
                                <FolderOpen className="h-3.5 w-3.5 text-primary" />
                                {s.series_name}
                                <ArrowUpRight className="h-3 w-3 opacity-60" />
                              </Link>
                            ) : (
                              <span className="text-muted-foreground">
                                {s.series_name}
                              </span>
                            )}
                          </td>
                          <td className="px-4 py-3 text-right font-mono">
                            {s.episode_count}
                          </td>
                          <td className="px-4 py-3 text-right font-mono">
                            {s.calls}
                          </td>
                          <td className="px-4 py-3 text-right font-mono">
                            {formatFullNumber(s.cues)}
                          </td>
                          <td className="px-4 py-3 text-right font-mono">
                            {formatTokens(s.total_tokens)}
                            {s.cached_tokens > 0 && (
                              <span className="ml-1 text-[10px] text-amber-300">
                                ({formatTokens(s.cached_tokens)})
                              </span>
                            )}
                          </td>
                          <td className="px-4 py-3 text-right font-mono text-muted-foreground">
                            {formatUsd(s.avg_cost_per_episode_usd)}
                          </td>
                          <td className="px-4 py-3 text-right font-mono">
                            <p className="font-semibold text-emerald-300">
                              {formatUsd(s.cost_usd)}
                            </p>
                            <p className="text-[10px] text-muted-foreground">
                              {formatEur(s.cost_eur)}
                            </p>
                          </td>
                        </tr>
                      ))
                    )}
                  </tbody>
                </table>
              </div>
            )}

            {/* TAB 3: BY MODEL */}
            {detailTab === "models" && (
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead className="border-b border-border bg-secondary/25 text-[11px] uppercase tracking-wider text-muted-foreground">
                    <tr>
                      <th className="px-4 py-2.5">Modèle OpenAI</th>
                      <th className="px-4 py-2.5">Tarifs ($ / 1M tok)</th>
                      <th className="px-4 py-2.5 text-right">Appels</th>
                      <th className="px-4 py-2.5 text-right">Entrée (Cache)</th>
                      <th className="px-4 py-2.5 text-right">Sortie (Rais.)</th>
                      <th className="px-4 py-2.5 text-right">Économie Cache</th>
                      <th className="px-4 py-2.5 text-right">Part</th>
                      <th className="px-4 py-2.5 text-right">Coût Total</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border">
                    {data.by_model.length === 0 ? (
                      <tr>
                        <td
                          colSpan={8}
                          className="px-4 py-8 text-center text-muted-foreground"
                        >
                          Aucun modèle utilisé sur cette période.
                        </td>
                      </tr>
                    ) : (
                      data.by_model.map((m) => (
                        <tr key={m.model} className="hover:bg-secondary/20">
                          <td className="px-4 py-3">
                            <span className="inline-flex items-center gap-1.5 font-mono font-medium text-foreground">
                              <Cpu className="h-3.5 w-3.5 text-primary" />
                              {m.model}
                            </span>
                          </td>
                          <td className="px-4 py-3 font-mono text-[11px] text-muted-foreground">
                            In ${m.input_per_1m.toFixed(2)} · Out $
                            {m.output_per_1m.toFixed(2)}
                            {m.cached_input_per_1m !== null
                              ? ` · Cache $${m.cached_input_per_1m.toFixed(2)}`
                              : ""}
                          </td>
                          <td className="px-4 py-3 text-right font-mono">
                            {m.calls}
                          </td>
                          <td className="px-4 py-3 text-right font-mono">
                            {formatTokens(m.prompt_tokens)}
                            {m.cached_tokens > 0 && (
                              <span className="ml-1 text-[10px] text-amber-300">
                                ({formatTokens(m.cached_tokens)})
                              </span>
                            )}
                          </td>
                          <td className="px-4 py-3 text-right font-mono">
                            {formatTokens(m.completion_tokens)}
                            {m.reasoning_tokens > 0 && (
                              <span className="ml-1 text-[10px] text-purple-300">
                                ({formatTokens(m.reasoning_tokens)})
                              </span>
                            )}
                          </td>
                          <td className="px-4 py-3 text-right font-mono text-amber-300">
                            {formatUsd(m.cache_savings_usd)}
                          </td>
                          <td className="px-4 py-3 text-right font-mono">
                            {m.share_pct} %
                          </td>
                          <td className="px-4 py-3 text-right font-mono">
                            <p className="font-semibold text-emerald-300">
                              {formatUsd(m.cost_usd)}
                            </p>
                            <p className="text-[10px] text-muted-foreground">
                              {formatEur(m.cost_eur)}
                            </p>
                          </td>
                        </tr>
                      ))
                    )}
                  </tbody>
                </table>
              </div>
            )}

            {/* TAB 4: RECENT API CALLS LEDGER */}
            {detailTab === "calls" && (
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead className="border-b border-border bg-secondary/25 text-[11px] uppercase tracking-wider text-muted-foreground">
                    <tr>
                      <th className="px-4 py-2.5">Date</th>
                      <th className="px-4 py-2.5">Projet & Opération</th>
                      <th className="px-4 py-2.5">Modèle</th>
                      <th className="px-4 py-2.5 text-right">Entrée</th>
                      <th className="px-4 py-2.5 text-right">Cache</th>
                      <th className="px-4 py-2.5 text-right">Sortie</th>
                      <th className="px-4 py-2.5 text-right">Latence</th>
                      <th className="px-4 py-2.5 text-right">Coût</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border">
                    {data.recent_calls.length === 0 ? (
                      <tr>
                        <td
                          colSpan={8}
                          className="px-4 py-8 text-center text-muted-foreground"
                        >
                          Aucun appel API enregistré.
                        </td>
                      </tr>
                    ) : (
                      data.recent_calls.map((c) => (
                        <tr key={c.id} className="hover:bg-secondary/20">
                          <td className="whitespace-nowrap px-4 py-2.5 font-mono text-[11px] text-muted-foreground">
                            {formatRelativeDate(c.created_at)}
                          </td>
                          <td className="px-4 py-2.5">
                            <div className="flex items-center gap-1.5">
                              <span className="max-w-[220px] truncate font-medium text-foreground">
                                {c.project_name}
                              </span>
                              <Badge
                                variant={c.is_estimated ? "warning" : "secondary"}
                                className="text-[10px]"
                              >
                                {c.is_estimated ? "Estimé" : "API exact"}
                              </Badge>
                            </div>
                            <p className="text-[11px] text-muted-foreground">
                              {c.operation_label}
                              {c.cues_count > 0 ? ` · ${c.cues_count} lignes` : ""}
                            </p>
                          </td>
                          <td className="whitespace-nowrap px-4 py-2.5 font-mono text-[11px]">
                            {c.model}
                          </td>
                          <td className="px-4 py-2.5 text-right font-mono">
                            {formatFullNumber(c.prompt_tokens)}
                          </td>
                          <td className="px-4 py-2.5 text-right font-mono text-amber-300">
                            {c.cached_tokens > 0
                              ? formatFullNumber(c.cached_tokens)
                              : "—"}
                          </td>
                          <td className="px-4 py-2.5 text-right font-mono">
                            {formatFullNumber(c.completion_tokens)}
                          </td>
                          <td className="px-4 py-2.5 text-right font-mono text-muted-foreground">
                            {c.duration_ms > 0
                              ? `${(c.duration_ms / 1000).toFixed(1)} s`
                              : "—"}
                          </td>
                          <td className="px-4 py-2.5 text-right font-mono">
                            <p className="font-semibold text-emerald-300">
                              {formatUsd(c.cost_usd)}
                            </p>
                            <p className="text-[10px] text-muted-foreground">
                              {formatEur(c.cost_eur)}
                            </p>
                          </td>
                        </tr>
                      ))
                    )}
                  </tbody>
                </table>
              </div>
            )}
          </CardContent>
        </Card>
      )}
    </div>
  );
}
