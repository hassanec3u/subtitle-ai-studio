"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";
import {
  ArrowLeft,
  ArrowUpRight,
  BookOpen,
  CheckCircle2,
  Film,
  HardDrive,
  Loader2,
  Play,
  Save,
  Sparkles,
  Trash2,
  Upload,
  X,
} from "lucide-react";
import { ApiErrorBanner } from "@/components/common/ApiErrorBanner";
import { ProjectStatusBadge } from "@/components/common/StatusBadge";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import { Textarea } from "@/components/ui/textarea";
import { cn, getLanguageLabel } from "@/lib/utils";
import { projectsService } from "@/services/projects.service";
import { providersService } from "@/services/providers.service";
import { seriesService } from "@/services/series.service";
import type { AIProvider, Project, SeriesDetail } from "@/types";

export function SeriesDetailView({ seriesId }: { seriesId: string }) {
  const router = useRouter();
  const multiInputRef = useRef<HTMLInputElement>(null);

  const [series, setSeries] = useState<SeriesDetail | null>(null);
  const [openaiProvider, setOpenaiProvider] = useState<AIProvider | null>(null);
  const [selectedModel, setSelectedModel] = useState<string>("gpt-6-luna");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [feedback, setFeedback] = useState<{
    tone: "info" | "success" | "error";
    text: string;
  } | null>(null);

  // Batch upload state
  const [isDragging, setIsDragging] = useState(false);
  const [uploading, setUploading] = useState(false);

  // Translation state
  const [translatingAll, setTranslatingAll] = useState(false);
  const [translatingEpId, setTranslatingEpId] = useState<string | null>(null);

  // Shared Series Bible modal
  const [showBibleModal, setShowBibleModal] = useState(false);
  const [bibleDraft, setBibleDraft] = useState("");
  const [generatingBible, setGeneratingBible] = useState(false);
  const [savingBible, setSavingBible] = useState(false);

  const loadSeries = useCallback(async () => {
    try {
      const data = await seriesService.get(seriesId);
      setSeries(data);
      setError(null);
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Impossible de charger cette série."
      );
    } finally {
      setLoading(false);
    }
  }, [seriesId]);

  useEffect(() => {
    loadSeries();
    providersService
      .list()
      .then((list) => {
        const openai = list.find((p) => p.provider_name === "openai") ?? list[0] ?? null;
        setOpenaiProvider(openai);
        if (openai?.selected_model) setSelectedModel(openai.selected_model);
      })
      .catch(() => {});
  }, [loadSeries]);

  const hasProcessing = Boolean(
    series?.episodes.some((ep) => ep.status === "processing")
  );

  // Live poll while any episode in the series is translating
  useEffect(() => {
    if (!hasProcessing) return;
    const interval = setInterval(() => {
      loadSeries();
    }, 3000);
    return () => clearInterval(interval);
  }, [hasProcessing, loadSeries]);

  const handleMultiFiles = async (fileList: FileList | File[]) => {
    const files = Array.from(fileList);
    if (files.length === 0) return;
    setUploading(true);
    setFeedback(null);
    try {
      const res = await seriesService.uploadEpisodes(seriesId, files);
      setSeries(res.series);
      setFeedback({
        tone: res.warnings.length > 0 ? "info" : "success",
        text:
          `${res.imported_count} épisode(s) ajouté(s) à la série.` +
          (res.warnings.length > 0 ? ` (${res.warnings.join(" · ")})` : ""),
      });
    } catch (err) {
      setFeedback({
        tone: "error",
        text:
          err instanceof Error
            ? err.message
            : "Échec de l'import multi-fichiers.",
      });
    } finally {
      setUploading(false);
    }
  };

  const handleTranslateAll = async () => {
    setTranslatingAll(true);
    setFeedback(null);
    try {
      const res = await seriesService.translate(seriesId, {
        mode: "resume",
        model: selectedModel,
        use_two_pass: true,
      });
      setFeedback({
        tone: res.queued_count > 0 ? "info" : "success",
        text:
          res.queued_count > 0
            ? `${res.queued_count} épisode(s) mis en file de traduction avec ${selectedModel} (Bible partagée active).`
            : "Tous les épisodes avec sous-titres sont déjà traduits ou en cours.",
      });
      await loadSeries();
    } catch (err) {
      setFeedback({
        tone: "error",
        text:
          err instanceof Error
            ? err.message
            : "Impossible de lancer la traduction de la série.",
      });
    } finally {
      setTranslatingAll(false);
    }
  };

  const handleTranslateSingleEpisode = async (ep: Project) => {
    setTranslatingEpId(ep.id);
    setFeedback(null);
    try {
      const hasRemaining = ep.translated_count < ep.subtitle_count;
      const res = await seriesService.translate(seriesId, {
        mode: hasRemaining ? "resume" : "all",
        model: selectedModel,
        use_two_pass: true,
        episode_ids: [ep.id],
      });
      setFeedback({
        tone: "info",
        text:
          res.queued_count > 0
            ? `Traduction démarrée pour « ${ep.name} » (${selectedModel}).`
            : res.messages[0] ?? "Traduction déjà en cours ou terminée.",
      });
      await loadSeries();
    } catch (err) {
      setFeedback({
        tone: "error",
        text:
          err instanceof Error
            ? err.message
            : `Impossible de traduire ${ep.name}.`,
      });
    } finally {
      setTranslatingEpId(null);
    }
  };

  const handleDeleteEpisode = async (ep: Project) => {
    const ok = window.confirm(
      `Supprimer l'épisode « ${ep.name} » ?` +
        (ep.is_linked_library
          ? " Votre fichier vidéo original dans Vidéos ne sera pas supprimé."
          : "")
    );
    if (!ok) return;
    try {
      await projectsService.remove(ep.id);
      await loadSeries();
    } catch (err) {
      setFeedback({
        tone: "error",
        text: err instanceof Error ? err.message : "Suppression impossible.",
      });
    }
  };

  const handleDeleteSeries = async () => {
    if (!series) return;
    const ok = window.confirm(
      `Supprimer la série « ${series.name} » et tous ses épisodes de l'application ? (Vos fichiers originaux dans Vidéos restent intacts.)`
    );
    if (!ok) return;
    try {
      await seriesService.delete(series.id, true);
      router.push("/series");
    } catch (err) {
      setFeedback({
        tone: "error",
        text: err instanceof Error ? err.message : "Suppression impossible.",
      });
    }
  };

  const openBibleModal = () => {
    setBibleDraft(series?.translation_bible ?? "");
    setShowBibleModal(true);
  };

  const handleGenerateSeriesBible = async () => {
    setGeneratingBible(true);
    try {
      const res = await seriesService.generateBible(seriesId, {
        model: selectedModel,
      });
      setBibleDraft(res.translation_bible);
      await loadSeries();
    } catch (err) {
      setFeedback({
        tone: "error",
        text:
          err instanceof Error
            ? err.message
            : "Impossible de générer la Bible de série.",
      });
    } finally {
      setGeneratingBible(false);
    }
  };

  const handleSaveSeriesBible = async () => {
    setSavingBible(true);
    try {
      const updated = await seriesService.update(seriesId, {
        translation_bible: bibleDraft.trim(),
      });
      setSeries(updated);
      setShowBibleModal(false);
      setFeedback({
        tone: "success",
        text: "Bible & glossaire partagés enregistrés pour tous les épisodes de la série.",
      });
    } catch (err) {
      setFeedback({
        tone: "error",
        text: err instanceof Error ? err.message : "Sauvegarde impossible.",
      });
    } finally {
      setSavingBible(false);
    }
  };

  if (loading) {
    return (
      <div className="space-y-4">
        <Skeleton className="h-20 w-full rounded-lg" />
        <Skeleton className="h-44 w-full rounded-lg" />
      </div>
    );
  }

  if (!series) {
    return (
      <ApiErrorBanner
        message={error ?? "Série introuvable."}
        onRetry={loadSeries}
      />
    );
  }

  const untranslatedEpisodes = series.episodes.filter(
    (ep) => ep.subtitle_count > 0 && ep.translated_count < ep.subtitle_count
  ).length;

  return (
    <div className="space-y-5">
      {/* Top Series Command Bar */}
      <div className="flex flex-col gap-3 rounded-lg border border-border bg-card px-4 py-3.5 xl:flex-row xl:items-center xl:justify-between">
        <div className="flex items-start gap-2.5 min-w-0">
          <Button variant="ghost" size="icon" className="h-8 w-8 shrink-0" asChild>
            <Link href="/series" title="Retour aux Séries">
              <ArrowLeft className="h-4 w-4" />
            </Link>
          </Button>
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-2">
              <h1 className="truncate text-base font-semibold text-foreground">
                {series.name}
              </h1>
              <span className="rounded border border-border bg-secondary/60 px-2 py-0.5 text-[11px] text-muted-foreground">
                {getLanguageLabel(series.source_language)} →{" "}
                {getLanguageLabel(series.target_language)}
              </span>
              {series.library_folder && (
                <span className="inline-flex items-center gap-1 rounded border border-emerald-500/30 bg-emerald-500/10 px-2 py-0.5 text-[10px] text-emerald-300">
                  <HardDrive className="h-3 w-3" />
                  Lié à Vidéos (0 copie)
                </span>
              )}
            </div>
            <p className="mt-0.5 text-xs text-muted-foreground">
              {series.episode_count} épisode{series.episode_count > 1 ? "s" : ""} ·{" "}
              {series.translated_cues}/{series.total_cues} lignes traduites
              {series.description ? ` · ${series.description}` : ""}
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {openaiProvider && openaiProvider.available_models.length > 0 && (
            <Select value={selectedModel} onValueChange={setSelectedModel}>
              <SelectTrigger className="h-8 w-44 font-mono text-[11px]">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                {openaiProvider.available_models.map((m) => (
                  <SelectItem key={m} value={m} className="font-mono text-xs">
                    {m}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          )}

          <Button
            variant={series.translation_bible ? "secondary" : "outline"}
            size="sm"
            className="h-8"
            onClick={openBibleModal}
          >
            <BookOpen className="h-3.5 w-3.5" />
            Bible de série
            {series.translation_bible && (
              <span className="h-1.5 w-1.5 rounded-full bg-emerald-400" />
            )}
          </Button>

          <Button
            size="sm"
            className="h-8"
            disabled={translatingAll || untranslatedEpisodes === 0}
            onClick={handleTranslateAll}
          >
            {translatingAll || hasProcessing ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin" />
            ) : (
              <Sparkles className="h-3.5 w-3.5" />
            )}
            {untranslatedEpisodes > 0
              ? `Tout traduire (${untranslatedEpisodes})`
              : "Tout traduit"}
          </Button>

          <Button
            variant="ghost"
            size="icon"
            className="h-8 w-8 text-muted-foreground hover:text-rose-400"
            onClick={handleDeleteSeries}
            title="Supprimer cette série"
          >
            <Trash2 className="h-3.5 w-3.5" />
          </Button>
        </div>
      </div>

      {error && <ApiErrorBanner message={error} onRetry={loadSeries} />}

      {feedback && (
        <div
          className={cn(
            "flex items-center justify-between gap-2 rounded-lg border px-4 py-2.5 text-xs",
            feedback.tone === "success"
              ? "border-emerald-500/25 bg-emerald-500/10 text-emerald-200"
              : feedback.tone === "info"
                ? "border-sky-500/25 bg-sky-500/10 text-sky-200"
                : "border-rose-500/30 bg-rose-500/10 text-rose-200"
          )}
        >
          <span>{feedback.text}</span>
          <button type="button" onClick={() => setFeedback(null)}>
            <X className="h-3.5 w-3.5" />
          </button>
        </div>
      )}

      {/* Multi-video + SRT Dropzone */}
      <div
        onDragOver={(e) => {
          e.preventDefault();
          setIsDragging(true);
        }}
        onDragLeave={() => setIsDragging(false)}
        onDrop={(e) => {
          e.preventDefault();
          setIsDragging(false);
          if (e.dataTransfer.files?.length) {
            handleMultiFiles(e.dataTransfer.files);
          }
        }}
        className={cn(
          "flex flex-col items-center justify-center gap-2 rounded-lg border-2 border-dashed px-4 py-5 text-center transition-colors",
          isDragging
            ? "border-primary bg-primary/10"
            : "border-border bg-card/60 hover:border-border/80"
        )}
      >
        <input
          ref={multiInputRef}
          type="file"
          multiple
          accept=".mp4,.mkv,.mov,.webm,.srt"
          className="hidden"
          onChange={(e) => {
            if (e.target.files?.length) handleMultiFiles(e.target.files);
            e.target.value = "";
          }}
        />
        <div className="flex items-center gap-2 text-xs font-medium text-foreground">
          {uploading ? (
            <Loader2 className="h-4 w-4 animate-spin text-primary" />
          ) : (
            <Upload className="h-4 w-4 text-primary" />
          )}
          <span>
            {uploading
              ? "Importation des épisodes en cours…"
              : "Glissez-déposez plusieurs vidéos (.mp4, .mkv) et leurs .srt ici d'un coup"}
          </span>
        </div>
        <p className="text-[11px] text-muted-foreground">
          Les fichiers .srt portant le même nom sont associés automatiquement ; sinon les sous-titres intégrés sont extraits gratuitement.
        </p>
        <div className="mt-1 flex flex-wrap items-center gap-2">
          <Button
            type="button"
            variant="outline"
            size="sm"
            className="h-7 text-xs"
            disabled={uploading}
            onClick={() => multiInputRef.current?.click()}
          >
            Sélectionner des fichiers
          </Button>
          <Button
            type="button"
            variant="ghost"
            size="sm"
            className="h-7 text-xs"
            asChild
          >
            <Link href="/library">
              <HardDrive className="h-3.5 w-3.5" />
              Ou importer depuis Vidéos (0 copie)
            </Link>
          </Button>
        </div>
      </div>

      {/* Episodes Ordered List */}
      <Card>
        <CardContent className="p-0">
          {series.episodes.length === 0 ? (
            <div className="p-8 text-center text-xs text-muted-foreground">
              Aucun épisode dans cette série pour le moment. Glissez vos fichiers ci-dessus ou importez un dossier depuis <strong>Bibliothèque Vidéos</strong>.
            </div>
          ) : (
            <div className="divide-y divide-border/70">
              {series.episodes.map((ep, idx) => {
                const epLabel = `Ep. ${String(ep.episode_number ?? idx + 1).padStart(2, "0")}`;
                const pct =
                  ep.subtitle_count > 0
                    ? Math.round((ep.translated_count / ep.subtitle_count) * 100)
                    : 0;
                const isBusy = ep.status === "processing" || translatingEpId === ep.id;
                const isComplete =
                  ep.subtitle_count > 0 && ep.translated_count >= ep.subtitle_count;

                return (
                  <div
                    key={ep.id}
                    className="flex flex-col gap-3 px-4 py-3.5 transition-colors hover:bg-accent/25 sm:flex-row sm:items-center sm:justify-between"
                  >
                    <div className="flex items-center gap-3 min-w-0 flex-1">
                      <span className="shrink-0 rounded-md border border-primary/30 bg-primary/10 px-2 py-1 font-mono text-[11px] font-semibold text-primary">
                        {epLabel}
                      </span>
                      <div className="min-w-0 flex-1">
                        <div className="flex flex-wrap items-center gap-2">
                          <Link
                            href={`/projects/${ep.id}`}
                            className="truncate text-sm font-medium text-foreground hover:text-primary"
                          >
                            {ep.name}
                          </Link>
                          <ProjectStatusBadge status={ep.status} />
                          {ep.is_linked_library && (
                            <span className="rounded bg-secondary px-1.5 py-0.5 font-mono text-[10px] text-muted-foreground">
                              Bibliothèque
                            </span>
                          )}
                        </div>
                        <div className="mt-1 flex items-center gap-3 text-[11px] text-muted-foreground">
                          <span className="font-mono">
                            {ep.translated_count}/{ep.subtitle_count} lignes ({pct}%)
                          </span>
                          <div className="hidden h-1.5 w-28 overflow-hidden rounded-full bg-secondary sm:block">
                            <div
                              className={cn(
                                "h-full rounded-full transition-all",
                                isComplete ? "bg-emerald-400" : "bg-primary"
                              )}
                              style={{ width: `${pct}%` }}
                            />
                          </div>
                        </div>
                      </div>
                    </div>

                    <div className="flex flex-wrap items-center gap-1.5 shrink-0">
                      <Button
                        size="sm"
                        variant={isComplete ? "outline" : "default"}
                        className="h-8 px-2.5 text-xs"
                        disabled={isBusy || ep.subtitle_count === 0}
                        onClick={() => handleTranslateSingleEpisode(ep)}
                      >
                        {isBusy ? (
                          <Loader2 className="h-3.5 w-3.5 animate-spin" />
                        ) : isComplete ? (
                          <CheckCircle2 className="h-3.5 w-3.5 text-emerald-400" />
                        ) : (
                          <Sparkles className="h-3.5 w-3.5" />
                        )}
                        {isBusy
                          ? "En cours…"
                          : isComplete
                            ? "Retraduire"
                            : ep.translated_count > 0
                              ? "Reprendre"
                              : "Traduire"}
                      </Button>

                      {ep.source_type === "video" && (
                        <Button
                          size="sm"
                          variant="secondary"
                          className="h-8 px-2.5 text-xs"
                          asChild
                        >
                          <Link href={`/projects/${ep.id}?view=cinema`}>
                            <Play className="h-3.5 w-3.5 fill-current" />
                            Regarder
                          </Link>
                        </Button>
                      )}

                      <Button
                        size="sm"
                        variant="ghost"
                        className="h-8 px-2 text-xs"
                        asChild
                      >
                        <Link href={`/projects/${ep.id}`}>
                          Éditer
                          <ArrowUpRight className="h-3.5 w-3.5" />
                        </Link>
                      </Button>

                      <Button
                        size="icon"
                        variant="ghost"
                        className="h-8 w-8 text-muted-foreground hover:text-rose-400"
                        onClick={() => handleDeleteEpisode(ep)}
                        title="Supprimer cet épisode"
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                      </Button>
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </CardContent>
      </Card>

      {/* Shared Series Bible Modal */}
      <Dialog open={showBibleModal} onOpenChange={setShowBibleModal}>
        <DialogContent className="max-w-2xl">
          <DialogHeader>
            <DialogTitle className="flex items-center gap-2">
              <BookOpen className="h-4 w-4 text-primary" />
              Bible & Glossaire partagés · {series.name}
            </DialogTitle>
            <DialogDescription>
              Cette Bible est injectée automatiquement dans <strong>tous les épisodes</strong> de cette série (personnages, règles tu/vous, argot, surnoms). Vous n&apos;avez à la générer qu&apos;une seule fois pour toute la saison.
            </DialogDescription>
          </DialogHeader>

          <div className="space-y-3">
            <div className="flex items-center justify-between gap-2">
              <span className="font-mono text-[11px] text-muted-foreground">
                Modèle : {selectedModel}
              </span>
              <Button
                type="button"
                variant="outline"
                size="sm"
                disabled={generatingBible || series.total_cues === 0}
                onClick={handleGenerateSeriesBible}
              >
                {generatingBible ? (
                  <Loader2 className="h-3.5 w-3.5 animate-spin" />
                ) : (
                  <Sparkles className="h-3.5 w-3.5" />
                )}
                {bibleDraft.trim() ? "Régénérer par IA" : "Générer depuis les épisodes"}
              </Button>
            </div>

            <Textarea
              value={bibleDraft}
              onChange={(e) => setBibleDraft(e.target.value)}
              rows={12}
              placeholder="Personnages, règles de tutoiement/vouvoiement, glossaire d'argot (ex. water -> sherm/PCP)…"
              className="font-sans text-xs leading-relaxed"
            />
          </div>

          <DialogFooter>
            <Button
              type="button"
              variant="outline"
              onClick={() => setShowBibleModal(false)}
            >
              Fermer
            </Button>
            <Button
              type="button"
              disabled={savingBible}
              onClick={handleSaveSeriesBible}
            >
              {savingBible ? (
                <Loader2 className="h-3.5 w-3.5 animate-spin" />
              ) : (
                <Save className="h-3.5 w-3.5" />
              )}
              Sauvegarder pour toute la série
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
}
