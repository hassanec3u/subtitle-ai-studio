"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  Captions,
  EarOff,
  Film,
  Maximize,
  Minimize,
  Monitor,
  Pause,
  PictureInPicture2,
  Play,
  RotateCcw,
  RotateCw,
  Settings2,
  SkipBack,
  SkipForward,
  Upload,
  Volume1,
  Volume2,
  VolumeX,
  X,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { cn, formatTimecodeMs } from "@/lib/utils";
import type { StreamingMode, SubtitleEntry } from "@/types";

export type SubtitleOverlayMode = "fr" | "bilingual" | "original" | "off";
export type SubtitleFontSize = "sm" | "md" | "lg" | "xl";
export type SubtitleVisualStyle = "box" | "outline" | "yellow";
export type SubtitlePosition = "low" | "mid" | "high";

interface SubtitleDisplayPrefs {
  mode: SubtitleOverlayMode;
  fontSize: SubtitleFontSize;
  style: SubtitleVisualStyle;
  position: SubtitlePosition;
  hideSdh: boolean;
}

const PREFS_STORAGE_KEY = "subtitle-studio:player-prefs:v1";
const PLAYBACK_RATES = [0.5, 0.75, 1, 1.25, 1.5, 2] as const;

const DEFAULT_PREFS: SubtitleDisplayPrefs = {
  mode: "fr",
  fontSize: "md",
  style: "box",
  position: "low",
  hideSdh: false,
};

function loadPlayerPrefs(): SubtitleDisplayPrefs {
  if (typeof window === "undefined") return DEFAULT_PREFS;
  try {
    const raw = window.localStorage.getItem(PREFS_STORAGE_KEY);
    if (!raw) return DEFAULT_PREFS;
    const parsed = JSON.parse(raw) as Partial<SubtitleDisplayPrefs>;
    return {
      mode: parsed.mode ?? DEFAULT_PREFS.mode,
      fontSize: parsed.fontSize ?? DEFAULT_PREFS.fontSize,
      style: parsed.style ?? DEFAULT_PREFS.style,
      position: parsed.position ?? DEFAULT_PREFS.position,
      hideSdh: parsed.hideSdh ?? DEFAULT_PREFS.hideSdh,
    };
  } catch {
    return DEFAULT_PREFS;
  }
}

