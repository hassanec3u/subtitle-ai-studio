"use client";

import { useCallback, useEffect, useState } from "react";
import {
  AlertTriangle,
  CheckCircle2,
  Download,
  FileCode2,
  Loader2,
  XCircle,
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
import type { ExportCheckReport, ExportFormat, ExportTrack } from "@/types";

interface ExportDialogProps {
  projectId: string;
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onBeforeExport?: () => Promise<void>;
}

export function ExportDialog({
  projectId,
  open,
  onOpenChange,
  onBeforeExport,
}: ExportDialogProps) {
  const [format, setFormat] = useState<ExportFormat>("srt");
  const [track, setTrack] = useState<ExportTrack>("translated");
  const [fallbackToOriginal, setFallbackToOriginal] = useState(true);
  const [report, setReport] = useState<ExportCheckReport | null>(null);
  const [loading, setLoading] = useState(false);
  const [downloading, setDownloading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const runCheck = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      if (onBeforeExport) {
        await onBeforeExport();
      }
      const data = await subtitlesService.checkExport(projectId, {
        format,
        track,
        fallback_to_original: fallbackToOriginal,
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
  }, [projectId, format, track, fallbackToOriginal, onBeforeExport]);

  useEffect(() => {
    if (open) {
      runCheck();
    }
  }, [open, runCheck]);

  const handleDownload = async () => {
    if (!report?.can_export) return;
    setDownloading(true);
    setError(null);
    try {
      const url = subtitlesService.getExportDownloadUrl(projectId, {
        format,
        track,
        fallback_to_original: fallbackToOriginal,
      });
      const response = await fetch(url);
      if (!response.ok) {
        throw new Error(`Erreur serveur (${response.status}) lors du téléchargement.`);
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

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-h-[90vh] overflow-y-auto">
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2">
            <FileCode2 className="h-4 w-4 text-primary" />
            Exporter les sous-titres
          </DialogTitle>
          <DialogDescription>
            Vérification automatique de la structure, des timings, de l&apos;ordre chronologique et de l&apos;encodage UTF-8 avant téléchargement.
          </DialogDescription>
        </DialogHeader>

        {/* Export options */}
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

        {track === "translated" && (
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

        {error && (
          <div className="rounded-md border border-rose-500/30 bg-rose-500/10 px-3 py-2 text-xs text-rose-200">
            {error}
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

              {/* File preview */}
              {report.preview && (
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
          <Button
            type="button"
            size="sm"
            disabled={loading || downloading || !report?.can_export}
            onClick={handleDownload}
          >
            {downloading ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin" />
            ) : (
              <Download className="h-3.5 w-3.5" />
            )}
            Télécharger {format.toUpperCase()}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
