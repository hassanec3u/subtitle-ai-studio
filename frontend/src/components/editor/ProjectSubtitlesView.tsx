"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  ArrowLeft,
  ArrowRight,
  BarChart3,
  BookOpen,
  CheckCircle2,
  CloudOff,
  Download,
  Edit3,
  Film,
  Flag,
  FolderOpen,
  Keyboard,
  Languages,
  Loader2,
  Monitor,
  Play,
  Plus,
  Replace,
  Save,
  Search,
  SkipForward,
  SlidersHorizontal,
  Sparkles,
  Subtitles,
  Trash2,
  Upload,
  X,
} from "lucide-react";
import { ApiErrorBanner } from "@/components/common/ApiErrorBanner";
import { EmptyState } from "@/components/common/EmptyState";
import { ProjectStatusBadge } from "@/components/common/StatusBadge";
import {
  DeleteProjectDialog,
  EditProjectDialog,
} from "@/components/dashboard/ProjectActionDialogs";
import {
  CostEstimateDialog,
  formatUsd,
} from "@/components/editor/CostEstimateDialog";
import { ExportDialog } from "@/components/editor/ExportDialog";
import { SubtitleTimeline } from "@/components/editor/SubtitleTimeline";
import { TranslationBibleDialog } from "@/components/editor/TranslationBibleDialog";
import { VideoPlayerPanel } from "@/components/editor/VideoPlayerPanel";
import { FileDropzone } from "@/components/uploader/FileDropzone";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import { Textarea } from "@/components/ui/textarea";
import {
  cn,
  formatCueDuration,
  formatDurationMs,
  getLanguageLabel,
} from "@/lib/utils";
import { jobsService } from "@/services/jobs.service";
import { providersService } from "@/services/providers.service";
import { settingsService } from "@/services/settings.service";
import { subtitlesService } from "@/services/subtitles.service";
import { videoService } from "@/services/video.service";
import type {
  AIProvider,
  MediaStreamInfo,
  ProcessingJob,
  ProjectCostEstimate,
  ReviewStatus,
  SubtitleEntry,
  SubtitleListResponse,
  SubtitleTrack,
} from "@/types";

const PROVIDER_LABELS: Record<string, string> = {
  openai: "OpenAI GPT-6",
};

const REVIEW_BADGE: Record<
  ReviewStatus,
  { label: string; variant: "secondary" | "info" | "warning" | "success" }
> = {
  untranslated: { label: "Non traduit", variant: "secondary" },
  draft: { label: "Brouillon", variant: "info" },
  needs_review: { label: "À vérifier", variant: "warning" },
  approved: { label: "Validé", variant: "success" },
};

type FilterMode = "all" | "issues" | "untranslated" | "needs_review" | "approved";
type SaveState = "saved" | "dirty" | "saving" | "error";

interface RowDraft {
  id: string;
  start_timecode: string;
  end_timecode: string;
  original_text: string;
  translated_text: string;
  review_status: ReviewStatus;
}

function getMaxLineLength(text: string): number {
  const lines = text.split("\n").map((l) => l.trim());
  return Math.max(0, ...lines.map((l) => l.length));
}