/** Remove SDH / hearing-impaired cues ((rires), [musique], SPEAKER :, ♪♪) while keeping spoken dialogue. */
function stripSdhText(text: string): string {
  if (!text) return "";
  const cleaned = text
    .replace(/\([^)]*\)|\[[^\]]*\]/g, "")
    .replace(/<(i|b|u)>\s*<\/\1>/gi, "");
  const outLines: string[] = [];
  for (const rawLine of cleaned.split(/\r?\n/)) {
    const line = rawLine
      .replace(
        /^(\s*(?:-\s*)?(?:<i>\s*)?)(?:[A-ZÀ-ÖØ-Þ0-9][A-ZÀ-ÖØ-Þ0-9 '\-.#]{0,24})\s*:\s*/,
        "$1"
      )
      .replace(/<(i|b|u)>\s*<\/\1>/gi, "")
      .replace(/\s{2,}/g, " ")
      .trim();
    if (
      !line ||
      line === "-" ||
      line === "—" ||
      line === "–" ||
      line === ":" ||
      /^[\s♪♫]+$/.test(line)
    ) {
      continue;
    }
    outLines.push(line);
  }
  return outLines.join("\n").trim();
}

function formatCompactTime(ms: number): string {
  const safe = Math.max(0, Math.floor(ms / 1000));
  const h = Math.floor(safe / 3600);
  const m = Math.floor((safe % 3600) / 60);
  const s = safe % 60;
  if (h > 0) {
    return `${h}:${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`;
  }
  return `${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`;
}

/** Safely render <i>...</i> italic tags without using dangerouslySetInnerHTML. */
function renderFormattedSubtitle(text: string): React.ReactNode {
  const parts = text.split(/(<i>.*?<\/i>)/gis);
  return parts.map((part, idx) => {
    const match = part.match(/^<i>([\s\S]*?)<\/i>$/i);
    if (match) {
      return (
        <em key={idx} className="italic">
          {match[1]}
        </em>
      );
    }
    return <span key={idx}>{part.replace(/<\/?[^>]+>/g, "")}</span>;
  });
}

interface EpisodeNavTarget {
  id: string;
  name: string;
}

interface VideoPlayerPanelProps {
  videoRef: React.RefObject<HTMLVideoElement | null>;
  videoSrc: string | null;
  projectTitle?: string;
  hasLocalPreview: boolean;
  currentTimeMs: number;
  durationMs: number;
  isPlaying: boolean;
  entries?: SubtitleEntry[];
  activeCue: SubtitleEntry | null;
  cinemaMode?: boolean;
  streamingMode?: StreamingMode;
  liveStreamStartMs?: number;
  resumeTimeMs?: number | null;
  prevEpisode?: EpisodeNavTarget | null;
  nextEpisode?: EpisodeNavTarget | null;
  onNavigateEpisode?: (episodeId: string) => void;
  onDismissResume?: () => void;
  onToggleCinemaMode?: () => void;
  onTimeUpdate: (ms: number) => void;
  onDurationChange: (ms: number) => void;
  onPlayStateChange: (playing: boolean) => void;
  onTogglePlay: () => void;
  onSeek: (ms: number) => void;
  onStepSeconds: (deltaSeconds: number) => void;
  onAttachLocalVideo: (file: File) => void;
  onClearLocalVideo?: () => void;
}

export function VideoPlayerPanel({
  videoRef,
  videoSrc,
  projectTitle,
  hasLocalPreview,
  currentTimeMs,
  durationMs,
  isPlaying,
  entries = [],
  activeCue,
  cinemaMode = false,
  streamingMode,
  liveStreamStartMs = 0,
  resumeTimeMs = null,
  prevEpisode = null,
  nextEpisode = null,
  onNavigateEpisode,
  onDismissResume,
  onToggleCinemaMode,
  onTimeUpdate,
  onDurationChange,
  onPlayStateChange,
  onTogglePlay,
  onSeek,
  onStepSeconds,
  onAttachLocalVideo,
  onClearLocalVideo,
}: VideoPlayerPanelProps) {
  const stageRef = useRef<HTMLDivElement>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);
  const clickTimeoutRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const hudTimeoutRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const osdTimeoutRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  const [volume, setVolume] = useState(0.85);
  const [muted, setMuted] = useState(false);
  const [playbackRate, setPlaybackRate] = useState<number>(1);
  const [prefs, setPrefs] = useState<SubtitleDisplayPrefs>(DEFAULT_PREFS);
  const [liveOffsetMs, setLiveOffsetMs] = useState(0);
  const [showSubtitleSettings, setShowSubtitleSettings] = useState(false);
  const [isFullscreen, setIsFullscreen] = useState(false);
  const [hudVisible, setHudVisible] = useState(true);
  const [osdMessage, setOsdMessage] = useState<string | null>(null);
  const [mediaError, setMediaError] = useState<string | null>(null);
  const [isScrubbing, setIsScrubbing] = useState(false);
  const [hoverRatio, setHoverRatio] = useState<number | null>(null);
  const [pipSupported, setPipSupported] = useState(false);
  const [autoNextCountdown, setAutoNextCountdown] = useState<number | null>(null);

  // Hydrate persisted player preferences
  useEffect(() => {
    setPrefs(loadPlayerPrefs());
    setPipSupported(
      typeof document !== "undefined" &&
        "pictureInPictureEnabled" in document &&
        Boolean(document.pictureInPictureEnabled)
    );
  }, []);

  const updatePrefs = useCallback((patch: Partial<SubtitleDisplayPrefs>) => {
    setPrefs((prev) => {
      const next = { ...prev, ...patch };
      try {
        window.localStorage.setItem(PREFS_STORAGE_KEY, JSON.stringify(next));
      } catch {
        // Ignore storage quota errors
      }
      return next;
    });
  }, []);

  const flashOsd = useCallback((msg: string) => {
    setOsdMessage(msg);
    if (osdTimeoutRef.current) clearTimeout(osdTimeoutRef.current);
    osdTimeoutRef.current = setTimeout(() => setOsdMessage(null), 1150);
  }, []);

  useEffect(() => {
    setMediaError(null);
  }, [videoSrc]);

  useEffect(() => {
    const video = videoRef.current;
    if (!video) return;
    video.volume = volume;
    video.muted = muted;
  }, [volume, muted, videoRef, videoSrc]);

  useEffect(() => {
    const video = videoRef.current;
    if (!video) return;
    video.playbackRate = playbackRate;
  }, [playbackRate, videoRef, videoSrc]);

  // Listen to native fullscreen state changes
  useEffect(() => {
    const handleFsChange = () => {
      const active = document.fullscreenElement === stageRef.current;
      setIsFullscreen(active);
      setHudVisible(true);
    };
    document.addEventListener("fullscreenchange", handleFsChange);
    return () => document.removeEventListener("fullscreenchange", handleFsChange);
  }, []);

  // Auto-hide fullscreen/cinema HUD after 2.5s of mouse inactivity while playing
  const bumpHud = useCallback(() => {
    setHudVisible(true);
    if (hudTimeoutRef.current) clearTimeout(hudTimeoutRef.current);
    if (isPlaying && !showSubtitleSettings && !isScrubbing) {
      hudTimeoutRef.current = setTimeout(() => {
        setHudVisible(false);
      }, 2500);
    }
  }, [isPlaying, showSubtitleSettings, isScrubbing]);

  useEffect(() => {
    if (!isPlaying || showSubtitleSettings || isScrubbing) {
      setHudVisible(true);
      if (hudTimeoutRef.current) clearTimeout(hudTimeoutRef.current);
      return;
    }
    bumpHud();
    return () => {
      if (hudTimeoutRef.current) clearTimeout(hudTimeoutRef.current);
    };
  }, [isPlaying, showSubtitleSettings, isScrubbing, isFullscreen, bumpHud]);

  const toggleFullscreen = useCallback(async () => {
    const stage = stageRef.current;
    if (!stage) return;
    try {
      if (document.fullscreenElement === stage) {
        await document.exitFullscreen();
        flashOsd("Sortie plein écran");
      } else {
        await stage.requestFullscreen();
        flashOsd("Plein écran");
      }
    } catch {
      // Ignore fullscreen rejection if browser blocks it
    }
  }, [flashOsd]);

  const togglePip = useCallback(async () => {
    const video = videoRef.current;
    if (!video || !pipSupported) return;
    try {
      if (document.pictureInPictureElement) {
        await document.exitPictureInPicture();
      } else {
        await video.requestPictureInPicture();
      }
    } catch {
      // Ignore PiP error
    }
  }, [videoRef, pipSupported]);

  const cycleSubtitleMode = useCallback(() => {
    const order: SubtitleOverlayMode[] = ["fr", "bilingual", "original", "off"];
    const nextIdx = (order.indexOf(prefs.mode) + 1) % order.length;
    const nextMode = order[nextIdx];
    const labels: Record<SubtitleOverlayMode, string> = {
      fr: "FR",
      bilingual: "VO + FR",
      original: "VO",
      off: "Désactivés",
    };
    updatePrefs({ mode: nextMode });
    flashOsd(`Sous-titres : ${labels[nextMode]}`);
  }, [prefs.mode, updatePrefs, flashOsd]);

  const toggleHideSdh = useCallback(() => {
    const next = !prefs.hideSdh;
    updatePrefs({ hideSdh: next });
    flashOsd(next ? "Mentions SDH masquées" : "Mentions SDH affichées");
  }, [prefs.hideSdh, updatePrefs, flashOsd]);

  // Reset auto-next countdown when navigating to a new episode or playing again
  useEffect(() => {
    setAutoNextCountdown(null);
  }, [nextEpisode?.id, videoSrc]);

  useEffect(() => {
    if (autoNextCountdown === null) return;
    if (autoNextCountdown <= 0) {
      if (nextEpisode && onNavigateEpisode) {
        if (document.fullscreenElement) {
          document.exitFullscreen().catch(() => {});
        }
        onNavigateEpisode(nextEpisode.id);
      }
      setAutoNextCountdown(null);
      return;
    }
    const timer = setTimeout(() => {
      setAutoNextCountdown((prev) => (prev !== null ? prev - 1 : null));
    }, 1000);
    return () => clearTimeout(timer);
  }, [autoNextCountdown, nextEpisode, onNavigateEpisode]);

  const adjustVolume = useCallback(
    (delta: number) => {
      setMuted(false);
      setVolume((prev) => {
        const next = Math.min(1, Math.max(0, Math.round((prev + delta) * 20) / 20));
        flashOsd(`Volume : ${Math.round(next * 100)} %`);
        return next;
      });
    },
    [flashOsd]
  );

  const cycleRate = useCallback(
    (dir: -1 | 1) => {
      const idx = PLAYBACK_RATES.indexOf(playbackRate as (typeof PLAYBACK_RATES)[number]);
      const base = idx === -1 ? 2 : idx;
      const nextIdx = Math.min(PLAYBACK_RATES.length - 1, Math.max(0, base + dir));
      const nextRate = PLAYBACK_RATES[nextIdx];
      setPlaybackRate(nextRate);
      flashOsd(`Vitesse : ${nextRate}×`);
    },
    [playbackRate, flashOsd]
  );

  const nudgeOffset = useCallback(
    (deltaMs: number) => {
      setLiveOffsetMs((prev) => {
        const next = prev + deltaMs;
        flashOsd(`Synchro sous-titres : ${next >= 0 ? "+" : ""}${next} ms`);
        return next;
      });
    },
    [flashOsd]
  );

  // Player cinema keyboard shortcuts (safe when typing in inputs/textareas)
  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      const target = e.target as HTMLElement | null;
      const isTyping =
        target &&
        (target.tagName === "INPUT" ||
          target.tagName === "TEXTAREA" ||
          target.tagName === "SELECT" ||
          target.isContentEditable);
      if (isTyping || e.ctrlKey || e.metaKey) return;

      const key = e.key.toLowerCase();

      if (key === "f" && !e.altKey) {
        e.preventDefault();
        toggleFullscreen();
        return;
      }
      if (key === "t" && !e.altKey && onToggleCinemaMode) {
        e.preventDefault();
        onToggleCinemaMode();
        flashOsd(cinemaMode ? "Mode Studio" : "Mode Cinéma");
        return;
      }
      if (key === "m" && !e.altKey) {
        e.preventDefault();
        setMuted((prev) => {
          flashOsd(!prev ? "Son coupé" : "Son réactivé");
          return !prev;
        });
        return;
      }
      if (key === "c" && !e.altKey) {
        e.preventDefault();
        cycleSubtitleMode();
        return;
      }
      if (key === "s" && !e.altKey) {
        e.preventDefault();
        toggleHideSdh();
        return;
      }
      if (key === "n" && e.shiftKey && !e.altKey && nextEpisode && onNavigateEpisode) {
        e.preventDefault();
        if (document.fullscreenElement) {
          document.exitFullscreen().catch(() => {});
        }
        onNavigateEpisode(nextEpisode.id);
        return;
      }
      if (key === "k" && !e.altKey) {
        e.preventDefault();
        onTogglePlay();
        flashOsd(isPlaying ? "Pause" : "Lecture");
        return;
      }
      if (key === "j" && !e.altKey) {
        e.preventDefault();
        onStepSeconds(-10);
        flashOsd("−10 s");
        return;
      }
      if (key === "l" && !e.altKey) {
        e.preventDefault();
        onStepSeconds(10);
        flashOsd("+10 s");
        return;
      }
      if (!e.altKey && e.key === "ArrowLeft") {
        e.preventDefault();
        const step = e.shiftKey ? -10 : -5;
        onStepSeconds(step);
        flashOsd(`${step} s`);
        return;
      }
      if (!e.altKey && e.key === "ArrowRight") {
        e.preventDefault();
        const step = e.shiftKey ? 10 : 5;
        onStepSeconds(step);
        flashOsd(`+${step} s`);
        return;
      }
      if (!e.altKey && (isFullscreen || cinemaMode) && e.key === "ArrowUp") {
        e.preventDefault();
        adjustVolume(0.1);
        return;
      }
      if (!e.altKey && (isFullscreen || cinemaMode) && e.key === "ArrowDown") {
        e.preventDefault();
        adjustVolume(-0.1);
        return;
      }
      if (key === "g" && !e.altKey) {
        e.preventDefault();
        nudgeOffset(-100);
        return;
      }
      if (key === "h" && !e.altKey) {
        e.preventDefault();
        nudgeOffset(100);
        return;
      }
      if (e.key === "[" && !e.altKey) {
        e.preventDefault();
        cycleRate(-1);
        return;
      }
      if (e.key === "]" && !e.altKey) {
        e.preventDefault();
        cycleRate(1);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [
    toggleFullscreen,
    onToggleCinemaMode,
    cinemaMode,
    cycleSubtitleMode,
    toggleHideSdh,
    nextEpisode,
    onNavigateEpisode,
    onTogglePlay,
    isPlaying,
    onStepSeconds,
    isFullscreen,
    adjustVolume,
    nudgeOffset,
    cycleRate,
    flashOsd,
  ]);

  // Apply optional live subtitle sync offset without mutating DB entries
  const displayedCue = useMemo(() => {
    if (liveOffsetMs === 0 || entries.length === 0) return activeCue;
    const shiftedTime = currentTimeMs - liveOffsetMs;
    return (
      entries.find(
        (entry) => shiftedTime >= entry.start_time && shiftedTime <= entry.end_time
      ) ?? null
    );
  }, [activeCue, liveOffsetMs, entries, currentTimeMs]);

  const safeDuration = Math.max(durationMs, 1);
  const progressPct = Math.min(100, Math.max(0, (currentTimeMs / safeDuration) * 100));

  const hoverTimeMs =
    hoverRatio !== null ? Math.round(hoverRatio * safeDuration) : null;
  const hoverCuePreview = useMemo(() => {
    if (hoverTimeMs === null || entries.length === 0) return null;
    const cue = entries.find(
      (e) => hoverTimeMs >= e.start_time && hoverTimeMs <= e.end_time
    );
    if (!cue) return null;
    let text =
      prefs.mode === "original"
        ? cue.original_text
        : cue.translated_text.trim() || cue.original_text;
    if (prefs.hideSdh) {
      text = stripSdhText(text);
    }
    return text.replace(/<\/?[^>]+>/g, "").replace(/\s+/g, " ").trim() || null;
  }, [hoverTimeMs, entries, prefs.mode, prefs.hideSdh]);

  const rawPrimaryOverlayText =
    prefs.mode === "off"
      ? null
      : prefs.mode === "original"
        ? displayedCue?.original_text
        : displayedCue?.translated_text.trim() || displayedCue?.original_text;

  const primaryOverlayText = useMemo(() => {
    if (!rawPrimaryOverlayText) return null;
    const cleaned = prefs.hideSdh
      ? stripSdhText(rawPrimaryOverlayText)
      : rawPrimaryOverlayText;
    return cleaned.trim() ? cleaned : null;
  }, [rawPrimaryOverlayText, prefs.hideSdh]);

  const rawSecondaryOverlayText =
    prefs.mode === "bilingual" && displayedCue?.translated_text.trim()
      ? displayedCue.original_text
      : null;

  const secondaryOverlayText = useMemo(() => {
    if (!rawSecondaryOverlayText) return null;
    const cleaned = prefs.hideSdh
      ? stripSdhText(rawSecondaryOverlayText)
      : rawSecondaryOverlayText;
    return cleaned.trim() ? cleaned : null;
  }, [rawSecondaryOverlayText, prefs.hideSdh]);

  // Distinguish single-click (play/pause) vs double-click (fullscreen) cleanly
  const handleStageClick = () => {
    if (showSubtitleSettings) {
      setShowSubtitleSettings(false);
      return;
    }
    if (clickTimeoutRef.current) {
      clearTimeout(clickTimeoutRef.current);
      clickTimeoutRef.current = null;
      return;
    }
    clickTimeoutRef.current = setTimeout(() => {
      clickTimeoutRef.current = null;
      onTogglePlay();
      flashOsd(isPlaying ? "Pause" : "Lecture");
    }, 200);
  };

  const handleStageDoubleClick = () => {
    if (clickTimeoutRef.current) {
      clearTimeout(clickTimeoutRef.current);
      clickTimeoutRef.current = null;
    }
    toggleFullscreen();
  };

  // Smooth scrub helper (click + drag)
  const seekFromPointerEvent = (e: React.PointerEvent<HTMLDivElement>) => {
    const rect = e.currentTarget.getBoundingClientRect();
    const ratio = Math.min(1, Math.max(0, (e.clientX - rect.left) / rect.width));
    setHoverRatio(ratio);
    onSeek(Math.round(ratio * safeDuration));
  };

  const subtitleTextClass = useMemo(() => {
    const isLargeStage = isFullscreen || cinemaMode;
    const sizeMap: Record<SubtitleFontSize, string> = isLargeStage
      ? {
          sm: "text-lg sm:text-xl",
          md: "text-xl sm:text-2xl md:text-[28px]",
          lg: "text-2xl sm:text-3xl md:text-[34px]",
          xl: "text-3xl sm:text-4xl md:text-[42px]",
        }
      : {
          sm: "text-xs sm:text-[13px]",
          md: "text-sm sm:text-[15px]",
          lg: "text-base sm:text-lg",
          xl: "text-lg sm:text-xl",
        };

    const styleMap: Record<SubtitleVisualStyle, string> = {
      box: "rounded-md bg-black/80 px-3.5 py-1.5 text-white shadow-lg",
      outline:
        "px-2 py-0.5 text-white [text-shadow:0_2px_4px_rgba(0,0,0,0.98),0_0_10px_rgba(0,0,0,0.95),1px_1px_0_#000,-1px_-1px_0_#000,1px_-1px_0_#000,-1px_1px_0_#000]",
      yellow:
        "px-2 py-0.5 text-yellow-300 [text-shadow:0_2px_4px_rgba(0,0,0,0.98),0_0_10px_rgba(0,0,0,0.95),1px_1px_0_#000,-1px_-1px_0_#000,1px_-1px_0_#000,-1px_1px_0_#000]",
    };

    return cn(
      "max-w-[92%] font-medium leading-snug whitespace-pre-wrap transition-all",
      sizeMap[prefs.fontSize],
      styleMap[prefs.style]
    );
  }, [isFullscreen, cinemaMode, prefs.fontSize, prefs.style]);

  const subtitleBottomClass = useMemo(() => {
    if (isFullscreen) {
      if (hudVisible) return "bottom-28";
      if (prefs.position === "high") return "bottom-24";
      if (prefs.position === "mid") return "bottom-16";
      return "bottom-9";
    }
    if (prefs.position === "high") return "bottom-12";
    if (prefs.position === "mid") return "bottom-7";
    return "bottom-3.5";
  }, [isFullscreen, hudVisible, prefs.position]);

  const renderScrubBar = (inFullscreenHud: boolean) => (
    <div
      role="slider"
      aria-label="Position de lecture"
      aria-valuemin={0}
      aria-valuemax={safeDuration}
      aria-valuenow={currentTimeMs}
      tabIndex={0}
      onPointerDown={(e) => {
        e.currentTarget.setPointerCapture(e.pointerId);
        setIsScrubbing(true);
        seekFromPointerEvent(e);
      }}
      onPointerMove={(e) => {
        const rect = e.currentTarget.getBoundingClientRect();
        const ratio = Math.min(1, Math.max(0, (e.clientX - rect.left) / rect.width));
        setHoverRatio(ratio);
        if (isScrubbing) {
          onSeek(Math.round(ratio * safeDuration));
        }
      }}
      onPointerUp={(e) => {
        if (isScrubbing) {
          e.currentTarget.releasePointerCapture(e.pointerId);
          setIsScrubbing(false);
        }
      }}
      onPointerLeave={() => {
        if (!isScrubbing) setHoverRatio(null);
      }}
      className="group relative flex h-4 w-full cursor-pointer items-center touch-none select-none"
    >
      {/* Hover timecode + subtitle tooltip */}
      {hoverRatio !== null && hoverTimeMs !== null && (
        <div
          className="pointer-events-none absolute -top-11 z-30 flex -translate-x-1/2 flex-col items-center"
          style={{ left: `${Math.min(94, Math.max(6, hoverRatio * 100))}%` }}
        >
          <div className="max-w-xs truncate rounded bg-black/90 px-2 py-1 text-center shadow-lg border border-white/10">
            <span className="font-mono text-[11px] font-semibold text-white">
              {formatCompactTime(hoverTimeMs)}
            </span>
            {hoverCuePreview && (
              <span className="ml-2 text-[10px] text-zinc-300">
                {hoverCuePreview.slice(0, 48)}
                {hoverCuePreview.length > 48 ? "…" : ""}
              </span>
            )}
          </div>
        </div>
      )}

      <div
        className={cn(
          "relative w-full rounded-full transition-all group-hover:h-2",
          inFullscreenHud ? "h-1.5 bg-white/25" : "h-1.5 bg-secondary"
        )}
      >
        <div
          className="h-full rounded-full bg-primary transition-[width] duration-75"
          style={{ width: `${progressPct}%` }}
        />
        <div
          className="absolute top-1/2 h-3.5 w-3.5 -translate-x-1/2 -translate-y-1/2 rounded-full border-2 border-white bg-primary opacity-0 shadow transition-opacity group-hover:opacity-100"
          style={{ left: `${progressPct}%` }}
        />
      </div>
    </div>
  );

  const renderTransportControls = (inFullscreenHud: boolean) => (
    <div className="flex flex-wrap items-center justify-between gap-2">
      {/* Left: Transport & timecode */}
      <div className="flex items-center gap-1">
        <Button
          type="button"
          variant="ghost"
          size="icon"
          className={cn(
            "h-8 w-8",
            inFullscreenHud && "text-white hover:bg-white/15 hover:text-white"
          )}
          onClick={() => {
            onStepSeconds(-10);
            flashOsd("−10 s");
          }}
          title="Reculer de 10 s (J)"
          aria-label="Reculer de 10 secondes"
        >
          <RotateCcw className="h-4 w-4" />
        </Button>

        <Button
          type="button"
          variant={inFullscreenHud ? "ghost" : "default"}
          size="icon"
          className={cn(
            "h-9 w-9",
            inFullscreenHud &&
              "bg-white/15 text-white hover:bg-white/25 hover:text-white"
          )}
          onClick={() => {
            onTogglePlay();
            flashOsd(isPlaying ? "Pause" : "Lecture");
          }}
          title="Lecture / Pause (Espace ou K)"
          aria-label={isPlaying ? "Pause" : "Lecture"}
        >
          {isPlaying ? (
            <Pause className="h-4 w-4" />
          ) : (
            <Play className="h-4 w-4" />
          )}
        </Button>

        <Button
          type="button"
          variant="ghost"
          size="icon"
          className={cn(
            "h-8 w-8",
            inFullscreenHud && "text-white hover:bg-white/15 hover:text-white"
          )}
          onClick={() => {
            onStepSeconds(10);
            flashOsd("+10 s");
          }}
          title="Avancer de 10 s (L)"
          aria-label="Avancer de 10 secondes"
        >
          <RotateCw className="h-4 w-4" />
        </Button>

        {/* Volume */}
        <div className="ml-1 flex items-center gap-1">
          <Button
            type="button"
            variant="ghost"
            size="icon"
            className={cn(
              "h-8 w-8",
              inFullscreenHud
                ? "text-white hover:bg-white/15 hover:text-white"
                : "text-muted-foreground"
            )}
            onClick={() => {
              setMuted((prev) => {
                flashOsd(!prev ? "Son coupé" : "Son réactivé");
                return !prev;
              });
            }}
            title="Muet (M)"
            aria-label={muted ? "Réactiver le son" : "Couper le son"}
          >
            {muted || volume === 0 ? (
              <VolumeX className="h-4 w-4" />
            ) : volume < 0.5 ? (
              <Volume1 className="h-4 w-4" />
            ) : (
              <Volume2 className="h-4 w-4" />
            )}
          </Button>
          <input
            type="range"
            min={0}
            max={1}
            step={0.05}
            value={muted ? 0 : volume}
            onChange={(e) => {
              const next = Number(e.target.value);
              setVolume(next);
              if (next > 0 && muted) setMuted(false);
            }}
            aria-label="Volume"
            className="h-1 w-16 cursor-pointer accent-primary sm:w-20"
          />
        </div>

        <span
          className={cn(
            "ml-2 font-mono text-[11px]",
            inFullscreenHud ? "text-white/95" : "text-foreground/90"
          )}
        >
          {inFullscreenHud
            ? `${formatCompactTime(currentTimeMs)} / ${formatCompactTime(safeDuration)}`
            : `${formatTimecodeMs(currentTimeMs)} / ${formatTimecodeMs(safeDuration)}`}
        </span>
      </div>

      {/* Right: Speed, Subtitle settings, PiP, Cinema, Fullscreen */}
      <div className="flex items-center gap-1">
        {/* Playback Speed */}
        <select
          value={playbackRate}
          onChange={(e) => {
            const next = Number(e.target.value);
            setPlaybackRate(next);
            flashOsd(`Vitesse : ${next}×`);
          }}
          title="Vitesse de lecture ([ / ])"
          aria-label="Vitesse de lecture"
          className={cn(
            "h-7 cursor-pointer rounded border px-1.5 font-mono text-[11px] outline-none",
            inFullscreenHud
              ? "border-white/20 bg-black/60 text-white"
              : "border-border bg-secondary/60 text-foreground"
          )}
        >
          {PLAYBACK_RATES.map((rate) => (
            <option key={rate} value={rate} className="bg-zinc-900 text-white">
              {rate}×
            </option>
          ))}
        </select>

        {/* Quick Subtitle Mode Cycle & SDH Toggle in Fullscreen */}
        {inFullscreenHud && (
          <>
            <Button
              type="button"
              variant="ghost"
              size="sm"
              className="h-7 px-2 font-mono text-[11px] text-white hover:bg-white/15 hover:text-white"
              onClick={cycleSubtitleMode}
              title="Mode sous-titres (C)"
            >
              <Captions className="h-3.5 w-3.5" />
              {prefs.mode === "fr"
                ? "FR"
                : prefs.mode === "bilingual"
                  ? "VO+FR"
                  : prefs.mode === "original"
                    ? "VO"
                    : "OFF"}
            </Button>

            <Button
              type="button"
              variant="ghost"
              size="sm"
              className={cn(
                "h-7 px-2 font-mono text-[11px] hover:bg-white/15 hover:text-white",
                prefs.hideSdh ? "bg-primary/40 text-white" : "text-white/80"
              )}
              onClick={toggleHideSdh}
              title="Masquer les mentions malentendants / SDH (S)"
            >
              <EarOff className="h-3.5 w-3.5" />
              {prefs.hideSdh ? "SDH off" : "SDH"}
            </Button>
          </>
        )}

        {/* Previous / Next Episode buttons inside player & fullscreen HUD */}
        {prevEpisode && onNavigateEpisode && (
          <Button
            type="button"
            variant="ghost"
            size="icon"
            className={cn(
              "h-8 w-8",
              inFullscreenHud
                ? "text-white hover:bg-white/15 hover:text-white"
                : "text-muted-foreground hover:text-foreground"
            )}
            onClick={() => {
              if (document.fullscreenElement) {
                document.exitFullscreen().catch(() => {});
              }
              onNavigateEpisode(prevEpisode.id);
            }}
            title={`Épisode précédent : ${prevEpisode.name}`}
            aria-label="Épisode précédent"
          >
            <SkipBack className="h-4 w-4" />
          </Button>
        )}

        {nextEpisode && onNavigateEpisode && (
          <Button
            type="button"
            variant={inFullscreenHud ? "ghost" : "secondary"}
            size="sm"
            className={cn(
              "h-7 gap-1 px-2 text-[11px] font-medium",
              inFullscreenHud &&
                "bg-white/15 text-white hover:bg-white/25 hover:text-white"
            )}
            onClick={() => {
              if (document.fullscreenElement) {
                document.exitFullscreen().catch(() => {});
              }
              onNavigateEpisode(nextEpisode.id);
            }}
            title={`Épisode suivant : ${nextEpisode.name} (Shift+N)`}
          >
            <span className="hidden sm:inline">Épisode suivant</span>
            <SkipForward className="h-3.5 w-3.5" />
          </Button>
        )}

        {/* Subtitle appearance & live sync settings */}
        <Button
          type="button"
          variant={showSubtitleSettings ? "secondary" : "ghost"}
          size="icon"
          className={cn(
            "h-8 w-8",
            inFullscreenHud &&
              !showSubtitleSettings &&
              "text-white hover:bg-white/15 hover:text-white"
          )}
          onClick={() => setShowSubtitleSettings((prev) => !prev)}
          title="Réglages sous-titres (taille, style, synchro)"
          aria-label="Réglages sous-titres"
        >
          <Settings2 className="h-4 w-4" />
        </Button>

        {/* Picture-in-Picture */}
        {pipSupported && videoSrc && !mediaError && (
          <Button
            type="button"
            variant="ghost"
            size="icon"
            className={cn(
              "h-8 w-8",
              inFullscreenHud
                ? "text-white hover:bg-white/15 hover:text-white"
                : "text-muted-foreground hover:text-foreground"
            )}
            onClick={togglePip}
            title="Image dans l'image (PiP)"
            aria-label="Image dans l'image"
          >
            <PictureInPicture2 className="h-4 w-4" />
          </Button>
        )}

        {/* Cinema / Theater Mode toggle (when not in fullscreen) */}
        {!inFullscreenHud && onToggleCinemaMode && (
          <Button
            type="button"
            variant={cinemaMode ? "secondary" : "ghost"}
            size="icon"
            className="h-8 w-8 text-muted-foreground hover:text-foreground"
            onClick={() => {
              onToggleCinemaMode();
              flashOsd(cinemaMode ? "Mode Studio" : "Mode Cinéma");
            }}
            title={cinemaMode ? "Quitter le mode Cinéma (T)" : "Mode Cinéma pleine largeur (T)"}
            aria-label="Mode Cinéma"
          >
            <Monitor className="h-4 w-4" />
          </Button>
        )}

        {/* Native Fullscreen button */}
        <Button
          type="button"
          variant="ghost"
          size="icon"
          className={cn(
            "h-8 w-8",
            inFullscreenHud
              ? "text-white hover:bg-white/15 hover:text-white"
              : "text-muted-foreground hover:text-foreground"
          )}
          onClick={toggleFullscreen}
          title={isFullscreen ? "Quitter le plein écran (F)" : "Plein écran (F)"}
          aria-label={isFullscreen ? "Quitter le plein écran" : "Plein écran"}
        >
          {isFullscreen ? (
            <Minimize className="h-4 w-4" />
          ) : (
            <Maximize className="h-4 w-4" />
          )}
        </Button>
      </div>
    </div>
  );

  return (
    <div className="flex flex-col overflow-hidden rounded-lg border border-border bg-card">
      {/* Top viewport bar (outside fullscreen) */}
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border bg-secondary/30 px-3 py-2">
        <div className="flex items-center gap-2 text-xs font-medium text-foreground">
          <Film className="h-3.5 w-3.5 text-primary" />
          <span>{cinemaMode ? "Lecteur Cinéma" : "Moniteur vidéo"}</span>
          {hasLocalPreview && (
            <span className="rounded bg-primary/15 px-1.5 py-0.5 font-mono text-[10px] text-indigo-300">
              Aperçu local
            </span>
          )}
          {!hasLocalPreview && streamingMode === "live_transcode" && (
            <span
              className="rounded border border-emerald-500/35 bg-emerald-500/10 px-1.5 py-0.5 font-mono text-[10px] text-emerald-300"
              title="Streaming FFmpeg à la volée (0 Go écrit sur disque, idéal pour les Blu-ray 4K / gros MKV)"
            >
              Stream live · 0 Go
            </span>
          )}
          {liveOffsetMs !== 0 && (
            <button
              type="button"
              onClick={() => setLiveOffsetMs(0)}
              className="rounded border border-amber-500/40 bg-amber-500/10 px-1.5 py-0.5 font-mono text-[10px] text-amber-300 hover:bg-amber-500/20"
              title="Cliquer pour remettre le décalage live à 0 ms"
            >
              Synchro {liveOffsetMs > 0 ? "+" : ""}
              {liveOffsetMs} ms ×
            </button>
          )}
        </div>

        <div className="flex flex-wrap items-center gap-1.5">
          {/* Subtitle track mode switch */}
          <div className="inline-flex items-center rounded-md border border-border bg-background/60 p-0.5 text-[10px]">
            {(
              [
                { id: "fr", label: "FR" },
                { id: "bilingual", label: "VO+FR" },
                { id: "original", label: "VO" },
                { id: "off", label: "Off" },
              ] as { id: SubtitleOverlayMode; label: string }[]
            ).map((opt) => (
              <button
                key={opt.id}
                type="button"
                onClick={() => updatePrefs({ mode: opt.id })}
                className={cn(
                  "rounded px-2 py-0.5 font-medium transition-colors",
                  prefs.mode === opt.id
                    ? "bg-primary text-primary-foreground"
                    : "text-muted-foreground hover:text-foreground"
                )}
              >
                {opt.label}
              </button>
            ))}
          </div>

          {/* Hide SDH (hearing-impaired cues) quick toggle */}
          <button
            type="button"
            onClick={toggleHideSdh}
            title="Masquer les mentions malentendants : (rires), [musique], NOM : (touche S)"
            className={cn(
              "inline-flex items-center gap-1 rounded-md border px-2 py-0.5 text-[10px] font-medium transition-colors",
              prefs.hideSdh
                ? "border-primary/60 bg-primary/20 text-indigo-200"
                : "border-border bg-background/60 text-muted-foreground hover:text-foreground"
            )}
          >
            <EarOff className="h-3 w-3" />
            {prefs.hideSdh ? "Sans SDH" : "Masquer SDH"}
          </button>

          <input
            ref={fileInputRef}
            type="file"
            accept=".mp4,.mkv,.mov,.webm,video/*"
            className="hidden"
            onChange={(e) => {
              const file = e.target.files?.[0];
              if (file) onAttachLocalVideo(file);
              e.target.value = "";
            }}
          />

          {!videoSrc ? (
            <Button
              type="button"
              variant="outline"
              size="sm"
              className="h-6 px-2 text-[11px]"
              onClick={() => fileInputRef.current?.click()}
            >
              <Upload className="h-3 w-3" />
              Vidéo locale
            </Button>
          ) : (
            hasLocalPreview &&
            onClearLocalVideo && (
              <Button
                type="button"
                variant="ghost"
                size="sm"
                className="h-6 px-2 text-[11px]"
                onClick={onClearLocalVideo}
              >
                Retirer
              </Button>
            )
          )}
        </div>
      </div>

      {/* Cinema Stage (Fullscreen target so custom subtitles & HUD stay visible!) */}
      <div
        ref={stageRef}
        onMouseMove={bumpHud}
        onMouseEnter={() => setHudVisible(true)}
        className={cn(
          "relative w-full bg-black select-none overflow-hidden",
          isFullscreen
            ? "flex h-screen w-screen items-center justify-center"
            : cinemaMode
              ? "aspect-video max-h-[76vh]"
              : "aspect-video",
          isFullscreen && !hudVisible && isPlaying && "cursor-none"
        )}
      >
        {videoSrc && !mediaError ? (
          <video
            ref={videoRef}
            src={videoSrc}
            className="h-full w-full object-contain"
            playsInline
            preload="metadata"
            onClick={handleStageClick}
            onDoubleClick={handleStageDoubleClick}
            onTimeUpdate={(e) => {
              const rawMs = Math.round(e.currentTarget.currentTime * 1000);
              onTimeUpdate(
                streamingMode === "live_transcode"
                  ? liveStreamStartMs + rawMs
                  : rawMs
              );
            }}
            onLoadedMetadata={(e) => {
              const dur = e.currentTarget.duration;
              if (
                streamingMode !== "live_transcode" &&
                Number.isFinite(dur) &&
                dur > 0
              ) {
                onDurationChange(Math.round(dur * 1000));
              }
              e.currentTarget.playbackRate = playbackRate;
            }}
            onCanPlay={(e) => {
              if (streamingMode === "live_transcode" && liveStreamStartMs > 0) {
                e.currentTarget.play().catch(() => {});
              }
            }}
            onPlay={() => {
              setAutoNextCountdown(null);
              onPlayStateChange(true);
            }}
            onPause={() => onPlayStateChange(false)}
            onEnded={() => {
              onPlayStateChange(false);
              if (nextEpisode && onNavigateEpisode) {
                setAutoNextCountdown(10);
              }
            }}
            onError={() =>
              setMediaError(
                "Le navigateur ne peut pas décoder ce flux vidéo directement (ex. codec MKV). La timeline et la prévisualisation des sous-titres restent actives."
              )
            }
          />
        ) : (
          <div
            onClick={handleStageClick}
            onDoubleClick={handleStageDoubleClick}
            className="flex h-full w-full cursor-pointer flex-col items-center justify-center bg-[radial-gradient(circle_at_center,_hsl(240_8%_11%)_0%,_hsl(240_10%_4%)_100%)] px-6 text-center"
          >
            <div className="flex h-11 w-11 items-center justify-center rounded-full border border-border bg-card/80 text-muted-foreground">
              <Captions className="h-5 w-5" />
            </div>
            <p className="mt-3 text-xs font-medium text-foreground/90">
              {mediaError
                ? "Aperçu sous-titres (codec vidéo non lisible par le navigateur)"
                : "Moniteur de prévisualisation sous-titres"}
            </p>
            <p className="mt-1 max-w-sm text-[11px] text-muted-foreground">
              {mediaError ??
                "Lancez la lecture (Espace) pour simuler le défilement des sous-titres ou chargez une vidéo locale pour prévisualiser l'incrustation."}
            </p>
          </div>
        )}

        {/* Resume Playback Banner (if user previously watched part of this video) */}
        {resumeTimeMs !== null && resumeTimeMs > 5000 && !isPlaying && currentTimeMs < 3000 && (
          <div className="absolute left-3 top-3 z-20 flex items-center gap-2 rounded-full border border-white/15 bg-black/80 px-3 py-1.5 text-xs text-white shadow-lg backdrop-blur-sm">
            <button
              type="button"
              onClick={() => {
                onSeek(resumeTimeMs);
                onDismissResume?.();
                onTogglePlay();
              }}
              className="inline-flex items-center gap-1.5 font-medium text-indigo-300 hover:text-indigo-200"
            >
              <Play className="h-3.5 w-3.5 fill-current" />
              Reprendre à {formatCompactTime(resumeTimeMs)}
            </button>
            {onDismissResume && (
              <button
                type="button"
                onClick={onDismissResume}
                className="text-zinc-400 hover:text-white"
                aria-label="Fermer la reprise"
              >
                <X className="h-3.5 w-3.5" />
              </button>
            )}
          </div>
        )}

        {/* Fugitive OSD Toast (Play / Pause / Volume / Speed / Sync) */}
        {osdMessage && (
          <div className="pointer-events-none absolute left-1/2 top-5 z-30 -translate-x-1/2 rounded-full border border-white/15 bg-black/80 px-3.5 py-1.5 font-mono text-xs font-medium text-white shadow-lg backdrop-blur-sm">
            {osdMessage}
          </div>
        )}

        {/* Fullscreen Top Header (auto-hides with HUD) */}
        {isFullscreen && (
          <div
            className={cn(
              "pointer-events-none absolute inset-x-0 top-0 z-20 flex items-center justify-between bg-gradient-to-b from-black/80 via-black/40 to-transparent px-6 py-4 transition-opacity duration-200",
              hudVisible ? "opacity-100" : "opacity-0"
            )}
          >
            <div className="min-w-0">
              <p className="truncate text-base font-semibold text-white drop-shadow">
                {projectTitle ?? "Lecture vidéo"}
              </p>
              <p className="font-mono text-xs text-zinc-300">
                {playbackRate !== 1 ? `${playbackRate}× · ` : ""}
                Sous-titres :{" "}
                {prefs.mode === "fr"
                  ? "Français"
                  : prefs.mode === "bilingual"
                    ? "Bilingue VO + FR"
                    : prefs.mode === "original"
                      ? "Version originale"
                      : "Désactivés"}
                {liveOffsetMs !== 0
                  ? ` · Synchro ${liveOffsetMs > 0 ? "+" : ""}${liveOffsetMs} ms`
                  : ""}
              </p>
            </div>
            <Button
              type="button"
              variant="ghost"
              size="icon"
              className="pointer-events-auto h-9 w-9 text-white hover:bg-white/15 hover:text-white"
              onClick={toggleFullscreen}
              title="Quitter le plein écran (Échap / F)"
            >
              <Minimize className="h-5 w-5" />
            </Button>
          </div>
        )}

        {/* Subtitle Appearance & Live Sync Popover (works inside Fullscreen too!) */}
        {showSubtitleSettings && (
          <div
            onClick={(e) => e.stopPropagation()}
            className={cn(
              "absolute right-3 z-30 w-72 rounded-lg border border-white/15 bg-zinc-950/95 p-3.5 text-xs text-zinc-100 shadow-2xl backdrop-blur-md",
              isFullscreen ? "bottom-24" : "bottom-3"
            )}
          >
            <div className="mb-2.5 flex items-center justify-between">
              <span className="font-semibold text-white">
                Apparence & Synchro sous-titres
              </span>
              <button
                type="button"
                onClick={() => setShowSubtitleSettings(false)}
                className="text-zinc-400 hover:text-white"
              >
                <X className="h-3.5 w-3.5" />
              </button>
            </div>

            <div className="space-y-3">
              {/* Font size */}
              <div>
                <p className="mb-1 text-[10px] uppercase tracking-wider text-zinc-400">
                  Taille du texte
                </p>
                <div className="grid grid-cols-4 gap-1">
                  {(["sm", "md", "lg", "xl"] as SubtitleFontSize[]).map((sz) => (
                    <button
                      key={sz}
                      type="button"
                      onClick={() => updatePrefs({ fontSize: sz })}
                      className={cn(
                        "rounded border py-1 font-mono text-[11px] uppercase transition-colors",
                        prefs.fontSize === sz
                          ? "border-primary bg-primary text-primary-foreground"
                          : "border-white/10 bg-white/5 text-zinc-300 hover:bg-white/10"
                      )}
                    >
                      {sz}
                    </button>
                  ))}
                </div>
              </div>

              {/* Visual style */}
              <div>
                <p className="mb-1 text-[10px] uppercase tracking-wider text-zinc-400">
                  Style d&apos;affichage
                </p>
                <div className="grid grid-cols-3 gap-1">
                  {(
                    [
                      { id: "box", label: "Boîte" },
                      { id: "outline", label: "Cinéma" },
                      { id: "yellow", label: "Jaune" },
                    ] as { id: SubtitleVisualStyle; label: string }[]
                  ).map((st) => (
                    <button
                      key={st.id}
                      type="button"
                      onClick={() => updatePrefs({ style: st.id })}
                      className={cn(
                        "rounded border py-1 text-[11px] transition-colors",
                        prefs.style === st.id
                          ? "border-primary bg-primary text-primary-foreground"
                          : "border-white/10 bg-white/5 text-zinc-300 hover:bg-white/10"
                      )}
                    >
                      {st.label}
                    </button>
                  ))}
                </div>
              </div>

              {/* Vertical position */}
              <div>
                <p className="mb-1 text-[10px] uppercase tracking-wider text-zinc-400">
                  Position verticale
                </p>
                <div className="grid grid-cols-3 gap-1">
                  {(
                    [
                      { id: "low", label: "Bas" },
                      { id: "mid", label: "Moyen" },
                      { id: "high", label: "Haut" },
                    ] as { id: SubtitlePosition; label: string }[]
                  ).map((pos) => (
                    <button
                      key={pos.id}
                      type="button"
                      onClick={() => updatePrefs({ position: pos.id })}
                      className={cn(
                        "rounded border py-1 text-[11px] transition-colors",
                        prefs.position === pos.id
                          ? "border-primary bg-primary text-primary-foreground"
                          : "border-white/10 bg-white/5 text-zinc-300 hover:bg-white/10"
                      )}
                    >
                      {pos.label}
                    </button>
                  ))}
                </div>
              </div>

              {/* Hide SDH (hearing-impaired) toggle */}
              <div className="flex items-center justify-between gap-2 rounded border border-white/10 bg-white/5 px-2.5 py-2">
                <div>
                  <p className="text-[11px] font-medium text-white">
                    Masquer mentions SDH (S)
                  </p>
                  <p className="text-[10px] text-zinc-400">
                    Cache (rires), [musique], NOM :
                  </p>
                </div>
                <button
                  type="button"
                  onClick={toggleHideSdh}
                  className={cn(
                    "rounded px-2 py-1 font-mono text-[10px] font-semibold transition-colors",
                    prefs.hideSdh
                      ? "bg-primary text-primary-foreground"
                      : "bg-white/10 text-zinc-300 hover:bg-white/20"
                  )}
                >
                  {prefs.hideSdh ? "ACTIF" : "OFF"}
                </button>
              </div>

              {/* Live subtitle sync offset */}
              <div>
                <div className="mb-1 flex items-center justify-between text-[10px] uppercase tracking-wider text-zinc-400">
                  <span>Synchro à la volée (G / H)</span>
                  <span className="font-mono text-zinc-200">
                    {liveOffsetMs > 0 ? "+" : ""}
                    {liveOffsetMs} ms
                  </span>
                </div>
                <div className="grid grid-cols-5 gap-1">
                  {[-500, -100, 0, 100, 500].map((val) => (
                    <button
                      key={val}
                      type="button"
                      onClick={() =>
                        val === 0 ? setLiveOffsetMs(0) : nudgeOffset(val)
                      }
                      className="rounded border border-white/10 bg-white/5 py-1 font-mono text-[10px] text-zinc-200 hover:bg-white/15"
                    >
                      {val === 0 ? "0" : val > 0 ? `+${val}` : val}
                    </button>
                  ))}
                </div>
              </div>
            </div>
          </div>
        )}

        {/* Live Subtitle Overlay (scales natively inside Fullscreen & Cinema!) */}
        {primaryOverlayText && (
          <div
            className={cn(
              "pointer-events-none absolute inset-x-4 z-10 flex flex-col items-center gap-1.5 text-center transition-[bottom] duration-200",
              subtitleBottomClass
            )}
          >
            {secondaryOverlayText && (
              <div
                className={cn(
                  "max-w-[90%] whitespace-pre-wrap font-normal leading-snug text-zinc-200",
                  prefs.style === "box"
                    ? "rounded bg-black/70 px-2.5 py-0.5"
                    : "[text-shadow:0_1px_4px_rgba(0,0,0,0.95),1px_1px_0_#000,-1px_-1px_0_#000]",
                  isFullscreen || cinemaMode ? "text-base sm:text-lg" : "text-xs"
                )}
              >
                {renderFormattedSubtitle(secondaryOverlayText)}
              </div>
            )}
            <div className={subtitleTextClass}>
              {renderFormattedSubtitle(primaryOverlayText)}
            </div>
          </div>
        )}

        {/* Netflix-style Auto-Next Episode Overlay on Video End */}
        {autoNextCountdown !== null && nextEpisode && onNavigateEpisode && (
          <div
            onClick={(e) => e.stopPropagation()}
            className="absolute bottom-20 right-4 z-30 w-80 max-w-[calc(100%-2rem)] rounded-lg border border-white/15 bg-zinc-950/95 p-4 text-white shadow-2xl backdrop-blur-md"
          >
            <p className="text-[10px] font-semibold uppercase tracking-wider text-indigo-300">
              Épisode suivant dans {autoNextCountdown} s
            </p>
            <p className="mt-1 line-clamp-2 text-sm font-semibold text-white">
              {nextEpisode.name}
            </p>
            <div className="mt-3 flex items-center gap-2">
              <Button
                type="button"
                size="sm"
                className="h-8 flex-1 text-xs"
                onClick={() => {
                  setAutoNextCountdown(null);
                  if (document.fullscreenElement) {
                    document.exitFullscreen().catch(() => {});
                  }
                  onNavigateEpisode(nextEpisode.id);
                }}
              >
                <SkipForward className="h-3.5 w-3.5" />
                Lancer maintenant
              </Button>
              <Button
                type="button"
                variant="outline"
                size="sm"
                className="h-8 border-white/20 bg-white/5 text-xs text-white hover:bg-white/15"
                onClick={() => setAutoNextCountdown(null)}
              >
                Annuler
              </Button>
            </div>
          </div>
        )}

        {/* Fullscreen Floating Bottom HUD */}
        {isFullscreen && (
          <div
            onClick={(e) => e.stopPropagation()}
            className={cn(
              "absolute inset-x-0 bottom-0 z-20 space-y-2 bg-gradient-to-t from-black/90 via-black/60 to-transparent px-6 pb-5 pt-10 transition-opacity duration-200",
              hudVisible ? "opacity-100" : "pointer-events-none opacity-0"
            )}
          >
            {renderScrubBar(true)}
            {renderTransportControls(true)}
          </div>
        )}
      </div>

      {/* Standard Bottom Controls (outside fullscreen) */}
      <div className="space-y-1.5 border-t border-border bg-card px-3.5 py-2.5">
        {renderScrubBar(false)}
        {renderTransportControls(false)}
      </div>
    </div>
  );
}
