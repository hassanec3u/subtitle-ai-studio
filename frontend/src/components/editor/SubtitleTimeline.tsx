"use client";

import { useMemo, useState } from "react";
import {
  ChevronLeft,
  ChevronRight,
  FastForward,
  Pause,
  Play,
  Rewind,
  ZoomIn,
  ZoomOut,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { cn, formatDurationMs, formatTimecodeMs } from "@/lib/utils";
import type { SubtitleEntry } from "@/types";

interface SubtitleTimelineProps {
  entries: SubtitleEntry[];
  selectedId: string | null;
  activeCueId: string | null;
  currentTimeMs: number;
  durationMs: number;
  isPlaying: boolean;
  onSeek: (ms: number) => void;
  onSelectCue: (entry: SubtitleEntry) => void;
  onTogglePlay: () => void;
  onStepSeconds: (delta: number) => void;
  onNavigateCue: (delta: -1 | 1) => void;
}

const ZOOM_LEVELS = [1, 2, 4, 8] as const;

export function SubtitleTimeline({
  entries,
  selectedId,
  activeCueId,
  currentTimeMs,
  durationMs,
  isPlaying,
  onSeek,
  onSelectCue,
  onTogglePlay,
  onStepSeconds,
  onNavigateCue,
}: SubtitleTimelineProps) {
  const [zoomIdx, setZoomIdx] = useState(0);
  const zoom = ZOOM_LEVELS[zoomIdx];

  const effectiveDuration = useMemo(() => {
    const maxEnd = entries.reduce((acc, item) => Math.max(acc, item.end_time), 0);
    return Math.max(durationMs, maxEnd, 10_000);
  }, [durationMs, entries]);

  const ticks = useMemo(() => {
    const targetTicks = Math.min(48, Math.max(6, 8 * zoom));
    const stepMs = Math.max(1000, Math.round(effectiveDuration / targetTicks / 1000) * 1000);
    const list: number[] = [];
    for (let t = 0; t <= effectiveDuration; t += stepMs) {
      list.push(t);
    }
    return list;
  }, [effectiveDuration, zoom]);

  const playheadPct = Math.min(
    100,
    Math.max(0, (currentTimeMs / effectiveDuration) * 100)
  );

  const selectedIndex = entries.findIndex((e) => e.id === selectedId);

  return (
    <div className="overflow-hidden rounded-lg border border-border bg-card">
      {/* Timeline Transport & Controls Header */}
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border bg-secondary/35 px-3.5 py-2">
        <div className="flex items-center gap-1">
          <Button
            type="button"
            variant="ghost"
            size="sm"
            className="h-7 px-2 text-xs"
            disabled={entries.length === 0}
            onClick={() => onNavigateCue(-1)}
            title="Sous-titre précédent (Alt+↑)"
          >
            <ChevronLeft className="h-3.5 w-3.5" />
            Préc.
          </Button>
          <Button
            type="button"
            variant="ghost"
            size="icon"
            className="h-7 w-7"
            onClick={() => onStepSeconds(-2)}
            title="Reculer 2s (Alt+←)"
            aria-label="Reculer 2 secondes"
          >
            <Rewind className="h-3.5 w-3.5" />
          </Button>
          <Button
            type="button"
            variant="secondary"
            size="icon"
            className="h-7 w-7"
            onClick={onTogglePlay}
            title="Lecture / Pause (Espace)"
            aria-label={isPlaying ? "Pause" : "Lecture"}
          >
            {isPlaying ? (
              <Pause className="h-3.5 w-3.5" />
            ) : (
              <Play className="h-3.5 w-3.5" />
            )}
          </Button>
          <Button
            type="button"
            variant="ghost"
            size="icon"
            className="h-7 w-7"
            onClick={() => onStepSeconds(2)}
            title="Avancer 2s (Alt+→)"
            aria-label="Avancer 2 secondes"
          >
            <FastForward className="h-3.5 w-3.5" />
          </Button>
          <Button
            type="button"
            variant="ghost"
            size="sm"
            className="h-7 px-2 text-xs"
            disabled={entries.length === 0}
            onClick={() => onNavigateCue(1)}
            title="Sous-titre suivant (Alt+↓)"
          >
            Suiv.
            <ChevronRight className="h-3.5 w-3.5" />
          </Button>
        </div>

        <div className="flex items-center gap-3 font-mono text-[11px] text-muted-foreground">
          <span className="text-foreground">
            {formatTimecodeMs(currentTimeMs)}
          </span>
          <span>
            Ligne{" "}
            <strong className="text-foreground">
              {selectedIndex >= 0 ? selectedIndex + 1 : "—"}
            </strong>{" "}
            / {entries.length}
          </span>
        </div>

        <div className="flex items-center gap-1">
          <Button
            type="button"
            variant="ghost"
            size="icon"
            className="h-7 w-7"
            disabled={zoomIdx === 0}
            onClick={() => setZoomIdx((i) => Math.max(0, i - 1))}
            aria-label="Dézoomer la timeline"
          >
            <ZoomOut className="h-3.5 w-3.5" />
          </Button>
          <span className="w-8 text-center font-mono text-[11px] text-muted-foreground">
            {zoom}×
          </span>
          <Button
            type="button"
            variant="ghost"
            size="icon"
            className="h-7 w-7"
            disabled={zoomIdx === ZOOM_LEVELS.length - 1}
            onClick={() =>
              setZoomIdx((i) => Math.min(ZOOM_LEVELS.length - 1, i + 1))
            }
            aria-label="Zoomer la timeline"
          >
            <ZoomIn className="h-3.5 w-3.5" />
          </Button>
        </div>
      </div>

      {/* Scrollable Track Area */}
      <div className="overflow-x-auto bg-background/70">
        <div
          className="relative select-none"
          style={{ width: `${zoom * 100}%`, minWidth: "100%" }}
        >
          {/* Time Ruler (click to seek) */}
          <div
            onClick={(e) => {
              const rect = e.currentTarget.getBoundingClientRect();
              const ratio = Math.min(
                1,
                Math.max(0, (e.clientX - rect.left) / rect.width)
              );
              onSeek(Math.round(ratio * effectiveDuration));
            }}
            className="relative h-6 cursor-pointer border-b border-border/80 bg-secondary/25"
          >
            {ticks.map((ms) => {
              const leftPct = (ms / effectiveDuration) * 100;
              return (
                <div
                  key={ms}
                  className="pointer-events-none absolute top-0 flex h-full flex-col justify-end border-l border-border/60 pl-1"
                  style={{ left: `${leftPct}%` }}
                >
                  <span className="font-mono text-[9px] text-muted-foreground/80">
                    {formatDurationMs(ms)}
                  </span>
                </div>
              );
            })}
          </div>

          {/* Subtitle Blocks Track */}
          <div
            onClick={(e) => {
              if (e.target !== e.currentTarget) return;
              const rect = e.currentTarget.getBoundingClientRect();
              const ratio = Math.min(
                1,
                Math.max(0, (e.clientX - rect.left) / rect.width)
              );
              onSeek(Math.round(ratio * effectiveDuration));
            }}
            className="relative h-14 cursor-pointer px-0 py-2"
          >
            {entries.map((entry) => {
              const leftPct = (entry.start_time / effectiveDuration) * 100;
              const widthPct = Math.max(
                0.35,
                ((entry.end_time - entry.start_time) / effectiveDuration) * 100
              );
              const isSelected = entry.id === selectedId;
              const isActive = entry.id === activeCueId;
              const isTranslated = Boolean(entry.translated_text.trim());

              return (
                <button
                  key={entry.id}
                  type="button"
                  onClick={() => onSelectCue(entry)}
                  title={`#${entry.sequence_number} (${entry.start_timecode} → ${entry.end_timecode})\n${entry.translated_text || entry.original_text}`}
                  style={{
                    left: `${leftPct}%`,
                    width: `${widthPct}%`,
                  }}
                  className={cn(
                    "absolute top-2 flex h-10 items-center overflow-hidden rounded border px-1.5 text-left text-[10px] transition-colors",
                    entry.has_overlap
                      ? "border-amber-500/60 bg-amber-500/20 text-amber-100"
                      : isTranslated
                        ? "border-primary/50 bg-primary/20 text-indigo-100"
                        : "border-zinc-700 bg-zinc-800/80 text-zinc-300",
                    isActive && "ring-1 ring-white/80",
                    isSelected &&
                      "z-10 border-white bg-primary/40 text-white shadow-sm"
                  )}
                >
                  <span className="truncate font-mono">
                    #{entry.sequence_number}{" "}
                    {entry.translated_text || entry.original_text}
                  </span>
                </button>
              );
            })}
          </div>

          {/* Playhead vertical line */}
          <div
            className="pointer-events-none absolute inset-y-0 z-20 w-[2px] bg-primary"
            style={{ left: `${playheadPct}%` }}
          >
            <div className="absolute -left-[4px] top-0 h-2.5 w-2.5 rounded-b-sm bg-primary" />
          </div>
        </div>
      </div>
    </div>
  );
}