export function ProjectSubtitlesView({ projectId }: { projectId: string }) {
  const router = useRouter();
  const videoRef = useRef<HTMLVideoElement | null>(null);
  const rowRefs = useRef<Record<string, HTMLTableRowElement | null>>({});

  const [data, setData] = useState<SubtitleListResponse | null>(null);
  const [providers, setProviders] = useState<AIProvider[]>([]);
  // Always use OpenAI GPT-6
  const [selectedProvider, setSelectedProvider] = useState<string>("openai");
  const [selectedModel, setSelectedModel] = useState<string>("");
  const [autosaveDelayMs, setAutosaveDelayMs] = useState<number>(1800);

  // Async Jobs & Embedded Video Tracks state
  const [latestJob, setLatestJob] = useState<ProcessingJob | null>(null);
  const [embeddedTracks, setEmbeddedTracks] = useState<SubtitleTrack[]>([]);
  const [switchingTrack, setSwitchingTrack] = useState(false);
  const [attachingSrt, setAttachingSrt] = useState(false);
  const srtUploadInputRef = useRef<HTMLInputElement>(null);

  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  // Filters
  const [search, setSearch] = useState("");
  const [filterMode, setFilterMode] = useState<FilterMode>("all");

  // Video & Timeline Sync state
  const [localVideoUrl, setLocalVideoUrl] = useState<string | null>(null);
  const [currentTimeMs, setCurrentTimeMs] = useState(0);
  const [mediaDurationMs, setMediaDurationMs] = useState(0);
  const [isPlaying, setIsPlaying] = useState(false);
  const [selectedId, setSelectedId] = useState<string | null>(null);

  // Active row draft + Auto-save
  const [draft, setDraft] = useState<RowDraft | null>(null);
  const [saveState, setSaveState] = useState<SaveState>("saved");
  const [rowError, setRowError] = useState<string | null>(null);

  // Translation actions
  const [launchingTranslation, setLaunchingTranslation] = useState(false);
  const [retranslatingId, setRetranslatingId] = useState<string | null>(null);
  const [translationFeedback, setTranslationFeedback] = useState<{
    tone: "info" | "success" | "error";
    text: string;
  } | null>(null);

  // Collapsible utility drawers
  const [showShiftPanel, setShowShiftPanel] = useState(false);
  const [showReplacePanel, setShowReplacePanel] = useState(false);
  const [showShortcuts, setShowShortcuts] = useState(false);
  const [showExportDialog, setShowExportDialog] = useState(false);
  const [showBibleDialog, setShowBibleDialog] = useState(false);
  const [showCostDialog, setShowCostDialog] = useState(false);
  const [costEstimate, setCostEstimate] = useState<ProjectCostEstimate | null>(null);
  const [cinemaMode, setCinemaMode] = useState(false);
  const [mediaInfo, setMediaInfo] = useState<MediaStreamInfo | null>(null);
  const [liveStreamStartMs, setLiveStreamStartMs] = useState(0);
  const [resumeTimeMs, setResumeTimeMs] = useState<number | null>(null);
  const lastSavedPlaybackRef = useRef<number>(0);
  const [showEditProjectDialog, setShowEditProjectDialog] = useState(false);
  const [showDeleteProjectDialog, setShowDeleteProjectDialog] = useState(false);
  const [creatingCue, setCreatingCue] = useState(false);
  const [deletingCueId, setDeletingCueId] = useState<string | null>(null);

  // Timing shift state
  const [offsetMsInput, setOffsetMsInput] = useState("250");
  const [fromSeqInput, setFromSeqInput] = useState("");
  const [toSeqInput, setToSeqInput] = useState("");
  const [shifting, setShifting] = useState(false);
  const [shiftFeedback, setShiftFeedback] = useState<{
    tone: "success" | "error";
    text: string;
  } | null>(null);

  // Search & replace state
  const [findText, setFindText] = useState("");
  const [replaceText, setReplaceText] = useState("");
  const [replaceField, setReplaceField] = useState<"translated_text" | "original_text">(
    "translated_text"
  );
  const [caseSensitive, setCaseSensitive] = useState(false);
  const [replacing, setReplacing] = useState(false);
  const [replaceFeedback, setReplaceFeedback] = useState<{
    tone: "success" | "error";
    text: string;
  } | null>(null);

  const loadSubtitles = useCallback(async () => {
    setError(null);
    try {
      const res = await subtitlesService.list(projectId, {
        search: search || undefined,
        only_issues: filterMode === "issues",
        review_status:
          filterMode === "untranslated" ||
          filterMode === "needs_review" ||
          filterMode === "approved"
            ? filterMode
            : "all",
      });
      setData(res);
      setSelectedProvider("openai");
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Impossible de charger les sous-titres de ce projet."
      );
    } finally {
      setLoading(false);
    }
  }, [projectId, search, filterMode]);

  const loadLatestProjectJobs = useCallback(async () => {
    try {
      const jobs = await jobsService.list({ project_id: projectId, limit: 20 });
      const activeJob =
        jobs.find(
          (job) =>
            (job.job_type === "srt_parse" || job.job_type === "translation") &&
            (job.status === "queued" || job.status === "running")
        ) ?? null;
      const latestRelevant =
        activeJob ??
        jobs.find(
          (job) => job.job_type === "translation" || job.job_type === "srt_parse"
        ) ??
        null;
      setLatestJob(latestRelevant);
      return latestRelevant;
    } catch {
      return null;
    }
  }, [projectId]);

  useEffect(() => {
    if (data?.project.source_type === "video") {
      videoService
        .listSubtitleTracks(projectId)
        .then((tracks) => setEmbeddedTracks(tracks.filter((t) => t.is_text_based)))
        .catch(() => setEmbeddedTracks([]));
      videoService
        .getMediaInfo(projectId)
        .then((info) => {
          setMediaInfo(info);
          if (info.duration_ms > 0) {
            setMediaDurationMs(info.duration_ms);
          }
        })
        .catch(() => setMediaInfo(null));
    } else {
      setEmbeddedTracks([]);
      setMediaInfo(null);
    }
  }, [projectId, data?.project.source_type]);

  useEffect(() => {
    providersService
      .list()
      .then((list) => setProviders(list))
      .catch(() => {});
    settingsService
      .get()
      .then((s) => {
        // Keep autosave snappy (1.5s–5s) while respecting user preference ceiling
        const ms = Math.min(5000, Math.max(1200, s.autosave_interval_seconds * 250));
        setAutosaveDelayMs(ms);
      })
      .catch(() => {});
  }, []);

  useEffect(() => {
    const timer = setTimeout(() => {
      loadSubtitles();
      loadLatestProjectJobs();
    }, 150);
    return () => clearTimeout(timer);
  }, [loadSubtitles, loadLatestProjectJobs]);

  useEffect(() => {
    setSelectedProvider("openai");
  }, [data?.project.ai_provider]);

  // Keep selectedModel synced when switching AI provider in the editor
  useEffect(() => {
    const providerObj = providers.find(
      (p) => p.provider_name === selectedProvider
    );
    if (providerObj) {
      setSelectedModel((prev) =>
        prev && providerObj.available_models.includes(prev)
          ? prev
          : providerObj.selected_model
      );
    }
  }, [selectedProvider, providers]);

  // Revoke object URL on unmount
  useEffect(() => {
    return () => {
      if (localVideoUrl) URL.revokeObjectURL(localVideoUrl);
    };
  }, [localVideoUrl]);

  // Honor ?view=cinema query param & restore saved watch progress for this project
  useEffect(() => {
    if (typeof window === "undefined") return;
    const params = new URLSearchParams(window.location.search);
    if (params.get("view") === "cinema") {
      setCinemaMode(true);
    }
    try {
      const saved = window.localStorage.getItem(
        `subtitle-studio:playback:${projectId}`
      );
      if (saved) {
        const parsed = JSON.parse(saved) as { timeMs?: number };
        if (typeof parsed.timeMs === "number" && parsed.timeMs > 5000) {
          setResumeTimeMs(parsed.timeMs);
        }
      }
    } catch {
      // Ignore storage errors
    }
  }, [projectId]);

  // Persist watch progress every ~2s so the user can resume right where they left off
  useEffect(() => {
    if (typeof window === "undefined" || currentTimeMs < 3000) return;
    if (Math.abs(currentTimeMs - lastSavedPlaybackRef.current) < 2000) return;
    lastSavedPlaybackRef.current = currentTimeMs;
    try {
      window.localStorage.setItem(
        `subtitle-studio:playback:${projectId}`,
        JSON.stringify({ timeMs: currentTimeMs, updatedAt: Date.now() })
      );
    } catch {
      // Ignore storage quota errors
    }
  }, [projectId, currentTimeMs]);

  const project = data?.project;
  const stats = data?.stats;
  const entries = useMemo(() => data?.items ?? [], [data?.items]);
  const threshold = stats?.max_chars_threshold ?? 42;
  const hasCues = (stats?.total_cues ?? 0) > 0;
  const hasUntranslated =
    hasCues && (stats?.translated_cues ?? 0) < (stats?.total_cues ?? 0);

  // Live cost preview in toolbar whenever provider, model, or translation progress changes
  useEffect(() => {
    if (!hasCues || !selectedProvider) {
      setCostEstimate(null);
      return;
    }
    let cancelled = false;
    const timer = setTimeout(() => {
      subtitlesService
        .getCostEstimate(projectId, {
          provider: selectedProvider,
          model: selectedModel || undefined,
          mode: hasUntranslated ? "resume" : "all",
          use_two_pass: true,
        })
        .then((res) => {
          if (!cancelled) setCostEstimate(res);
        })
        .catch(() => {});
    }, 200);
    return () => {
      cancelled = true;
      clearTimeout(timer);
    };
  }, [
    projectId,
    hasCues,
    hasUntranslated,
    selectedProvider,
    selectedModel,
    stats?.translated_cues,
    project?.translation_bible,
  ]);

  const isLiveStream = !localVideoUrl && mediaInfo?.streaming_mode === "live_transcode";
  const serverVideoSrc =
    project?.source_type === "video"
      ? videoService.getMediaUrl(
          projectId,
          isLiveStream ? liveStreamStartMs / 1000 : undefined
        )
      : null;
  const effectiveVideoSrc = localVideoUrl ?? serverVideoSrc;

  const totalDurationMs = useMemo(() => {
    const cuesEnd = stats?.total_duration_ms ?? 0;
    return Math.max(mediaDurationMs, cuesEnd, 10_000);
  }, [mediaDurationMs, stats?.total_duration_ms]);

  // Active cue matching current playback time (reflecting unsaved draft live!)
  const activeCue = useMemo(() => {
    const match =
      entries.find(
        (entry) =>
          currentTimeMs >= entry.start_time && currentTimeMs <= entry.end_time
      ) ?? null;
    if (!match) return null;
    if (draft && draft.id === match.id) {
      return {
        ...match,
        original_text: draft.original_text,
        translated_text: draft.translated_text,
      };
    }
    return match;
  }, [entries, currentTimeMs, draft]);

  const isJobActive =
    latestJob?.status === "queued" || latestJob?.status === "running";

  // Poll active Celery translation or extraction job every 2s
  useEffect(() => {
    if (!isJobActive) return;

    const interval = setInterval(async () => {
      const currentJob = await loadLatestProjectJobs();
      await loadSubtitles();

      if (currentJob?.status === "completed") {
        setTranslationFeedback({
          tone: "success",
          text:
            currentJob.job_type === "srt_parse"
              ? "Extraction des sous-titres terminée ! Vous pouvez maintenant lancer la traduction IA."
              : "Traduction IA terminée avec succès. Vous pouvez relire et ajuster les lignes ci-dessous.",
        });
      } else if (currentJob?.status === "failed") {
        setTranslationFeedback({
          tone: "error",
          text:
            currentJob.error_message ||
            (currentJob.job_type === "srt_parse"
              ? "L'extraction des sous-titres intégrés a échoué."
              : "La traduction a été interrompue. Les lots déjà traités ont été sauvegardés."),
        });
      }
    }, 2000);

    return () => clearInterval(interval);
  }, [isJobActive, loadLatestProjectJobs, loadSubtitles]);

  // Synthetic clock when playing without an HTML5 video element
  useEffect(() => {
    if (!isPlaying || effectiveVideoSrc) return;
    const tickMs = 100;
    const timer = setInterval(() => {
      setCurrentTimeMs((prev) => {
        const next = prev + tickMs;
        if (next >= totalDurationMs) {
          setIsPlaying(false);
          return totalDurationMs;
        }
        return next;
      });
    }, tickMs);
    return () => clearInterval(timer);
  }, [isPlaying, effectiveVideoSrc, totalDurationMs]);

  // Flush current dirty draft to FastAPI/PostgreSQL
  const flushDraft = useCallback(
    async (draftToSave: RowDraft | null): Promise<boolean> => {
      if (!draftToSave) return true;
      setSaveState("saving");
      setRowError(null);
      try {
        const updated = await subtitlesService.updateEntry(
          projectId,
          draftToSave.id,
          {
            start_timecode: draftToSave.start_timecode.trim(),
            end_timecode: draftToSave.end_timecode.trim(),
            original_text: draftToSave.original_text,
            translated_text: draftToSave.translated_text,
            review_status: draftToSave.review_status,
          }
        );
        setData((prev) => {
          if (!prev) return prev;
          const nextItems = prev.items.map((item) =>
            item.id === updated.id ? updated : item
          );
          const translatedCount = nextItems.filter((i) =>
            Boolean(i.translated_text.trim())
          ).length;
          return {
            ...prev,
            items: nextItems,
            stats: {
              ...prev.stats,
              translated_cues: translatedCount,
            },
          };
        });
        setSaveState("saved");
        return true;
      } catch (err) {
        setSaveState("error");
        setRowError(
          err instanceof Error
            ? err.message
            : "Impossible de sauvegarder cette modification."
        );
        return false;
      }
    },
    [projectId]
  );

  // Debounced auto-save whenever the active draft becomes dirty
  useEffect(() => {
    if (saveState !== "dirty" || !draft) return;
    const timer = setTimeout(() => {
      flushDraft(draft);
    }, autosaveDelayMs);
    return () => clearTimeout(timer);
  }, [saveState, draft, autosaveDelayMs, flushDraft]);

  // Video seek & play controls
  const seekToMs = useCallback(
    (ms: number) => {
      const clamped = Math.max(0, Math.min(totalDurationMs, ms));
      setCurrentTimeMs(clamped);
      if (isLiveStream) {
        setLiveStreamStartMs(clamped);
        return;
      }
      const video = videoRef.current;
      if (video && effectiveVideoSrc) {
        video.currentTime = clamped / 1000;
      }
    },
    [totalDurationMs, effectiveVideoSrc, isLiveStream]
  );

  const togglePlay = useCallback(() => {
    const video = videoRef.current;
    if (video && effectiveVideoSrc) {
      if (video.paused) {
        video.play().catch(() => {});
      } else {
        video.pause();
      }
    } else {
      setIsPlaying((prev) => !prev);
    }
  }, [effectiveVideoSrc]);

  const stepSeconds = useCallback(
    (deltaSeconds: number) => {
      seekToMs(currentTimeMs + deltaSeconds * 1000);
    },
    [currentTimeMs, seekToMs]
  );

  const selectCue = useCallback(
    async (entry: SubtitleEntry, shouldSeek = true) => {
      if (saveState === "dirty" && draft && draft.id !== entry.id) {
        await flushDraft(draft);
      }
      setSelectedId(entry.id);
      setDraft({
        id: entry.id,
        start_timecode: entry.start_timecode,
        end_timecode: entry.end_timecode,
        original_text: entry.original_text,
        translated_text: entry.translated_text,
        review_status: entry.review_status,
      });
      setSaveState("saved");
      if (shouldSeek) {
        seekToMs(entry.start_time);
      }
      rowRefs.current[entry.id]?.scrollIntoView({
        behavior: "smooth",
        block: "nearest",
      });
    },
    [saveState, draft, flushDraft, seekToMs]
  );

  const navigateCue = useCallback(
    (delta: -1 | 1) => {
      if (entries.length === 0) return;
      const idx = entries.findIndex((e) => e.id === selectedId);
      const nextIdx =
        idx === -1
          ? delta > 0
            ? 0
            : entries.length - 1
          : Math.min(entries.length - 1, Math.max(0, idx + delta));
      selectCue(entries[nextIdx], true);
    },
    [entries, selectedId, selectCue]
  );

  // Global Studio Keyboard Shortcuts
  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      const target = e.target as HTMLElement | null;
      const isTyping =
        target &&
        (target.tagName === "INPUT" ||
          target.tagName === "TEXTAREA" ||
          target.isContentEditable);

      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "s") {
        e.preventDefault();
        if (draft) flushDraft(draft);
        return;
      }

      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "h") {
        e.preventDefault();
        setShowReplacePanel((prev) => !prev);
        return;
      }

      if (e.altKey && e.key === "ArrowLeft") {
        e.preventDefault();
        stepSeconds(-2);
        return;
      }
      if (e.altKey && e.key === "ArrowRight") {
        e.preventDefault();
        stepSeconds(2);
        return;
      }
      if (e.altKey && e.key === "ArrowUp") {
        e.preventDefault();
        navigateCue(-1);
        return;
      }
      if (e.altKey && e.key === "ArrowDown") {
        e.preventDefault();
        navigateCue(1);
        return;
      }

      if (!isTyping && e.code === "Space") {
        e.preventDefault();
        togglePlay();
      }
    };

    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [draft, flushDraft, navigateCue, stepSeconds, togglePlay]);

  const updateDraftField = <K extends keyof RowDraft>(key: K, value: RowDraft[K]) => {
    setDraft((prev) => (prev ? { ...prev, [key]: value } : prev));
    setSaveState("dirty");
  };

  const handleStartTranslation = async (mode: "resume" | "all") => {
    if (saveState === "dirty" && draft) await flushDraft(draft);
    setLaunchingTranslation(true);
    setTranslationFeedback(null);
    setRowError(null);
    try {
      const job = await subtitlesService.startTranslation(projectId, {
        mode,
        ai_provider: selectedProvider,
        model: selectedModel || undefined,
        use_two_pass: true,
      });
      setLatestJob(job);
      setTranslationFeedback({
        tone: "info",
        text: `Traduction 2 passes démarrée via ${PROVIDER_LABELS[selectedProvider] ?? selectedProvider} (${selectedModel || "modèle par défaut"}).`,
      });
    } catch (err) {
      setTranslationFeedback({
        tone: "error",
        text:
          err instanceof Error
            ? err.message
            : "Impossible de démarrer la traduction IA.",
      });
    } finally {
      setLaunchingTranslation(false);
    }
  };

  const handleSwitchEmbeddedTrack = async (subtitleIndex: number) => {
    setSwitchingTrack(true);
    setTranslationFeedback(null);
    setRowError(null);
    try {
      const res = await videoService.extractTrack(projectId, subtitleIndex);
      setDraft(null);
      setSelectedId(null);
      if (res.subtitle_count === 0 && res.warnings.length > 0) {
        setTranslationFeedback({
          tone: "info",
          text: res.warnings[0],
        });
        await loadLatestProjectJobs();
      } else {
        setTranslationFeedback({
          tone: "success",
          text: `Piste #${subtitleIndex + 1} (${res.selected_track?.language?.toUpperCase() ?? res.selected_track?.codec_name ?? "SRT"}) extraite : ${res.subtitle_count} sous-titres chargés.`,
        });
      }
      await loadSubtitles();
    } catch (err) {
      setTranslationFeedback({
        tone: "error",
        text:
          err instanceof Error
            ? err.message
            : "Impossible d'extraire cette piste de sous-titres.",
      });
    } finally {
      setSwitchingTrack(false);
    }
  };

  const handleAttachManualSrt = async (file: File) => {
    if (!file.name.toLowerCase().endsWith(".srt")) {
      setTranslationFeedback({
        tone: "error",
        text: "Format invalide : sélectionnez un fichier .srt.",
      });
      return;
    }
    setAttachingSrt(true);
    setTranslationFeedback(null);
    setRowError(null);
    try {
      const res = await subtitlesService.attachSrt(projectId, file);
      setDraft(null);
      setSelectedId(null);
      setTranslationFeedback({
        tone: "success",
        text: `Fichier ${file.name} importé : ${res.subtitle_count} sous-titres synchronisés avec le projet.`,
      });
      await loadSubtitles();
    } catch (err) {
      setTranslationFeedback({
        tone: "error",
        text:
          err instanceof Error
            ? err.message
            : "Impossible d'importer ce fichier SRT.",
      });
    } finally {
      setAttachingSrt(false);
    }
  };

  const handleCreateSubtitleCue = async () => {
    if (saveState === "dirty" && draft) await flushDraft(draft);
    setCreatingCue(true);
    setRowError(null);
    try {
      const startMs = Math.max(0, Math.round(currentTimeMs));
      const endMs = startMs + 2500;
      const created = await subtitlesService.createEntry(projectId, {
        start_time: startMs,
        end_time: endMs,
        original_text: "Nouveau sous-titre",
        translated_text: "",
      });
      await loadSubtitles();
      setSelectedId(created.id);
      setDraft({
        id: created.id,
        start_timecode: created.start_timecode,
        end_timecode: created.end_timecode,
        original_text: created.original_text,
        translated_text: created.translated_text,
        review_status: created.review_status,
      });
      setSaveState("saved");
    } catch (err) {
      setRowError(
        err instanceof Error
          ? err.message
          : "Impossible d'ajouter une nouvelle ligne."
      );
    } finally {
      setCreatingCue(false);
    }
  };

  const handleDeleteSubtitleCue = async (entry: SubtitleEntry) => {
    setDeletingCueId(entry.id);
    setRowError(null);
    try {
      await subtitlesService.deleteEntry(projectId, entry.id);
      if (selectedId === entry.id) {
        setSelectedId(null);
        setDraft(null);
        setSaveState("saved");
      }
      await loadSubtitles();
    } catch (err) {
      setRowError(
        err instanceof Error
          ? err.message
          : `Impossible de supprimer la ligne #${entry.sequence_number}.`
      );
    } finally {
      setDeletingCueId(null);
    }
  };

  const handleRetranslateEntry = async (entry: SubtitleEntry) => {
    setRetranslatingId(entry.id);
    setRowError(null);
    try {
      const updated = await subtitlesService.retranslateEntry(
        projectId,
        entry.id,
        {
          ai_provider: selectedProvider,
          model: selectedModel || undefined,
        }
      );
      await loadSubtitles();
      if (draft?.id === updated.id) {
        setDraft({
          id: updated.id,
          start_timecode: updated.start_timecode,
          end_timecode: updated.end_timecode,
          original_text: updated.original_text,
          translated_text: updated.translated_text,
          review_status: updated.review_status,
        });
        setSaveState("saved");
      }
    } catch (err) {
      setRowError(
        err instanceof Error
          ? err.message
          : `Impossible de retraduire la ligne #${entry.sequence_number}.`
      );
    } finally {
      setRetranslatingId(null);
    }
  };

  const handleQuickStatus = async (
    entry: SubtitleEntry,
    nextStatus: ReviewStatus
  ) => {
    setRowError(null);
    try {
      const updated = await subtitlesService.updateEntry(projectId, entry.id, {
        review_status: nextStatus,
      });
      if (draft?.id === updated.id) {
        setDraft((prev) => (prev ? { ...prev, review_status: updated.review_status } : prev));
      }
      await loadSubtitles();
    } catch (err) {
      setRowError(
        err instanceof Error ? err.message : "Impossible de modifier le statut."
      );
    }
  };

  const applyShift = async (customOffset?: number) => {
    const parsedOffset =
      customOffset !== undefined ? customOffset : Number(offsetMsInput);
    if (!Number.isFinite(parsedOffset) || parsedOffset === 0) {
      setShiftFeedback({
        tone: "error",
        text: "Saisissez un décalage différent de 0 ms.",
      });
      return;
    }

    setShifting(true);
    setShiftFeedback(null);
    try {
      const fromSeq = fromSeqInput.trim() ? Number(fromSeqInput) : undefined;
      const toSeq = toSeqInput.trim() ? Number(toSeqInput) : undefined;
      const res = await subtitlesService.shiftTimings(projectId, {
        offset_ms: Math.trunc(parsedOffset),
        from_sequence: fromSeq,
        to_sequence: toSeq,
      });
      const sign = res.offset_ms > 0 ? "+" : "";
      setShiftFeedback({
        tone: "success",
        text: `${res.updated_count} sous-titre(s) décalé(s) de ${sign}${res.offset_ms} ms.`,
      });
      setDraft(null);
      await loadSubtitles();
    } catch (err) {
      setShiftFeedback({
        tone: "error",
        text: err instanceof Error ? err.message : "Échec du décalage.",
      });
    } finally {
      setShifting(false);
    }
  };

  const handleReplaceAll = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!findText.trim()) return;
    if (saveState === "dirty" && draft) await flushDraft(draft);

    setReplacing(true);
    setReplaceFeedback(null);
    try {
      const res = await subtitlesService.replaceText(projectId, {
        find_text: findText,
        replace_text: replaceText,
        field: replaceField,
        case_sensitive: caseSensitive,
      });
      setReplaceFeedback({
        tone: "success",
        text:
          res.total_replacements > 0
            ? `${res.total_replacements} occurrence(s) remplacée(s) sur ${res.updated_cues} ligne(s).`
            : "Aucune occurrence trouvée.",
      });
      setDraft(null);
      await loadSubtitles();
    } catch (err) {
      setReplaceFeedback({
        tone: "error",
        text: err instanceof Error ? err.message : "Échec du remplacement.",
      });
    } finally {
      setReplacing(false);
    }
  };

  const activeProviderObj = providers.find(
    (p) => p.provider_name === selectedProvider
  );

  return (
    <div className="space-y-4">
      {/* TOP STUDIO TOOLBAR */}
      <div className="flex flex-col gap-3 rounded-lg border border-border bg-card px-4 py-3 xl:flex-row xl:items-center xl:justify-between">
        <div className="flex flex-wrap items-center gap-2.5 min-w-0">
          <Button variant="ghost" size="icon" className="h-8 w-8 shrink-0" asChild>
            <Link
              href={project?.series_id ? `/series/${project.series_id}` : "/projects"}
              title={
                project?.series_id
                  ? `Retour à la série ${project.series_name ?? ""}`
                  : "Retour à Mes projets"
              }
            >
              <ArrowLeft className="h-4 w-4" />
            </Link>
          </Button>
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-2">
              {project?.series_id && (
                <Link
                  href={`/series/${project.series_id}`}
                  className="inline-flex items-center gap-1 rounded border border-primary/30 bg-primary/10 px-2 py-0.5 text-[11px] font-medium text-indigo-300 hover:bg-primary/20"
                  title="Ouvrir la série / dossier"
                >
                  <FolderOpen className="h-3 w-3" />
                  {project.series_name ?? "Série"}
                </Link>
              )}
              {project?.episode_number != null && (
                <span className="rounded bg-secondary px-1.5 py-0.5 font-mono text-[11px] font-semibold text-foreground">
                  Ep. {String(project.episode_number).padStart(2, "0")}
                </span>
              )}
              <h1 className="truncate text-base font-semibold tracking-tight text-foreground">
                {project?.name ?? "Chargement…"}
              </h1>
              {project && <ProjectStatusBadge status={project.status} />}
              {project && (
                <span className="inline-flex items-center gap-1 rounded border border-border bg-secondary/60 px-1.5 py-0.5 text-[11px] text-muted-foreground">
                  <Languages className="h-3 w-3" />
                  {getLanguageLabel(project.source_language)}
                  <ArrowRight className="h-2.5 w-2.5" />
                  {getLanguageLabel(project.target_language)}
                </span>
              )}
              {project?.next_episode_id && (
                <Button
                  variant="secondary"
                  size="sm"
                  className="h-6 gap-1 px-2 text-[11px]"
                  onClick={() =>
                    router.push(
                      `/projects/${project.next_episode_id}${cinemaMode ? "?view=cinema" : ""}`
                    )
                  }
                  title={`Passer à : ${project.next_episode_name ?? "Épisode suivant"} (Shift+N)`}
                >
                  Épisode suivant
                  <SkipForward className="h-3 w-3" />
                </Button>
              )}
            </div>
            <div className="mt-0.5 flex flex-wrap items-center gap-3 text-[11px] text-muted-foreground">
              <span className="font-mono">{project?.source_file}</span>
              {stats && (
                <>
                  <span>·</span>
                  <span>
                    {stats.translated_cues}/{stats.total_cues} traduits
                  </span>
                  <span>·</span>
                  <span>Durée {formatDurationMs(stats.total_duration_ms)}</span>
                </>
              )}
              <span>·</span>
              <span
                className={cn(
                  "inline-flex items-center gap-1 font-medium",
                  saveState === "saved" && "text-emerald-400",
                  saveState === "dirty" && "text-amber-300",
                  saveState === "saving" && "text-sky-300",
                  saveState === "error" && "text-rose-400"
                )}
              >
                {saveState === "saved" && (
                  <>
                    <CheckCircle2 className="h-3.5 w-3.5" />
                    Sauvegardé
                  </>
                )}
                {saveState === "dirty" && (
                  <>
                    <Save className="h-3 w-3" />
                    Modifications en attente…
                  </>
                )}
                {saveState === "saving" && (
                  <>
                    <Loader2 className="h-3 w-3 animate-spin" />
                    Sauvegarde…
                  </>
                )}
                {saveState === "error" && (
                  <>
                    <CloudOff className="h-3.5 w-3.5" />
                    Erreur de sauvegarde
                  </>
                )}
              </span>
            </div>
          </div>
        </div>

        {/* Right toolbar actions */}
        <div className="flex flex-wrap items-center gap-2">
          {activeProviderObj && activeProviderObj.available_models.length > 0 && (
            <Select
              value={selectedModel || activeProviderObj.selected_model}
              onValueChange={setSelectedModel}
              disabled={isJobActive}
            >
              <SelectTrigger
                className="h-8 w-44 font-mono text-[11px]"
                title="Modèle OpenAI GPT-6 utilisé pour la traduction"
              >
                <SelectValue />
              </SelectTrigger>
              <SelectContent className="max-h-72 overflow-y-auto">
                {activeProviderObj.available_models.map((m) => (
                  <SelectItem key={m} value={m} className="font-mono text-xs">
                    {m}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          )}

          <Button
            variant={project?.translation_bible ? "secondary" : "outline"}
            size="sm"
            className="h-8"
            disabled={!hasCues || isJobActive}
            onClick={() => setShowBibleDialog(true)}
            title="Bible de traduction & Glossaire (Passe 1)"
          >
            <BookOpen className="h-3.5 w-3.5" />
            Bible
            {project?.translation_bible && (
              <span className="h-1.5 w-1.5 rounded-full bg-emerald-400" />
            )}
          </Button>

          <Button
            variant="outline"
            size="sm"
            className="h-8 gap-1.5 border-emerald-500/30 bg-emerald-500/5 text-emerald-300 hover:bg-emerald-500/15 hover:text-emerald-200"
            disabled={!hasCues}
            onClick={() => setShowCostDialog(true)}
            title="Analytique & estimation de coût par modèle pour cette vidéo"
          >
            <BarChart3 className="h-3.5 w-3.5" />
            <span className="font-mono text-[11px]">
              {costEstimate
                ? `~${formatUsd(costEstimate.selected.estimated_cost_usd)}`
                : "Coût IA"}
            </span>
          </Button>

          <Button
            size="sm"
            className="h-8"
            disabled={!hasCues || launchingTranslation || isJobActive}
            onClick={() =>
              handleStartTranslation(hasUntranslated ? "resume" : "all")
            }
          >
            {launchingTranslation || isJobActive ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin" />
            ) : (
              <Sparkles className="h-3.5 w-3.5" />
            )}
            {isJobActive
              ? latestJob?.job_type === "srt_parse"
                ? `Extraction (${latestJob?.progress ?? 0}%)`
                : `IA (${latestJob?.progress ?? 0}%)`
              : (stats?.translated_cues ?? 0) > 0 && hasUntranslated
                ? "Reprendre IA"
                : "Traduire IA"}
          </Button>

          <Button
            variant={showReplacePanel ? "secondary" : "outline"}
            size="sm"
            className="h-8"
            onClick={() => setShowReplacePanel((p) => !p)}
            title="Rechercher et remplacer (Ctrl+H)"
          >
            <Replace className="h-3.5 w-3.5" />
            Remplacer
          </Button>

          <Button
            variant={showShiftPanel ? "secondary" : "outline"}
            size="sm"
            className="h-8"
            onClick={() => setShowShiftPanel((p) => !p)}
          >
            <SlidersHorizontal className="h-3.5 w-3.5" />
            Timings
          </Button>

          <Button
            variant={showShortcuts ? "secondary" : "ghost"}
            size="icon"
            className="h-8 w-8"
            onClick={() => setShowShortcuts((p) => !p)}
            title="Raccourcis clavier"
            aria-label="Afficher les raccourcis clavier"
          >
            <Keyboard className="h-4 w-4" />
          </Button>

          <input
            ref={srtUploadInputRef}
            type="file"
            accept=".srt"
            className="hidden"
            onChange={(e) => {
              const file = e.target.files?.[0];
              if (file) handleAttachManualSrt(file);
              e.target.value = "";
            }}
          />

          <Button
            variant="outline"
            size="sm"
            className="h-8"
            disabled={attachingSrt || isJobActive}
            onClick={() => srtUploadInputRef.current?.click()}
            title="Importer ou remplacer manuellement le fichier .srt de ce projet"
          >
            {attachingSrt ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin" />
            ) : (
              <Upload className="h-3.5 w-3.5" />
            )}
            Importer .srt
          </Button>

          <Button
            variant={cinemaMode ? "default" : "outline"}
            size="sm"
            className="h-8"
            onClick={() => setCinemaMode((prev) => !prev)}
            title={
              cinemaMode
                ? "Revenir à l'éditeur bilingue (T)"
                : "Basculer en mode lecteur Cinéma pleine largeur (T)"
            }
          >
            <Monitor className="h-3.5 w-3.5" />
            {cinemaMode ? "Mode Studio" : "Cinéma"}
          </Button>

          <Button
            variant="secondary"
            size="sm"
            className="h-8"
            disabled={!hasCues}
            onClick={() => setShowExportDialog(true)}
          >
            <Download className="h-3.5 w-3.5" />
            Exporter
          </Button>

          <Button
            variant="ghost"
            size="icon"
            className="h-8 w-8 text-muted-foreground hover:text-foreground"
            disabled={!project}
            onClick={() => setShowEditProjectDialog(true)}
            title="Modifier le projet"
            aria-label="Modifier le projet"
          >
            <Edit3 className="h-3.5 w-3.5" />
          </Button>

          <Button
            variant="ghost"
            size="icon"
            className="h-8 w-8 text-muted-foreground hover:text-rose-400"
            disabled={!project}
            onClick={() => setShowDeleteProjectDialog(true)}
            title="Supprimer le projet"
            aria-label="Supprimer le projet"
          >
            <Trash2 className="h-3.5 w-3.5" />
          </Button>
        </div>
      </div>

      {error && <ApiErrorBanner message={error} onRetry={loadSubtitles} />}

      {/* Keyboard shortcuts quick bar */}
      {showShortcuts && (
        <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-border bg-secondary/35 px-4 py-2.5 text-[11px] text-muted-foreground">
          <div className="flex flex-wrap items-center gap-x-4 gap-y-1.5">
            <span>
              <kbd className="rounded border border-border bg-card px-1.5 py-0.5 font-mono text-foreground">
                Espace / K
              </kbd>{" "}
              Lecture / Pause
            </span>
            <span>
              <kbd className="rounded border border-border bg-card px-1.5 py-0.5 font-mono text-foreground">
                F
              </kbd>{" "}
              Plein écran
            </span>
            <span>
              <kbd className="rounded border border-border bg-card px-1.5 py-0.5 font-mono text-foreground">
                T
              </kbd>{" "}
              Mode Cinéma
            </span>
            <span>
              <kbd className="rounded border border-border bg-card px-1.5 py-0.5 font-mono text-foreground">
                ← / →
              </kbd>{" "}
              ±5s (J/L ±10s)
            </span>
            <span>
              <kbd className="rounded border border-border bg-card px-1.5 py-0.5 font-mono text-foreground">
                C / S / M
              </kbd>{" "}
              Sous-titres / SDH / Muet
            </span>
            <span>
              <kbd className="rounded border border-border bg-card px-1.5 py-0.5 font-mono text-foreground">
                Shift + N
              </kbd>{" "}
              Épisode suivant
            </span>
            <span>
              <kbd className="rounded border border-border bg-card px-1.5 py-0.5 font-mono text-foreground">
                G / H
              </kbd>{" "}
              Synchro ±100ms
            </span>
            <span>
              <kbd className="rounded border border-border bg-card px-1.5 py-0.5 font-mono text-foreground">
                [ / ]
              </kbd>{" "}
              Vitesse
            </span>
            <span>
              <kbd className="rounded border border-border bg-card px-1.5 py-0.5 font-mono text-foreground">
                Alt + ↑ / ↓
              </kbd>{" "}
              Ligne préc. / suiv.
            </span>
            <span>
              <kbd className="rounded border border-border bg-card px-1.5 py-0.5 font-mono text-foreground">
                Ctrl + S
              </kbd>{" "}
              Sauvegarder
            </span>
          </div>
          <button
            type="button"
            onClick={() => setShowShortcuts(false)}
            className="hover:text-foreground"
            aria-label="Fermer les raccourcis"
          >
            <X className="h-3.5 w-3.5" />
          </button>
        </div>
      )}

      {/* Search & Replace Panel */}
      {showReplacePanel && (
        <Card className="border-primary/30 bg-card/95">
          <CardContent className="p-4">
            <form
              onSubmit={handleReplaceAll}
              className="grid grid-cols-1 gap-3 md:grid-cols-12 md:items-end"
            >
              <div className="space-y-1 md:col-span-3">
                <Label htmlFor="find-text">Rechercher</Label>
                <Input
                  id="find-text"
                  value={findText}
                  onChange={(e) => setFindText(e.target.value)}
                  placeholder="Mot ou expression…"
                  className="h-8 text-xs"
                  required
                />
              </div>
              <div className="space-y-1 md:col-span-3">
                <Label htmlFor="replace-text">Remplacer par</Label>
                <Input
                  id="replace-text"
                  value={replaceText}
                  onChange={(e) => setReplaceText(e.target.value)}
                  placeholder="Nouveau texte…"
                  className="h-8 text-xs"
                />
              </div>
              <div className="space-y-1 md:col-span-2">
                <Label>Colonne cible</Label>
                <Select
                  value={replaceField}
                  onValueChange={(v) =>
                    setReplaceField(v as "translated_text" | "original_text")
                  }
                >
                  <SelectTrigger className="h-8 text-xs">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="translated_text">Français (Cible)</SelectItem>
                    <SelectItem value="original_text">Anglais (Source)</SelectItem>
                  </SelectContent>
                </Select>
              </div>
              <div className="flex items-center gap-2 md:col-span-2">
                <input
                  id="case-sensitive"
                  type="checkbox"
                  checked={caseSensitive}
                  onChange={(e) => setCaseSensitive(e.target.checked)}
                  className="h-3.5 w-3.5 accent-primary"
                />
                <Label htmlFor="case-sensitive" className="cursor-pointer">
                  Respecter casse
                </Label>
              </div>
              <div className="flex items-center gap-1.5 md:col-span-2">
                <Button
                  type="submit"
                  size="sm"
                  className="h-8 flex-1"
                  disabled={replacing || !findText.trim()}
                >
                  {replacing ? "…" : "Tout remplacer"}
                </Button>
                <Button
                  type="button"
                  variant="ghost"
                  size="icon"
                  className="h-8 w-8"
                  onClick={() => setShowReplacePanel(false)}
                >
                  <X className="h-3.5 w-3.5" />
                </Button>
              </div>
            </form>
            {replaceFeedback && (
              <p
                className={cn(
                  "mt-2.5 text-xs",
                  replaceFeedback.tone === "success"
                    ? "text-emerald-300"
                    : "text-rose-300"
                )}
              >
                {replaceFeedback.text}
              </p>
            )}
          </CardContent>
        </Card>
      )}

      {/* Timing Shift Panel */}
      {showShiftPanel && (
        <Card className="border-primary/30 bg-card/95">
          <CardHeader className="flex flex-row items-center justify-between space-y-0 border-b border-border py-3">
            <CardTitle className="text-xs">
              Décalage de synchronisation (ms)
            </CardTitle>
            <Button
              variant="ghost"
              size="icon"
              className="h-7 w-7"
              onClick={() => setShowShiftPanel(false)}
            >
              <X className="h-3.5 w-3.5" />
            </Button>
          </CardHeader>
          <CardContent className="space-y-3 pt-3">
            <div className="flex flex-wrap items-center gap-2">
              {[-500, -100, 100, 500].map((preset) => (
                <Button
                  key={preset}
                  type="button"
                  variant="outline"
                  size="sm"
                  disabled={shifting}
                  onClick={() => applyShift(preset)}
                  className="h-7 font-mono text-xs"
                >
                  {preset > 0 ? `+${preset}` : preset} ms
                </Button>
              ))}
              <Input
                type="number"
                value={offsetMsInput}
                onChange={(e) => setOffsetMsInput(e.target.value)}
                placeholder="ms"
                className="h-7 w-24 font-mono text-xs"
              />
              <Input
                type="number"
                min={1}
                value={fromSeqInput}
                onChange={(e) => setFromSeqInput(e.target.value)}
                placeholder="De #"
                className="h-7 w-20 font-mono text-xs"
              />
              <Input
                type="number"
                min={1}
                value={toSeqInput}
                onChange={(e) => setToSeqInput(e.target.value)}
                placeholder="À #"
                className="h-7 w-20 font-mono text-xs"
              />
              <Button
                type="button"
                size="sm"
                className="h-7"
                disabled={shifting}
                onClick={() => applyShift()}
              >
                Appliquer
              </Button>
            </div>
            {shiftFeedback && (
              <p
                className={cn(
                  "text-xs",
                  shiftFeedback.tone === "success"
                    ? "text-emerald-300"
                    : "text-rose-300"
                )}
              >
                {shiftFeedback.text}
              </p>
            )}
          </CardContent>
        </Card>
      )}

      {/* Embedded Subtitle Track Selector (multiple tracks, or single track waiting to be extracted) */}
      {project?.source_type === "video" &&
        (embeddedTracks.length > 1 ||
          (embeddedTracks.length === 1 && entries.length === 0)) && (
        <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-border bg-card px-4 py-2.5 text-xs">
          <div className="flex items-center gap-2 text-muted-foreground">
            <Film className="h-3.5 w-3.5 text-primary" />
            <span>
              Cette vidéo contient{" "}
              <strong className="text-foreground">
                {embeddedTracks.length} piste(s) de sous-titres texte
              </strong>{" "}
              intégrée(s) — cliquez pour extraire :
            </span>
          </div>
          <div className="flex flex-wrap items-center gap-1.5">
            {embeddedTracks.map((track) => (
              <Button
                key={track.subtitle_index}
                type="button"
                variant="outline"
                size="sm"
                className="h-7 text-xs"
                disabled={switchingTrack || isJobActive}
                onClick={() => handleSwitchEmbeddedTrack(track.subtitle_index)}
              >
                {switchingTrack ? (
                  <Loader2 className="h-3 w-3 animate-spin" />
                ) : (
                  <Subtitles className="h-3 w-3" />
                )}
                #{track.subtitle_index + 1} ·{" "}
                {track.language ? getLanguageLabel(track.language) : track.codec_name}
                {track.title ? ` (${track.title})` : ""}
              </Button>
            ))}
          </div>
        </div>
      )}

      {/* Active Translation or Subtitle Extraction Progress Bar */}
      {isJobActive && latestJob && (
        <div className="rounded-lg border border-primary/40 bg-primary/[0.06] px-4 py-3">
          <div className="flex items-center justify-between text-xs">
            <span className="inline-flex items-center gap-2 font-medium text-foreground">
              <Loader2 className="h-3.5 w-3.5 animate-spin text-primary" />
              {latestJob.job_type === "srt_parse"
                ? "Extraction rapide des sous-titres intégrés en arrière-plan (mkvextract / FFmpeg)…"
                : `Traduction contextuelle par lots via ${PROVIDER_LABELS[selectedProvider] ?? selectedProvider}…`}
            </span>
            <span className="font-mono text-foreground">
              {latestJob.progress}%
            </span>
          </div>
          <div className="mt-2 h-1.5 w-full overflow-hidden rounded-full bg-secondary">
            <div
              className="h-full bg-primary transition-all duration-300"
              style={{ width: `${Math.max(4, latestJob.progress)}%` }}
            />
          </div>
        </div>
      )}

      {/* Feedback / Setup alerts */}
      {translationFeedback && (
        <div
          className={cn(
            "flex items-center justify-between gap-2 rounded-lg border px-4 py-2.5 text-xs",
            translationFeedback.tone === "success"
              ? "border-emerald-500/25 bg-emerald-500/10 text-emerald-200"
              : translationFeedback.tone === "info"
                ? "border-sky-500/25 bg-sky-500/10 text-sky-200"
                : "border-rose-500/30 bg-rose-500/10 text-rose-200"
          )}
        >
          <span>{translationFeedback.text}</span>
          <button
            type="button"
            onClick={() => setTranslationFeedback(null)}
            className="opacity-70 hover:opacity-100"
          >
            <X className="h-3.5 w-3.5" />
          </button>
        </div>
      )}

      {activeProviderObj && !activeProviderObj.active && hasCues && (
        <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-amber-500/25 bg-amber-500/[0.06] px-4 py-2.5 text-xs text-amber-200">
          <span>
            Le moteur <strong>{activeProviderObj.display_name}</strong> n&apos;est
            pas activé. Configurez votre clé API pour lancer la traduction IA.
          </span>
          <Button variant="outline" size="sm" className="h-7 text-xs" asChild>
            <Link href="/providers">Moteurs IA</Link>
          </Button>
        </div>
      )}

      {rowError && (
        <div className="flex items-center justify-between rounded-lg border border-rose-500/30 bg-rose-500/10 px-4 py-2 text-xs text-rose-200">
          <span>{rowError}</span>
          <button type="button" onClick={() => setRowError(null)}>
            <X className="h-3.5 w-3.5" />
          </button>
        </div>
      )}

      {/* MAIN STUDIO SPLIT ZONE: Video Player (Left / Full-width in Cinema) + Bilingual Editor (Right) */}
      <div className="grid grid-cols-1 gap-4 xl:grid-cols-12">
        {/* LEFT PANE: Video Player & Live Diagnostics */}
        <div
          className={cn(
            "space-y-3",
            cinemaMode ? "xl:col-span-12" : "xl:col-span-5"
          )}
        >
          <VideoPlayerPanel
            videoRef={videoRef}
            videoSrc={effectiveVideoSrc}
            projectTitle={project?.name}
            hasLocalPreview={Boolean(localVideoUrl)}
            currentTimeMs={currentTimeMs}
            durationMs={totalDurationMs}
            isPlaying={isPlaying}
            entries={entries}
            activeCue={activeCue}
            cinemaMode={cinemaMode}
            streamingMode={localVideoUrl ? undefined : mediaInfo?.streaming_mode}
            liveStreamStartMs={liveStreamStartMs}
            resumeTimeMs={resumeTimeMs}
            prevEpisode={
              project?.prev_episode_id
                ? {
                    id: project.prev_episode_id,
                    name: project.prev_episode_name ?? "Épisode précédent",
                  }
                : null
            }
            nextEpisode={
              project?.next_episode_id
                ? {
                    id: project.next_episode_id,
                    name: project.next_episode_name ?? "Épisode suivant",
                  }
                : null
            }
            onNavigateEpisode={(targetEpisodeId) =>
              router.push(
                `/projects/${targetEpisodeId}${cinemaMode ? "?view=cinema" : ""}`
              )
            }
            onDismissResume={() => setResumeTimeMs(null)}
            onToggleCinemaMode={() => setCinemaMode((prev) => !prev)}
            onTimeUpdate={setCurrentTimeMs}
            onDurationChange={setMediaDurationMs}
            onPlayStateChange={setIsPlaying}
            onTogglePlay={togglePlay}
            onSeek={seekToMs}
            onStepSeconds={stepSeconds}
            onAttachLocalVideo={(file) => {
              if (localVideoUrl) URL.revokeObjectURL(localVideoUrl);
              setLocalVideoUrl(URL.createObjectURL(file));
            }}
            onClearLocalVideo={() => {
              if (localVideoUrl) URL.revokeObjectURL(localVideoUrl);
              setLocalVideoUrl(null);
            }}
          />

          {/* Compact Quality Strip under player */}
          {stats && !cinemaMode && (
            <div className="grid grid-cols-3 gap-2">
              <div className="rounded-lg border border-border bg-card px-3 py-2">
                <p className="text-[10px] uppercase tracking-wider text-muted-foreground">
                  Progression
                </p>
                <p className="mt-0.5 font-mono text-sm font-semibold text-foreground">
                  {stats.translated_cues}/{stats.total_cues}
                </p>
              </div>
              <div className="rounded-lg border border-border bg-card px-3 py-2">
                <p className="text-[10px] uppercase tracking-wider text-muted-foreground">
                  Chevauchements
                </p>
                <p
                  className={cn(
                    "mt-0.5 font-mono text-sm font-semibold",
                    stats.overlap_count > 0
                      ? "text-amber-300"
                      : "text-emerald-400"
                  )}
                >
                  {stats.overlap_count}
                </p>
              </div>
              <div className="rounded-lg border border-border bg-card px-3 py-2">
                <p className="text-[10px] uppercase tracking-wider text-muted-foreground">
                  Lignes &gt; {threshold}c
                </p>
                <p
                  className={cn(
                    "mt-0.5 font-mono text-sm font-semibold",
                    stats.long_line_count > 0
                      ? "text-amber-300"
                      : "text-foreground"
                  )}
                >
                  {stats.long_line_count}
                </p>
              </div>
            </div>
          )}
        </div>

        {/* RIGHT PANE: Synchronized Bilingual Table (hidden in full-width Cinema mode) */}
        <div
          className={cn(
            "flex flex-col overflow-hidden rounded-lg border border-border bg-card xl:col-span-7",
            cinemaMode && "hidden"
          )}
        >
          {/* Search & filter header */}
          <div className="flex flex-col gap-2 border-b border-border bg-secondary/25 px-3 py-2.5 sm:flex-row sm:items-center sm:justify-between">
            <div className="flex flex-wrap items-center gap-1">
              {(
                [
                  { label: "Tous", value: "all" },
                  { label: "Anomalies", value: "issues" },
                  { label: "Non traduits", value: "untranslated" },
                  { label: "À vérifier", value: "needs_review" },
                  { label: "Validés", value: "approved" },
                ] as { label: string; value: FilterMode }[]
              ).map((tab) => (
                <button
                  key={tab.value}
                  type="button"
                  onClick={() => setFilterMode(tab.value)}
                  className={cn(
                    "rounded px-2.5 py-1 text-[11px] font-medium transition-colors",
                    filterMode === tab.value
                      ? "bg-primary/20 text-foreground"
                      : "text-muted-foreground hover:bg-accent hover:text-foreground"
                  )}
                >
                  {tab.label}
                </button>
              ))}
            </div>

            <div className="flex items-center gap-2">
              <div className="relative w-full sm:w-48">
                <Search className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-muted-foreground" />
                <Input
                  value={search}
                  onChange={(e) => setSearch(e.target.value)}
                  placeholder="Filtrer texte ou #…"
                  className="h-7 pl-7 text-xs"
                />
              </div>
              <Button
                type="button"
                variant="outline"
                size="sm"
                className="h-7 shrink-0 px-2 text-xs"
                disabled={creatingCue || isJobActive}
                onClick={handleCreateSubtitleCue}
                title="Ajouter une ligne de sous-titre au timecode courant"
              >
                {creatingCue ? (
                  <Loader2 className="h-3 w-3 animate-spin" />
                ) : (
                  <Plus className="h-3 w-3" />
                )}
                Ligne
              </Button>
            </div>
          </div>

          {/* Scrollable Bilingual Table */}
          <div className="max-h-[540px] flex-1 overflow-y-auto">
            {loading && !data ? (
              <div className="space-y-2 p-4">
                <Skeleton className="h-14 w-full" />
                <Skeleton className="h-14 w-full" />
                <Skeleton className="h-14 w-full" />
              </div>
            ) : entries.length > 0 ? (
              <table className="w-full text-left">
                <thead className="sticky top-0 z-10 border-b border-border bg-card/95 backdrop-blur">
                  <tr className="text-[10px] font-medium uppercase tracking-wider text-muted-foreground">
                    <th className="w-10 py-2 pl-3 pr-1">ID</th>
                    <th className="w-36 px-2 py-2">Timing</th>
                    <th className="px-2 py-2">
                      {getLanguageLabel(project?.source_language ?? "en")}
                    </th>
                    <th className="px-2 py-2">
                      {getLanguageLabel(project?.target_language ?? "fr")}
                    </th>
                    <th className="w-24 py-2 pl-1 pr-3 text-right">Actions</th>
                  </tr>
                </thead>
                <tbody>
                  {entries.map((entry) => {
                    const isSelected = selectedId === entry.id;
                    const isActive = activeCue?.id === entry.id;
                    const isRetranslating = retranslatingId === entry.id;
                    const badge =
                      REVIEW_BADGE[entry.review_status] ??
                      REVIEW_BADGE.untranslated;

                    if (isSelected && draft && draft.id === entry.id) {
                      const liveLen = getMaxLineLength(
                        draft.translated_text.trim() || draft.original_text
                      );

                      return (
                        <tr
                          key={entry.id}
                          ref={(el) => {
                            rowRefs.current[entry.id] = el;
                          }}
                          className="border-b border-primary/40 bg-primary/[0.06] align-top"
                        >
                          <td className="py-2.5 pl-3 pr-1 font-mono text-xs font-semibold text-primary">
                            {entry.sequence_number}
                          </td>
                          <td className="px-2 py-2.5">
                            <div className="space-y-1">
                              <Input
                                value={draft.start_timecode}
                                onChange={(e) =>
                                  updateDraftField(
                                    "start_timecode",
                                    e.target.value
                                  )
                                }
                                className="h-7 px-2 font-mono text-[11px]"
                                aria-label="Timing début"
                              />
                              <Input
                                value={draft.end_timecode}
                                onChange={(e) =>
                                  updateDraftField("end_timecode", e.target.value)
                                }
                                className="h-7 px-2 font-mono text-[11px]"
                                aria-label="Timing fin"
                              />
                            </div>
                          </td>
                          <td className="px-2 py-2.5">
                            <Textarea
                              rows={2}
                              value={draft.original_text}
                              onChange={(e) =>
                                updateDraftField("original_text", e.target.value)
                              }
                              className="min-h-[60px] px-2 py-1.5 text-xs leading-snug"
                            />
                          </td>
                          <td className="px-2 py-2.5">
                            <Textarea
                              rows={2}
                              value={draft.translated_text}
                              onChange={(e) =>
                                updateDraftField(
                                  "translated_text",
                                  e.target.value
                                )
                              }
                              placeholder="Traduction française…"
                              className="min-h-[60px] px-2 py-1.5 text-xs leading-snug"
                            />
                            <div className="mt-1 flex items-center justify-between font-mono text-[10px]">
                              <span
                                className={
                                  liveLen > threshold
                                    ? "text-amber-300"
                                    : "text-muted-foreground"
                                }
                              >
                                {liveLen}/{threshold} car.
                              </span>
                              <button
                                type="button"
                                onClick={() => flushDraft(draft)}
                                className="text-primary hover:underline"
                              >
                                Sauver (Ctrl+S)
                              </button>
                            </div>
                          </td>
                          <td className="py-2.5 pl-1 pr-3 text-right">
                            <div className="flex flex-col items-end gap-1.5">
                              <Select
                                value={draft.review_status}
                                onValueChange={(v) =>
                                  updateDraftField(
                                    "review_status",
                                    v as ReviewStatus
                                  )
                                }
                              >
                                <SelectTrigger className="h-7 w-24 px-2 text-[10px]">
                                  <SelectValue />
                                </SelectTrigger>
                                <SelectContent>
                                  <SelectItem value="untranslated">
                                    Non traduit
                                  </SelectItem>
                                  <SelectItem value="draft">Brouillon</SelectItem>
                                  <SelectItem value="needs_review">
                                    À vérifier
                                  </SelectItem>
                                  <SelectItem value="approved">Validé</SelectItem>
                                </SelectContent>
                              </Select>
                              <div className="flex items-center gap-1">
                                <Button
                                  type="button"
                                  variant="ghost"
                                  size="icon"
                                  className="h-7 w-7 text-muted-foreground hover:text-primary"
                                  title="Synchroniser la vidéo"
                                  onClick={() => seekToMs(entry.start_time)}
                                >
                                  <Play className="h-3.5 w-3.5" />
                                </Button>
                                <Button
                                  type="button"
                                  variant="ghost"
                                  size="icon"
                                  className="h-7 w-7 text-muted-foreground hover:text-primary"
                                  title="Retraduire cette ligne"
                                  disabled={isRetranslating || isJobActive}
                                  onClick={() => handleRetranslateEntry(entry)}
                                >
                                  {isRetranslating ? (
                                    <Loader2 className="h-3.5 w-3.5 animate-spin text-primary" />
                                  ) : (
                                    <Sparkles className="h-3.5 w-3.5" />
                                  )}
                                </Button>
                                <Button
                                  type="button"
                                  variant="ghost"
                                  size="icon"
                                  className="h-7 w-7 text-muted-foreground hover:text-rose-400"
                                  title="Supprimer cette ligne"
                                  disabled={deletingCueId === entry.id || isJobActive}
                                  onClick={() => handleDeleteSubtitleCue(entry)}
                                >
                                  <Trash2 className="h-3.5 w-3.5" />
                                </Button>
                              </div>
                            </div>
                          </td>
                        </tr>
                      );
                    }

                    return (
                      <tr
                        key={entry.id}
                        ref={(el) => {
                          rowRefs.current[entry.id] = el;
                        }}
                        onClick={() => selectCue(entry, true)}
                        className={cn(
                          "group cursor-pointer border-b border-border/60 align-top transition-colors last:border-b-0 hover:bg-accent/35",
                          isActive && "bg-primary/[0.09]",
                          entry.has_overlap && !isActive && "bg-amber-500/[0.04]"
                        )}
                      >
                        <td className="py-2.5 pl-3 pr-1 font-mono text-xs text-muted-foreground">
                          <span
                            className={cn(
                              isActive && "font-semibold text-primary"
                            )}
                          >
                            {entry.sequence_number}
                          </span>
                        </td>
                        <td className="px-2 py-2.5 whitespace-nowrap font-mono text-[10px]">
                          <div className="text-zinc-200">
                            {entry.start_timecode}
                          </div>
                          <div className="text-muted-foreground">
                            {entry.end_timecode}
                          </div>
                          <div className="mt-0.5 text-[9px] text-muted-foreground/80">
                            {formatCueDuration(entry.duration_ms)}
                            {entry.has_overlap && (
                              <span className="ml-1 rounded bg-amber-500/20 px-1 text-amber-300">
                                overlap
                              </span>
                            )}
                          </div>
                        </td>
                        <td className="px-2 py-2.5 text-xs leading-snug text-foreground/90 whitespace-pre-wrap">
                          {entry.original_text || (
                            <span className="italic text-muted-foreground">
                              (vide)
                            </span>
                          )}
                        </td>
                        <td className="px-2 py-2.5 text-xs leading-snug whitespace-pre-wrap">
                          {entry.translated_text ? (
                            <span className="text-foreground">
                              {entry.translated_text}
                            </span>
                          ) : (
                            <span className="italic text-muted-foreground/65">
                              Cliquer pour traduire…
                            </span>
                          )}
                          {entry.max_line_length > threshold && (
                            <p className="mt-0.5 font-mono text-[9px] text-amber-300">
                              {entry.max_line_length}/{threshold}c
                            </p>
                          )}
                        </td>
                        <td
                          className="py-2.5 pl-1 pr-3 text-right whitespace-nowrap"
                          onClick={(e) => e.stopPropagation()}
                        >
                          <div className="flex flex-col items-end gap-1">
                            <Badge variant={badge.variant} className="text-[10px]">
                              {badge.label}
                            </Badge>
                            <div className="flex items-center gap-0.5 opacity-75 group-hover:opacity-100">
                              <Button
                                type="button"
                                variant="ghost"
                                size="icon"
                                className="h-6 w-6 text-muted-foreground hover:text-primary"
                                title="Retraduire cette ligne"
                                disabled={isRetranslating || isJobActive}
                                onClick={() => handleRetranslateEntry(entry)}
                              >
                                {isRetranslating ? (
                                  <Loader2 className="h-3 w-3 animate-spin text-primary" />
                                ) : (
                                  <Sparkles className="h-3 w-3" />
                                )}
                              </Button>
                              <Button
                                type="button"
                                variant="ghost"
                                size="icon"
                                className="h-6 w-6 text-muted-foreground hover:text-amber-300"
                                title="Basculer À vérifier / Validé"
                                onClick={() =>
                                  handleQuickStatus(
                                    entry,
                                    entry.review_status === "needs_review"
                                      ? "approved"
                                      : "needs_review"
                                  )
                                }
                              >
                                {entry.review_status === "approved" ? (
                                  <CheckCircle2 className="h-3 w-3 text-emerald-400" />
                                ) : (
                                  <Flag className="h-3 w-3" />
                                )}
                              </Button>
                              <Button
                                type="button"
                                variant="ghost"
                                size="icon"
                                className="h-6 w-6 text-muted-foreground hover:text-rose-400"
                                title="Supprimer cette ligne"
                                disabled={deletingCueId === entry.id || isJobActive}
                                onClick={() => handleDeleteSubtitleCue(entry)}
                              >
                                <Trash2 className="h-3 w-3" />
                              </Button>
                            </div>
                          </div>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            ) : (
              <div className="p-5">
                {stats && stats.total_cues > 0 ? (
                  <EmptyState
                    icon={<Subtitles className="h-5 w-5" />}
                    title="Aucun sous-titre ne correspond à ce filtre"
                    description="Modifiez votre recherche ou revenez sur « Tous »."
                  />
                ) : (
                  <div className="space-y-4">
                    <div className="rounded-lg border border-amber-500/25 bg-amber-500/[0.06] px-4 py-3 text-xs text-amber-200">
                      <p className="font-medium">
                        {isJobActive && latestJob?.job_type === "srt_parse"
                          ? "Extraction rapide des sous-titres intégrés en cours…"
                          : project?.source_type === "video" && embeddedTracks.length > 0
                            ? `${embeddedTracks.length} piste(s) de sous-titres texte détectée(s) dans cette vidéo.`
                            : project?.source_type === "video"
                              ? "Aucune piste de sous-titres texte intégrée n'a été trouvée dans cette vidéo."
                              : "Aucun sous-titre n'est encore chargé dans ce projet."}
                      </p>
                      <p className="mt-0.5 text-amber-200/80">
                        {isJobActive && latestJob?.job_type === "srt_parse"
                          ? "Les répliques vont apparaître automatiquement dès la fin de l'extraction (aucune action requise)."
                          : "Glissez-déposez un fichier .srt ci-dessous pour le synchroniser immédiatement avec votre vidéo."}
                      </p>
                    </div>
                    <FileDropzone
                      accept=".srt"
                      title={
                        attachingSrt
                          ? "Importation du fichier SRT en cours…"
                          : "Glissez-déposez votre fichier .srt ici"
                      }
                      subtitle="ou cliquez pour sélectionner un fichier SRT depuis votre ordinateur"
                      helper="Format accepté : .srt · UTF-8 · Taille max : 10 Mo"
                      onFileSelected={handleAttachManualSrt}
                    />
                  </div>
                )}
              </div>
            )}
          </div>
        </div>
      </div>

      {/* BOTTOM ZONE: Interactive Video & Subtitle Timeline */}
      <SubtitleTimeline
        entries={entries}
        selectedId={selectedId}
        activeCueId={activeCue?.id ?? null}
        currentTimeMs={currentTimeMs}
        durationMs={totalDurationMs}
        isPlaying={isPlaying}
        onSeek={seekToMs}
        onSelectCue={(entry) => selectCue(entry, true)}
        onTogglePlay={togglePlay}
        onStepSeconds={stepSeconds}
        onNavigateCue={navigateCue}
      />

      <ExportDialog
        projectId={projectId}
        hasServerVideo={project?.source_type === "video"}
        isLinkedLibrary={Boolean(project?.is_linked_library)}
        open={showExportDialog}
        onOpenChange={setShowExportDialog}
        onBeforeExport={async () => {
          if (saveState === "dirty" && draft) {
            await flushDraft(draft);
          }
        }}
      />

      <TranslationBibleDialog
        projectId={projectId}
        initialBible={project?.translation_bible ?? ""}
        aiProvider={selectedProvider}
        selectedModel={selectedModel || activeProviderObj?.selected_model || ""}
        open={showBibleDialog}
        onOpenChange={setShowBibleDialog}
        onSaved={() => loadSubtitles()}
      />

      <CostEstimateDialog
        projectId={projectId}
        aiProvider={selectedProvider}
        selectedModel={selectedModel || activeProviderObj?.selected_model || ""}
        hasUntranslated={hasUntranslated}
        open={showCostDialog}
        onOpenChange={setShowCostDialog}
        onSelectModel={(providerName, model) => {
          setSelectedProvider(providerName);
          setSelectedModel(model);
        }}
      />

      <EditProjectDialog
        project={project ?? null}
        open={showEditProjectDialog}
        onOpenChange={setShowEditProjectDialog}
        onUpdated={() => loadSubtitles()}
      />

      <DeleteProjectDialog
        project={project ?? null}
        open={showDeleteProjectDialog}
        onOpenChange={setShowDeleteProjectDialog}
        onDeleted={() => router.push("/projects")}
      />
    </div>
  );
}
