"use client";

import { useCallback, useEffect, useState } from "react";
import {
  AlertTriangle,
  CheckCircle2,
  Download,
  FileCode2,
  Film,
  FolderCheck,
  Loader2,
  XCircle,
  Zap,
} from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Label } from "@/components/ui/label";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { Switch } from "@/components/ui/switch";
import { cn } from "@/lib/utils";
import { subtitlesService } from "@/services/subtitles.service";
import type {
  ExportCheckReport,
  ExportFormat,
  ExportTrack,
  SaveSiblingSrtResponse,
  VideoExportContainer,
  VideoSoftSubExportResponse,
} from "@/types";

interface ExportDialogProps {
  projectId: string;
  hasServerVideo?: boolean;
  isLinkedLibrary?: boolean;
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onBeforeExport?: () => Promise<void>;
}

function formatFileSize(bytes: number): string {
  if (bytes >= 1024 * 1024 * 1024) {
    return `${(bytes / (1024 * 1024 * 1024)).toFixed(2)} Go`;
  }
  if (bytes >= 1024 * 1024) {
    return `${(bytes / (1024 * 1024)).toFixed(1)} Mo`;
  }
  return `${Math.max(1, Math.round(bytes / 1024))} Ko`;
}

export function ExportDialog({
  projectId,
  hasServerVideo = false,
  isLinkedLibrary = false,
  open,
  onOpenChange,
  onBeforeExport,
}: ExportDialogProps) {
  const [exportTab, setExportTab] = useState<"subtitle" | "video">("subtitle");
  const [format, setFormat] = useState<ExportFormat>("srt");
  const [videoContainer, setVideoContainer] =
    useState<VideoExportContainer>("mkv");
  const [track, setTrack] = useState<ExportTrack>("translated");
  const [includeOriginalTrack, setIncludeOriginalTrack] = useState(true);
  const [fallbackToOriginal, setFallbackToOriginal] = useState(true);
  const [stripSdh, setStripSdh] = useState(false);
  const [report, setReport] = useState<ExportCheckReport | null>(null);
  const [loading, setLoading] = useState(false);
  const [downloading, setDownloading] = useState(false);
  const [savingSibling, setSavingSibling] = useState(false);
  const [siblingResult, setSiblingResult] =
    useState<SaveSiblingSrtResponse | null>(null);
  const [muxingVideo, setMuxingVideo] = useState(false);
  const [videoResult, setVideoResult] =
    useState<VideoSoftSubExportResponse | null>(null);
  const [error, setError] = useState<string | null>(null);

  const runCheck = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      if (onBeforeExport) {
        await onBeforeExport();
      }
      const data = await subtitlesService.checkExport(projectId, {
        format: exportTab === "video" ? "srt" : format,
        track,
        fallback_to_original: fallbackToOriginal,
        strip_sdh: stripSdh,
      });
      setReport(data);
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Impossible de vérifier le fichier avant export."
      );
    } finally {
      setLoading(false);
    }
  }, [projectId, exportTab, format, track, fallbackToOriginal, stripSdh, onBeforeExport]);

  useEffect(() => {
    if (open) {
      setVideoResult(null);
      setSiblingResult(null);
      runCheck();
    }
  }, [open, runCheck]);

  const handleSaveSiblingSrt = async () => {
    if (!report?.can_export || !isLinkedLibrary) return;
    setSavingSibling(true);
    setError(null);
    setSiblingResult(null);
    try {
      if (onBeforeExport) {
        await onBeforeExport();
      }
      const res = await subtitlesService.saveSiblingSrt(projectId, {
        format,
        track,
        fallback_to_original: fallbackToOriginal,
        strip_sdh: stripSdh,
      });
      setSiblingResult(res);
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Impossible d'enregistrer le fichier sous-titres à côté de la vidéo."
      );
    } finally {
      setSavingSibling(false);
    }
  };

  const handleDownloadSubtitle = async () => {
    if (!report?.can_export) return;
    setDownloading(true);
    setError(null);
    try {
      const url = subtitlesService.getExportDownloadUrl(projectId, {
        format,
        track,
        fallback_to_original: fallbackToOriginal,
        strip_sdh: stripSdh,
      });
      const response = await fetch(url);
      if (!response.ok) {
        throw new Error(
          `Erreur serveur (${response.status}) lors du téléchargement.`
        );
      }
      const blob = await response.blob();
      const objectUrl = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = objectUrl;
      a.download = report.filename;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(objectUrl);
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Impossible de télécharger le fichier."
      );
    } finally {
      setDownloading(false);
    }
  };

  const handleExportVideo = async () => {
    if (!report?.can_export || !hasServerVideo) return;
    setMuxingVideo(true);
    setError(null);
    setVideoResult(null);
    try {
      if (onBeforeExport) {
        await onBeforeExport();
      }
      const res = await subtitlesService.exportVideoSoftSub(projectId, {
        container: videoContainer,
        track,
        include_original_track: includeOriginalTrack,
        fallback_to_original: fallbackToOriginal,
        strip_sdh: stripSdh,
      });
      setVideoResult(res);

      // Stream large video directly through the browser download manager (no JS memory spike)
      const downloadUrl = subtitlesService.getVideoExportDownloadUrl(
        projectId,
        res.filename
      );
      const a = document.createElement("a");
      a.href = downloadUrl;
      a.download = res.filename;
      document.body.appendChild(a);
      a.click();
      a.remove();
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Impossible d'intégrer les sous-titres dans la vidéo."
      );
    } finally {
      setMuxingVideo(false);
    }
  };

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-h-[90vh] max-w-2xl overflow-y-auto">
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2">
            {exportTab === "video" ? (
              <Film className="h-4 w-4 text-primary" />
            ) : (
              <FileCode2 className="h-4 w-4 text-primary" />
            )}
            Exporter le projet
          </DialogTitle>
          <DialogDescription>
            Téléchargez les sous-titres seuls (.srt / .vtt) ou intégrez-les directement
            dans le fichier vidéo sans aucune perte de qualité (Soft-sub instantané).
          </DialogDescription>
        </DialogHeader>

        {/* Export mode tabs */}
        <div className="grid grid-cols-2 gap-1.5 rounded-lg border border-border bg-secondary/30 p-1">
          <button
            type="button"
            onClick={() => {
              setExportTab("subtitle");
              setError(null);
            }}
            className={cn(
              "inline-flex items-center justify-center gap-2 rounded-md px-3 py-2 text-xs font-medium transition-colors",
              exportTab === "subtitle"
                ? "bg-primary text-primary-foreground shadow-sm"
                : "text-muted-foreground hover:text-foreground"
            )}
          >
            <FileCode2 className="h-3.5 w-3.5" />
            Sous-titres (.srt / .vtt)
          </button>
          <button
            type="button"
            onClick={() => {
              setExportTab("video");
              setError(null);
            }}
            className={cn(
              "inline-flex items-center justify-center gap-2 rounded-md px-3 py-2 text-xs font-medium transition-colors",
              exportTab === "video"
                ? "bg-primary text-primary-foreground shadow-sm"
                : "text-muted-foreground hover:text-foreground"
            )}
          >
            <Film className="h-3.5 w-3.5" />
            Vidéo Soft-sub (.mkv / .mp4)
          </button>
        </div>

        {/* Options for Subtitle vs Video Soft-sub */}
        {exportTab === "subtitle" ? (
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <div className="space-y-1.5">
              <Label>Format de sortie</Label>
              <Select
                value={format}
                onValueChange={(v) => setFormat(v as ExportFormat)}
              >
                <SelectTrigger className="h-9 text-xs">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="srt">SRT — SubRip (.srt, prioritaire)</SelectItem>
                  <SelectItem value="vtt">VTT — WebVTT (.vtt)</SelectItem>
                </SelectContent>
              </Select>
            </div>

            <div className="space-y-1.5">
              <Label>Piste à exporter</Label>
              <Select
                value={track}
                onValueChange={(v) => setTrack(v as ExportTrack)}
              >
                <SelectTrigger className="h-9 text-xs">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="translated">Français (traduction)</SelectItem>
                  <SelectItem value="bilingual">Bilingue (VO + FR)</SelectItem>
                  <SelectItem value="original">Original (VO uniquement)</SelectItem>
                </SelectContent>
              </Select>
            </div>
          </div>
        ) : !hasServerVideo ? (
          <div className="rounded-md border border-amber-500/30 bg-amber-500/10 px-3.5 py-3 text-xs text-amber-200">
            Ce projet a été créé à partir d&apos;un fichier <strong>.srt seul</strong> (sans vidéo importée sur le serveur). Pour intégrer les sous-titres dans une vidéo, importez le fichier vidéo depuis <strong>Nouveau projet → Importation vidéo</strong>.
          </div>
        ) : (
          <div className="space-y-3">
            <div className="flex items-start gap-2.5 rounded-md border border-emerald-500/25 bg-emerald-500/[0.06] px-3 py-2.5 text-xs text-emerald-200">
              <Zap className="mt-0.5 h-4 w-4 shrink-0 text-emerald-400" />
              <div>
                <p className="font-medium text-emerald-100">
                  Remuxage instantané sans perte (−c:v copy −c:a copy)
                </p>
                <p className="mt-0.5 text-[11px] text-emerald-200/80">
                  Zéro ré-encodage : qualité image et audio 100 % identiques à l&apos;original,
                  piste française sélectionnée par défaut et activable/désactivable dans VLC, Plex, Jellyfin ou votre TV.
                </p>
              </div>
            </div>

            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <div className="space-y-1.5">
                <Label>Conteneur vidéo</Label>
                <Select
                  value={videoContainer}
                  onValueChange={(v) => setVideoContainer(v as VideoExportContainer)}
                >
                  <SelectTrigger className="h-9 text-xs">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="mkv">
                      MKV (.mkv · recommandé, universel + italiques)
                    </SelectItem>
                    <SelectItem value="mp4">
                      MP4 (.mp4 · mov_text, Apple / lecteurs natifs)
                    </SelectItem>
                  </SelectContent>
                </Select>
              </div>

              <div className="space-y-1.5">
                <Label>Piste par défaut intégrée</Label>
                <Select
                  value={track}
                  onValueChange={(v) => setTrack(v as ExportTrack)}
                >
                  <SelectTrigger className="h-9 text-xs">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="translated">Français (par défaut)</SelectItem>
                    <SelectItem value="bilingual">Bilingue (VO + FR)</SelectItem>
                    <SelectItem value="original">Original (VO uniquement)</SelectItem>
                  </SelectContent>
                </Select>
              </div>
            </div>

            {track !== "original" && (
              <div className="flex items-center justify-between rounded-md border border-border bg-secondary/35 px-3 py-2.5">
                <div className="space-y-0.5 pr-4">
                  <p className="text-xs font-medium text-foreground">
                    Ajouter aussi la piste VO en 2e piste activable
                  </p>
                  <p className="text-[11px] text-muted-foreground">
                    Permet de basculer entre Français (par défaut) et VO dans VLC / Plex / TV.
                  </p>
                </div>
                <Switch
                  checked={includeOriginalTrack}
                  onCheckedChange={setIncludeOriginalTrack}
                />
              </div>
            )}
          </div>
        )}

        {track === "translated" && (exportTab === "subtitle" || hasServerVideo) && (
          <div className="flex items-center justify-between rounded-md border border-border bg-secondary/35 px-3 py-2.5">
            <div className="space-y-0.5 pr-4">
              <p className="text-xs font-medium text-foreground">
                Secours texte source sur lignes non traduites
              </p>
              <p className="text-[11px] text-muted-foreground">
                Évite les sous-titres vides si certaines lignes n&apos;ont pas encore été traduites.
              </p>
            </div>
            <Switch
              checked={fallbackToOriginal}
              onCheckedChange={setFallbackToOriginal}
            />
          </div>
        )}

        {(exportTab === "subtitle" || hasServerVideo) && (
          <div className="flex items-center justify-between rounded-md border border-border bg-secondary/35 px-3 py-2.5">
            <div className="space-y-0.5 pr-4">
              <p className="text-xs font-medium text-foreground">
                Masquer les mentions malentendants (SDH)
              </p>
              <p className="text-[11px] text-muted-foreground">
                Supprime les didascalies <code>(rires)</code>, effets <code>[musique]</code> et préfixes <code>NOM :</code> des sous-titres exportés.
              </p>
            </div>
            <Switch
              checked={stripSdh}
              onCheckedChange={setStripSdh}
            />
          </div>
        )}

        {error && (
          <div className="rounded-md border border-rose-500/30 bg-rose-500/10 px-3 py-2 text-xs text-rose-200">
            {error}
          </div>
        )}

        {siblingResult && exportTab === "subtitle" && (
          <div className="flex items-start gap-2 rounded-md border border-emerald-500/30 bg-emerald-500/10 px-3 py-2.5 text-xs text-emerald-200">
            <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-emerald-400" />
            <div className="min-w-0">
              <p className="font-medium text-emerald-100">
                Enregistré dans votre dossier Vidéos ({siblingResult.exported_cues} blocs)
              </p>
              <p className="mt-0.5 break-all font-mono text-[11px] text-emerald-200/85">
                {siblingResult.host_display_path}
              </p>
              <p className="mt-1 text-[11px] text-emerald-200/75">
                Ouvrez le film dans VLC, MPV, Plex ou votre TV : la piste française se charge automatiquement (0 Go dupliqué).
              </p>
            </div>
          </div>
        )}

        {videoResult && exportTab === "video" && (
          <div className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-emerald-500/30 bg-emerald-500/10 px-3 py-2.5 text-xs text-emerald-200">
            <div className="flex items-center gap-2 min-w-0">
              <CheckCircle2 className="h-4 w-4 shrink-0 text-emerald-400" />
              <div className="min-w-0">
                <p className="truncate font-mono text-[11px] font-medium text-emerald-100">
                  {videoResult.filename}
                </p>
                <p className="text-[11px] text-emerald-200/80">
                  {formatFileSize(videoResult.file_size_bytes)} ·{" "}
                  {videoResult.subtitle_tracks_added} piste(s) sous-titres intégrée(s)
                </p>
              </div>
            </div>
            <Button size="sm" variant="outline" className="h-7 text-xs" asChild>
              <a
                href={subtitlesService.getVideoExportDownloadUrl(
                  projectId,
                  videoResult.filename
                )}
                download={videoResult.filename}
              >
                <Download className="h-3.5 w-3.5" />
                Retélécharger
              </a>
            </Button>
          </div>
        )}

        {/* Pre-export checklist */}
        {loading ? (
          <div className="flex items-center justify-center gap-2 py-8 text-xs text-muted-foreground">
            <Loader2 className="h-4 w-4 animate-spin text-primary" />
            Vérification d&apos;intégrité en cours…
          </div>
        ) : (
          report && (
            <div className="space-y-4">
              <div className="space-y-2">
                <div className="flex items-center justify-between">
                  <span className="text-[11px] font-medium uppercase tracking-wider text-muted-foreground">
                    Contrôles pré-export
                  </span>
                  <Badge
                    variant={
                      report.valid
                        ? "success"
                        : report.can_export
                          ? "warning"
                          : "danger"
                    }
                  >
                    {report.valid
                      ? "Prêt · 0 anomalie"
                      : report.can_export
                        ? `${report.warnings.length} avertissement(s)`
                        : "Export bloqué"}
                  </Badge>
                </div>

                <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                  {report.checks.map((item) => (
                    <div
                      key={item.key}
                      className={cn(
                        "flex items-start gap-2 rounded-md border px-3 py-2 text-xs",
                        item.severity === "ok"
                          ? "border-border bg-background/60"
                          : item.severity === "warning"
                            ? "border-amber-500/25 bg-amber-500/[0.06]"
                            : "border-rose-500/30 bg-rose-500/[0.08]"
                      )}
                    >
                      {item.severity === "ok" ? (
                        <CheckCircle2 className="mt-0.5 h-3.5 w-3.5 shrink-0 text-emerald-400" />
                      ) : item.severity === "warning" ? (
                        <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-amber-400" />
                      ) : (
                        <XCircle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-rose-400" />
                      )}
                      <div className="min-w-0">
                        <p className="font-medium text-foreground">
                          {item.label}
                        </p>
                        <p className="mt-0.5 text-[11px] text-muted-foreground">
                          {item.detail}
                        </p>
                      </div>
                    </div>
                  ))}
                </div>
              </div>

              {/* File preview (shown on subtitle tab) */}
              {exportTab === "subtitle" && report.preview && (
                <div className="space-y-1.5">
                  <div className="flex items-center justify-between text-[11px] text-muted-foreground">
                    <span className="font-mono text-foreground/90">
                      {report.filename}
                    </span>
                    <span className="font-mono">
                      {report.exported_cues} blocs · {report.encoding}
                    </span>
                  </div>
                  <pre className="max-h-44 overflow-auto rounded-md border border-border bg-black/70 p-3 font-mono text-[11px] leading-relaxed text-zinc-200">
                    {report.preview}
                  </pre>
                </div>
              )}
            </div>
          )
        )}

        <DialogFooter className="pt-2">
          <Button
            type="button"
            variant="outline"
            size="sm"
            onClick={() => onOpenChange(false)}
          >
            Fermer
          </Button>
          {exportTab === "subtitle" ? (
            <div className="flex flex-wrap items-center gap-2">
              {isLinkedLibrary && (
                <Button
                  type="button"
                  variant="secondary"
                  size="sm"
                  disabled={loading || savingSibling || !report?.can_export}
                  onClick={handleSaveSiblingSrt}
                  title="Enregistrer directement le .srt à côté du fichier vidéo dans votre dossier Vidéos (idéal pour VLC / MPV / TV 4K HDR)"
                >
                  {savingSibling ? (
                    <Loader2 className="h-3.5 w-3.5 animate-spin" />
                  ) : (
                    <FolderCheck className="h-3.5 w-3.5 text-emerald-400" />
                  )}
                  Enregistrer à côté de la vidéo
                </Button>
              )}
              <Button
                type="button"
                size="sm"
                disabled={loading || downloading || !report?.can_export}
                onClick={handleDownloadSubtitle}
              >
                {downloading ? (
                  <Loader2 className="h-3.5 w-3.5 animate-spin" />
                ) : (
                  <Download className="h-3.5 w-3.5" />
                )}
                Télécharger {format.toUpperCase()}
              </Button>
            </div>
          ) : (
            <Button
              type="button"
              size="sm"
              disabled={
                loading || muxingVideo || !hasServerVideo || !report?.can_export
              }
              onClick={handleExportVideo}
            >
              {muxingVideo ? (
                <>
                  <Loader2 className="h-3.5 w-3.5 animate-spin" />
                  Intégration FFmpeg en cours…
                </>
              ) : (
                <>
                  <Film className="h-3.5 w-3.5" />
                  Générer & Télécharger {videoContainer.toUpperCase()}
                </>
              )}
            </Button>
          )}
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
