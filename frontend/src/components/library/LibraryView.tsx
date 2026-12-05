"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import {
  ArrowLeft,
  CheckCircle2,
  Film,
  Folder,
  FolderPlus,
  HardDrive,
  Loader2,
  RefreshCw,
  Subtitles,
  Zap,
} from "lucide-react";
import { ApiErrorBanner } from "@/components/common/ApiErrorBanner";
import { PageHeader } from "@/components/common/PageHeader";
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
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Skeleton } from "@/components/ui/skeleton";
import { cn } from "@/lib/utils";
import { libraryService } from "@/services/library.service";
import { seriesService } from "@/services/series.service";
import type { LibraryBrowseResponse, LibraryEntry, Series } from "@/types";

function formatBytes(bytes: number): string {
  if (bytes >= 1024 * 1024 * 1024) {
    return `${(bytes / (1024 * 1024 * 1024)).toFixed(2)} Go`;
  }
  return `${Math.max(1, Math.round(bytes / (1024 * 1024)))} Mo`;
}

export function LibraryView() {
  const router = useRouter();
  const [currentPath, setCurrentPath] = useState("");
  const [data, setData] = useState<LibraryBrowseResponse | null>(null);
  const [existingSeries, setExistingSeries] = useState<Series[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [selectedFiles, setSelectedFiles] = useState<string[]>([]);
  const [busyPath, setBusyPath] = useState<string | null>(null);
  const [importingFiles, setImportingFiles] = useState(false);

  // Create new folder in C:\Users\...\Videos
  const [showNewFolder, setShowNewFolder] = useState(false);
  const [newFolderName, setNewFolderName] = useState("");
  const [creatingFolder, setCreatingFolder] = useState(false);

  // Target series name when importing selected files
  const [showImportSelection, setShowImportSelection] = useState(false);
  const [targetSeriesName, setTargetSeriesName] = useState("");
  const [targetSeriesId, setTargetSeriesId] = useState<string>("__new__");

  const browse = useCallback(async (pathToLoad: string) => {
    setLoading(true);
    setError(null);
    setSelectedFiles([]);
    try {
      const res = await libraryService.browse(pathToLoad);
      setData(res);
      setCurrentPath(res.current_path);
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Impossible de lire le dossier Vidéos."
      );
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    browse("");
    seriesService
      .list()
      .then(setExistingSeries)
      .catch(() => {});
  }, [browse]);

  const handleCreateFolder = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newFolderName.trim()) return;
    setCreatingFolder(true);
    setError(null);
    try {
      await libraryService.createFolder(currentPath, newFolderName.trim());
      setShowNewFolder(false);
      setNewFolderName("");
      await browse(currentPath);
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Impossible de créer le dossier."
      );
    } finally {
      setCreatingFolder(false);
    }
  };

  const handleImportFolder = async (entry: LibraryEntry) => {
    setBusyPath(entry.relative_path);
    setError(null);
    try {
      const res = await libraryService.importFolder({
        folder_path: entry.relative_path,
        series_name: entry.name,
        source_language: "en",
        target_language: "fr",
        translation_style: "cinematic",
        translation_register: "casual",
      });
      router.push(`/series/${res.series.id}`);
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Impossible d'importer ce dossier en série."
      );
      setBusyPath(null);
    }
  };

  const handleImportSelectedFiles = async () => {
    if (selectedFiles.length === 0) return;
    setImportingFiles(true);
    setError(null);
    try {
      const res = await libraryService.importFiles({
        file_paths: selectedFiles,
        series_id:
          targetSeriesId !== "__new__" && targetSeriesId !== "__standalone__"
            ? targetSeriesId
            : undefined,
        create_series_name:
          targetSeriesId === "__new__"
            ? targetSeriesName.trim() ||
              (currentPath ? currentPath.split("/").pop() : "Ma série")
            : undefined,
        source_language: "en",
        target_language: "fr",
        translation_style: "cinematic",
        translation_register: "casual",
      });
      setShowImportSelection(false);
      if (res.series) {
        router.push(`/series/${res.series.id}`);
      } else if (res.projects[0]) {
        router.push(`/projects/${res.projects[0].id}`);
      }
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Impossible d'importer les fichiers sélectionnés."
      );
    } finally {
      setImportingFiles(false);
    }
  };

  const toggleFileSelection = (relPath: string) => {
    setSelectedFiles((prev) =>
      prev.includes(relPath)
        ? prev.filter((p) => p !== relPath)
        : [...prev, relPath]
    );
  };

  const folders = data?.entries.filter((e) => e.is_dir) ?? [];
  const videos = data?.entries.filter((e) => !e.is_dir) ?? [];

  return (
    <div className="space-y-5">
      <PageHeader
        title="Bibliothèque Vidéos"
        description="Reliée directement à votre dossier Windows Vidéos : ouvrez et traduisez toute une saison sans jamais dupliquer vos fichiers vidéo."
        actions={
          <div className="flex flex-wrap items-center gap-2">
            <Button
              variant="outline"
              size="sm"
              onClick={() => browse(currentPath)}
              disabled={loading}
            >
              <RefreshCw className={cn("h-3.5 w-3.5", loading && "animate-spin")} />
              Actualiser
            </Button>
            <Button
              variant="outline"
              size="sm"
              onClick={() => setShowNewFolder(true)}
              disabled={!data?.available}
            >
              <FolderPlus className="h-3.5 w-3.5" />
              Nouveau dossier
            </Button>
            {selectedFiles.length > 0 && (
              <Button
                size="sm"
                onClick={() => {
                  setTargetSeriesName(
                    currentPath ? currentPath.split("/").pop() ?? "" : ""
                  );
                  setShowImportSelection(true);
                }}
              >
                <Zap className="h-3.5 w-3.5" />
                Importer ({selectedFiles.length}) sans copier
              </Button>
            )}
          </div>
        }
      />

      {error && <ApiErrorBanner message={error} onRetry={() => browse(currentPath)} />}

      {/* Path & Breadcrumb Bar */}
      <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-border bg-card px-4 py-2.5 text-xs">
        <div className="flex items-center gap-2 min-w-0">
          {data?.parent_path !== null && data?.parent_path !== undefined && (
            <Button
              variant="ghost"
              size="sm"
              className="h-7 px-2 text-xs"
              onClick={() => browse(data.parent_path ?? "")}
            >
              <ArrowLeft className="h-3.5 w-3.5" />
              Retour
            </Button>
          )}
          <HardDrive className="h-4 w-4 shrink-0 text-primary" />
          <span className="truncate font-mono text-foreground">
            {data?.host_display_path ?? "C:\\Users\\Abou ( WORK)\\Videos"}
            {currentPath ? `\\${currentPath.replace(/\//g, "\\")}` : ""}
          </span>
        </div>

        <div className="flex items-center gap-2">
          {currentPath && videos.length > 0 && (
            <Button
              size="sm"
              className="h-7 text-xs"
              disabled={busyPath === currentPath}
              onClick={() =>
                handleImportFolder({
                  name: currentPath.split("/").pop() ?? "Série",
                  relative_path: currentPath,
                  is_dir: true,
                  size_bytes: 0,
                  video_count: videos.length,
                  srt_count: videos.filter((v) => v.has_sibling_srt).length,
                  has_sibling_srt: false,
                  sibling_srt_name: null,
                  already_imported_project_id: null,
                  already_imported_series_id: null,
                })
              }
            >
              {busyPath === currentPath ? (
                <Loader2 className="h-3.5 w-3.5 animate-spin" />
              ) : (
                <Zap className="h-3.5 w-3.5" />
              )}
              Importer ce dossier en Série ({videos.length} vidéos)
            </Button>
          )}
        </div>
      </div>

      {loading ? (
        <div className="space-y-3">
          <Skeleton className="h-20 w-full rounded-lg" />
          <Skeleton className="h-20 w-full rounded-lg" />
        </div>
      ) : !data?.available ? (
        <Card>
          <CardContent className="p-6 text-center text-xs text-muted-foreground">
            Le dossier bibliothèque locale n&apos;est pas encore monté dans Docker. Vérifiez <code>MEDIA_LIBRARY_HOST_PATH</code> dans <code>.env</code> et redémarrez Docker Compose.
          </CardContent>
        </Card>
      ) : (
        <div className="space-y-5">
          {/* Subfolders */}
          {folders.length > 0 && (
            <div className="space-y-2.5">
              <h2 className="text-xs font-semibold uppercase tracking-wider text-muted-foreground">
                Dossiers ({folders.length})
              </h2>
              <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
                {folders.map((folder) => {
                  const isBusy = busyPath === folder.relative_path;
                  return (
                    <Card
                      key={folder.relative_path}
                      className="transition-colors hover:border-primary/40"
                    >
                      <CardContent className="flex items-center justify-between gap-3 p-4">
                        <button
                          type="button"
                          onClick={() => browse(folder.relative_path)}
                          className="flex min-w-0 flex-1 items-center gap-3 text-left"
                        >
                          <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-md border border-border bg-secondary/70 text-primary">
                            <Folder className="h-5 w-5" />
                          </div>
                          <div className="min-w-0">
                            <p className="truncate text-sm font-medium text-foreground hover:text-primary">
                              {folder.name}
                            </p>
                            <p className="mt-0.5 text-[11px] text-muted-foreground">
                              {folder.video_count} vidéo{folder.video_count > 1 ? "s" : ""}
                              {folder.srt_count > 0
                                ? ` · ${folder.srt_count} SRT détecté${folder.srt_count > 1 ? "s" : ""}`
                                : ""}
                            </p>
                          </div>
                        </button>

                        <div className="flex shrink-0 items-center gap-1.5">
                          {folder.already_imported_series_id ? (
                            <Button size="sm" variant="secondary" className="h-8 text-xs" asChild>
                              <Link href={`/series/${folder.already_imported_series_id}`}>
                                <CheckCircle2 className="h-3.5 w-3.5 text-emerald-400" />
                                Ouvrir Série
                              </Link>
                            </Button>
                          ) : folder.video_count > 0 ? (
                            <Button
                              size="sm"
                              className="h-8 text-xs"
                              disabled={isBusy}
                              onClick={() => handleImportFolder(folder)}
                            >
                              {isBusy ? (
                                <Loader2 className="h-3.5 w-3.5 animate-spin" />
                              ) : (
                                <Zap className="h-3.5 w-3.5" />
                              )}
                              Importer en Série
                            </Button>
                          ) : null}
                        </div>
                      </CardContent>
                    </Card>
                  );
                })}
              </div>
            </div>
          )}

          {/* Video Files in current folder */}
          {videos.length > 0 && (
            <div className="space-y-2.5">
              <div className="flex items-center justify-between">
                <h2 className="text-xs font-semibold uppercase tracking-wider text-muted-foreground">
                  Vidéos dans ce dossier ({videos.length})
                </h2>
                <button
                  type="button"
                  className="text-xs text-primary hover:underline"
                  onClick={() =>
                    setSelectedFiles(
                      selectedFiles.length === videos.length
                        ? []
                        : videos.map((v) => v.relative_path)
                    )
                  }
                >
                  {selectedFiles.length === videos.length
                    ? "Tout désélectionner"
                    : "Tout sélectionner"}
                </button>
              </div>
              <Card>
                <CardContent className="divide-y divide-border/70 p-0">
                  {videos.map((vid) => {
                    const checked = selectedFiles.includes(vid.relative_path);
                    return (
                      <div
                        key={vid.relative_path}
                        className={cn(
                          "flex flex-wrap items-center justify-between gap-3 px-4 py-3 text-xs transition-colors hover:bg-accent/25",
                          checked && "bg-primary/10"
                        )}
                      >
                        <label className="flex min-w-0 flex-1 cursor-pointer items-center gap-3">
                          <input
                            type="checkbox"
                            checked={checked}
                            onChange={() => toggleFileSelection(vid.relative_path)}
                            className="h-4 w-4 rounded border-border accent-primary"
                          />
                          <Film className="h-4 w-4 shrink-0 text-indigo-400" />
                          <div className="min-w-0">
                            <p className="truncate font-medium text-foreground">
                              {vid.name}
                            </p>
                            <div className="mt-0.5 flex flex-wrap items-center gap-2 text-[11px] text-muted-foreground">
                              <span className="font-mono">
                                {formatBytes(vid.size_bytes)}
                              </span>
                              {vid.has_sibling_srt && (
                                <span className="inline-flex items-center gap-1 text-emerald-400">
                                  <Subtitles className="h-3 w-3" />
                                  SRT associé prêt
                                </span>
                              )}
                            </div>
                          </div>
                        </label>

                        {vid.already_imported_project_id && (
                          <Button
                            size="sm"
                            variant="outline"
                            className="h-7 text-[11px]"
                            asChild
                          >
                            <Link href={`/projects/${vid.already_imported_project_id}`}>
                              <CheckCircle2 className="h-3 w-3 text-emerald-400" />
                              Déjà importé
                            </Link>
                          </Button>
                        )}
                      </div>
                    );
                  })}
                </CardContent>
              </Card>
            </div>
          )}

          {folders.length === 0 && videos.length === 0 && (
            <Card>
              <CardContent className="p-8 text-center text-xs text-muted-foreground">
                Ce dossier ne contient aucune vidéo (.mp4, .mkv, .mov, .webm).
              </CardContent>
            </Card>
          )}
        </div>
      )}

      {/* Create Subfolder in Windows Videos */}
      <Dialog open={showNewFolder} onOpenChange={setShowNewFolder}>
        <DialogContent className="max-w-md">
          <DialogHeader>
            <DialogTitle>Créer un dossier dans Vidéos</DialogTitle>
            <DialogDescription>
              Crée un vrai dossier dans votre répertoire Windows relié.
            </DialogDescription>
          </DialogHeader>
          <form onSubmit={handleCreateFolder} className="space-y-4">
            <div className="space-y-1.5">
              <Label htmlFor="lib-folder-name">Nom du dossier</Label>
              <Input
                id="lib-folder-name"
                value={newFolderName}
                onChange={(e) => setNewFolderName(e.target.value)}
                placeholder="ex. Snowfall Saison 2"
                required
              />
            </div>
            <DialogFooter>
              <Button
                type="button"
                variant="outline"
                onClick={() => setShowNewFolder(false)}
              >
                Annuler
              </Button>
              <Button type="submit" disabled={creatingFolder || !newFolderName.trim()}>
                {creatingFolder && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
                Créer
              </Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>

      {/* Import selected files modal */}
      <Dialog open={showImportSelection} onOpenChange={setShowImportSelection}>
        <DialogContent className="max-w-md">
          <DialogHeader>
            <DialogTitle>
              Importer {selectedFiles.length} vidéo(s) sans copie
            </DialogTitle>
            <DialogDescription>
              Choisissez la série/dossier cible pour regrouper ces épisodes et partager la même Bible.
            </DialogDescription>
          </DialogHeader>
          <div className="space-y-3">
            <div className="space-y-1.5">
              <Label>Destination</Label>
              <select
                value={targetSeriesId}
                onChange={(e) => setTargetSeriesId(e.target.value)}
                className="h-9 w-full rounded-md border border-border bg-background px-3 text-xs text-foreground"
              >
                <option value="__new__">+ Créer une nouvelle série</option>
                <option value="__standalone__">Projets individuels (hors série)</option>
                {existingSeries.map((s) => (
                  <option key={s.id} value={s.id}>
                    Ajouter à : {s.name}
                  </option>
                ))}
              </select>
            </div>
            {targetSeriesId === "__new__" && (
              <div className="space-y-1.5">
                <Label>Nom de la nouvelle série</Label>
                <Input
                  value={targetSeriesName}
                  onChange={(e) => setTargetSeriesName(e.target.value)}
                  placeholder="ex. Snowfall — Saison 1"
                />
              </div>
            )}
          </div>
          <DialogFooter>
            <Button
              type="button"
              variant="outline"
              onClick={() => setShowImportSelection(false)}
            >
              Annuler
            </Button>
            <Button
              type="button"
              disabled={importingFiles}
              onClick={handleImportSelectedFiles}
            >
              {importingFiles ? (
                <Loader2 className="h-3.5 w-3.5 animate-spin" />
              ) : (
                <Zap className="h-3.5 w-3.5" />
              )}
              Importer maintenant
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
}
