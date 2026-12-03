"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import {
  AlertTriangle,
  CheckCircle2,
  FileText,
  Film,
  Languages,
  Sparkles,
  Subtitles,
  X,
} from "lucide-react";
import { ApiErrorBanner } from "@/components/common/ApiErrorBanner";
import { PageHeader } from "@/components/common/PageHeader";
import { FileDropzone } from "@/components/uploader/FileDropzone";
import { inspectSrtContent } from "@/components/uploader/srt-inspector";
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
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { formatFileSize, getLanguageLabel } from "@/lib/utils";
import { providersService } from "@/services/providers.service";
import { settingsService } from "@/services/settings.service";
import { subtitlesService } from "@/services/subtitles.service";
import { videoService } from "@/services/video.service";
import type {
  AIProvider,
  LocalSrtInspection,
  ProjectSourceType,
  TranslationRegister,
  TranslationStyle,
} from "@/types";

const ACCEPTED_VIDEO_EXTS = [".mp4", ".mkv", ".mov", ".webm"];
const MAX_SRT_BYTES = 10 * 1024 * 1024;
const MAX_VIDEO_BYTES = 2048 * 1024 * 1024;

const VIDEO_PIPELINE_STEPS = [
  {
    step: "01",
    title: "Analyse du conteneur (FFprobe)",
    desc: "Détection automatique des pistes de sous-titres texte intégrées (SRT, ASS, VTT, mov_text).",
    icon: Film,
  },
  {
    step: "02",
    title: "Extraction SRT locale (FFmpeg)",
    desc: "Extraction gratuite et instantanée de la piste de sous-titres en SRT sans appel API externe.",
    icon: Subtitles,
  },
  {
    step: "03",
    title: "Ajout manuel d'un SRT si absent",
    desc: "Si la vidéo ne contient aucune piste texte, elle reste ouverte dans l'éditeur pour y déposer un .srt manuellement.",
    icon: FileText,
  },
  {
    step: "04",
    title: "Traduction IA & éditeur synchronisé",
    desc: "Ouverture directe dans le studio bilingue avec la vidéo synchronisée prête à être traduite en français.",
    icon: Sparkles,
  },
];

export function NewProjectView() {
  const router = useRouter();
  const [mode, setMode] = useState<ProjectSourceType>("srt");
  const [providers, setProviders] = useState<AIProvider[]>([]);

  // Form state
  const [projectName, setProjectName] = useState("");
  const [sourceLanguage, setSourceLanguage] = useState("en");
  const [targetLanguage, setTargetLanguage] = useState("fr");
  const [aiProvider, setAiProvider] = useState("gemini");
  const [translationStyle, setTranslationStyle] =
    useState<TranslationStyle>("natural");
  const [translationRegister, setTranslationRegister] =
    useState<TranslationRegister>("neutral");

  // Local inspection state
  const [selectedSrtFile, setSelectedSrtFile] = useState<File | null>(null);
  const [srtInspection, setSrtInspection] = useState<LocalSrtInspection | null>(
    null
  );
  const [selectedVideoFile, setSelectedVideoFile] = useState<File | null>(null);
  const [optionalVideoSrtFile, setOptionalVideoSrtFile] = useState<File | null>(
    null
  );
  const [selectedVideo, setSelectedVideo] = useState<{
    name: string;
    size: number;
    ext: string;
  } | null>(null);
  const [uploadProgress, setUploadProgress] = useState<number | null>(null);
  const [fileError, setFileError] = useState<string | null>(null);

  // Submission state
  const [submitting, setSubmitting] = useState(false);
  const [apiError, setApiError] = useState<string | null>(null);

  useEffect(() => {
    let mounted = true;
    Promise.all([
      providersService.list().catch(() => []),
      settingsService.get().catch(() => null),
    ]).then(([providerList, studioSettings]) => {
      if (!mounted) return;
      setProviders(providerList);
      if (studioSettings) {
        setSourceLanguage(studioSettings.default_source_language);
        setTargetLanguage(studioSettings.default_target_language);
        setAiProvider(studioSettings.default_ai_provider);
        setTranslationStyle(studioSettings.default_translation_style);
        setTranslationRegister(studioSettings.default_translation_register);
      }
    });
    return () => {
      mounted = false;
    };
  }, []);

  const handleSrtSelected = async (file: File) => {
    setFileError(null);
    if (!file.name.toLowerCase().endsWith(".srt")) {
      setFileError("Seuls les fichiers au format .srt sont acceptés dans ce mode.");
      return;
    }
    if (file.size > MAX_SRT_BYTES) {
      setFileError("Le fichier SRT dépasse la limite maximale de 10 Mo.");
      return;
    }

    const content = await file.text();
    const inspection = inspectSrtContent(file.name, file.size, content);
    setSelectedSrtFile(file);
    setSrtInspection(inspection);
    setSourceLanguage(inspection.detectedLanguage);
    if (!projectName.trim()) {
      setProjectName(file.name.replace(/\.srt$/i, ""));
    }
  };

  const handleVideoSelected = (file: File) => {
    setFileError(null);
    const lower = file.name.toLowerCase();
    const ext = ACCEPTED_VIDEO_EXTS.find((candidate) => lower.endsWith(candidate));
    if (!ext) {
      setFileError("Format vidéo non supporté. Formats acceptés : MP4, MKV, MOV, WebM.");
      return;
    }
    if (file.size > MAX_VIDEO_BYTES) {
      setFileError("La vidéo dépasse la limite maximale configurée de 2 Go.");
      return;
    }

    setSelectedVideoFile(file);
    setSelectedVideo({
      name: file.name,
      size: file.size,
      ext: ext.replace(".", "").toUpperCase(),
    });
    if (!projectName.trim()) {
      setProjectName(file.name.replace(/\.[^/.]+$/, ""));
    }
  };

  const selectedSourceFile =
    mode === "srt" ? srtInspection?.fileName : selectedVideo?.name;

  const canCreateDraft = Boolean(
    projectName.trim() &&
      selectedSourceFile &&
      ((mode === "video" && selectedVideoFile) ||
        (mode === "srt" &&
          selectedSrtFile &&
          srtInspection &&
          srtInspection.totalCues > 0))
  );

  const handleCreateProject = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!canCreateDraft || !selectedSourceFile) return;

    setSubmitting(true);
    setApiError(null);
    setUploadProgress(null);
    try {
      if (mode === "srt" && selectedSrtFile) {
        const imported = await subtitlesService.importSrt({
          file: selectedSrtFile,
          name: projectName.trim(),
          source_language: sourceLanguage,
          target_language: targetLanguage,
          ai_provider: aiProvider,
          translation_style: translationStyle,
          translation_register: translationRegister,
        });
        router.push(`/projects/${imported.project.id}`);
      } else if (mode === "video" && selectedVideoFile) {
        setUploadProgress(0);
        const imported = await videoService.importVideo(
          {
            file: selectedVideoFile,
            srt_file: optionalVideoSrtFile,
            name: projectName.trim(),
            source_language: sourceLanguage,
            target_language: targetLanguage,
            ai_provider: aiProvider,
            translation_style: translationStyle,
            translation_register: translationRegister,
          },
          (pct) => setUploadProgress(pct)
        );
        router.push(`/projects/${imported.project.id}`);
      }
    } catch (err) {
      setApiError(
        err instanceof Error
          ? err.message
          : "Impossible d'importer le projet."
      );
    } finally {
      setSubmitting(false);
      setUploadProgress(null);
    }
  };

  return (
    <div className="space-y-6">
      <PageHeader
        title="Nouveau projet"
        description="Importez un fichier de sous-titres SRT existant ou préparez un projet à partir d'une vidéo."
      />

      {apiError && <ApiErrorBanner message={apiError} />}

      <form
        onSubmit={handleCreateProject}
        className="grid grid-cols-1 gap-6 xl:grid-cols-12"
      >
        {/* Left column: Upload & preview */}
        <div className="space-y-5 xl:col-span-7">
          <Card>
            <CardHeader className="border-b border-border pb-4">
              <CardTitle>Source du projet</CardTitle>
              <CardDescription>
                Choisissez votre point de départ : fichier SRT seul, ou vidéo avec extraction SRT intégrée / fichier SRT manuel associé.
              </CardDescription>
            </CardHeader>
            <CardContent className="pt-5">
              <Tabs
                value={mode}
                onValueChange={(value) => {
                  setMode(value as ProjectSourceType);
                  setFileError(null);
                }}
              >
                <TabsList className="grid w-full grid-cols-2">
                  <TabsTrigger value="srt">
                    <FileText className="h-3.5 w-3.5" />
                    Importation SRT
                  </TabsTrigger>
                  <TabsTrigger value="video">
                    <Film className="h-3.5 w-3.5" />
                    Importation vidéo
                  </TabsTrigger>
                </TabsList>

                {fileError && (
                  <div className="mt-4 flex items-center gap-2 rounded-md border border-rose-500/30 bg-rose-500/10 px-3 py-2 text-xs text-rose-300">
                    <AlertTriangle className="h-4 w-4 shrink-0" />
                    <span>{fileError}</span>
                  </div>
                )}

                {/* MODE 1: SRT */}
                <TabsContent value="srt" className="space-y-4">
                  <FileDropzone
                    accept=".srt"
                    title="Glissez-déposez un fichier SRT ici"
                    subtitle="ou cliquez pour sélectionner un fichier depuis votre ordinateur"
                    helper="Format accepté : .srt · UTF-8 · Taille max : 10 Mo"
                    icon={<FileText className="h-5 w-5" />}
                    onFileSelected={handleSrtSelected}
                  />

                  {srtInspection && (
                    <div className="space-y-4 rounded-lg border border-border bg-background/60 p-4">
                      <div className="flex items-start justify-between gap-3">
                        <div className="space-y-1">
                          <div className="flex items-center gap-2">
                            <CheckCircle2 className="h-4 w-4 text-emerald-400" />
                            <span className="font-mono text-xs font-medium text-foreground">
                              {srtInspection.fileName}
                            </span>
                            <span className="text-[11px] text-muted-foreground">
                              ({formatFileSize(srtInspection.fileSize)})
                            </span>
                          </div>
                          <div className="flex flex-wrap items-center gap-2 pt-1">
                            <Badge variant="default">
                              {srtInspection.totalCues} sous-titres détectés
                            </Badge>
                            <Badge variant="secondary">
                              <Languages className="h-3 w-3" />
                              Langue détectée :{" "}
                              {getLanguageLabel(srtInspection.detectedLanguage)}
                            </Badge>
                            <Badge
                              variant={
                                srtInspection.invalidTimings === 0
                                  ? "success"
                                  : "warning"
                              }
                            >
                              {srtInspection.invalidTimings === 0
                                ? "Timestamps valides"
                                : `${srtInspection.invalidTimings} anomalie(s) timing`}
                            </Badge>
                          </div>
                        </div>

                        <Button
                          type="button"
                          variant="ghost"
                          size="icon"
                          className="h-7 w-7"
                          onClick={() => {
                            setSelectedSrtFile(null);
                            setSrtInspection(null);
                          }}
                          aria-label="Retirer le fichier"
                        >
                          <X className="h-3.5 w-3.5" />
                        </Button>
                      </div>

                      {srtInspection.errors.length > 0 && (
                        <div className="rounded-md border border-amber-500/25 bg-amber-500/10 p-3 text-xs text-amber-200">
                          {srtInspection.errors.map((err, i) => (
                            <p key={i}>{err}</p>
                          ))}
                        </div>
                      )}

                      {srtInspection.previewCues.length > 0 && (
                        <div className="space-y-2">
                          <p className="text-[11px] font-medium uppercase tracking-wider text-muted-foreground">
                            Aperçu des premières lignes
                          </p>
                          <div className="overflow-x-auto rounded-md border border-border">
                            <table className="w-full text-left text-xs">
                              <thead>
                                <tr className="border-b border-border bg-secondary/40 text-[10px] uppercase tracking-wider text-muted-foreground">
                                  <th className="px-2.5 py-2">#</th>
                                  <th className="px-2.5 py-2">Timing</th>
                                  <th className="px-2.5 py-2">Texte source</th>
                                </tr>
                              </thead>
                              <tbody>
                                {srtInspection.previewCues.map((cue) => (
                                  <tr
                                    key={cue.sequence}
                                    className="border-b border-border/60 last:border-b-0"
                                  >
                                    <td className="px-2.5 py-2 font-mono text-muted-foreground">
                                      {cue.sequence}
                                    </td>
                                    <td className="px-2.5 py-2 font-mono text-[11px] whitespace-nowrap text-zinc-300">
                                      {cue.startTime} → {cue.endTime}
                                    </td>
                                    <td className="px-2.5 py-2 text-foreground/90">
                                      {cue.text}
                                    </td>
                                  </tr>
                                ))}
                              </tbody>
                            </table>
                          </div>
                        </div>
                      )}
                    </div>
                  )}
                </TabsContent>

                {/* MODE 2: VIDEO */}
                <TabsContent value="video" className="space-y-4">
                  <FileDropzone
                    accept=".mp4,.mkv,.mov,.webm,video/mp4,video/webm,video/quicktime"
                    title="Glissez-déposez un fichier vidéo ici"
                    subtitle="ou sélectionnez une vidéo depuis votre poste de travail"
                    helper="Formats acceptés : MP4, MKV, MOV, WebM · Taille max : 2 Go"
                    icon={<Film className="h-5 w-5" />}
                    onFileSelected={handleVideoSelected}
                  />

                  {selectedVideo && (
                    <div className="space-y-3">
                      <div className="flex items-center justify-between rounded-lg border border-border bg-background/60 px-4 py-3">
                        <div className="flex items-center gap-3">
                          <Film className="h-4 w-4 text-indigo-400" />
                          <div>
                            <p className="font-mono text-xs font-medium text-foreground">
                              {selectedVideo.name}
                            </p>
                            <p className="text-[11px] text-muted-foreground">
                              Conteneur {selectedVideo.ext} ·{" "}
                              {formatFileSize(selectedVideo.size)}
                            </p>
                          </div>
                        </div>
                        <Button
                          type="button"
                          variant="ghost"
                          size="icon"
                          className="h-7 w-7"
                          onClick={() => {
                            setSelectedVideoFile(null);
                            setSelectedVideo(null);
                            setOptionalVideoSrtFile(null);
                          }}
                          aria-label="Retirer la vidéo"
                        >
                          <X className="h-3.5 w-3.5" />
                        </Button>
                      </div>

                      {/* Optional manual SRT attachment alongside video */}
                      <div className="flex flex-col gap-2 rounded-lg border border-dashed border-border bg-card/50 px-4 py-3 sm:flex-row sm:items-center sm:justify-between">
                        <div className="space-y-0.5">
                          <p className="text-xs font-medium text-foreground">
                            Fichier .srt manuel (optionnel)
                          </p>
                          <p className="text-[11px] text-muted-foreground">
                            {optionalVideoSrtFile
                              ? `${optionalVideoSrtFile.name} (${formatFileSize(optionalVideoSrtFile.size)})`
                              : "Laissez vide pour extraire la piste intégrée, ou joignez votre .srt directement."}
                          </p>
                        </div>
                        <div className="flex items-center gap-1.5">
                          <label className="inline-flex h-8 cursor-pointer items-center gap-1.5 rounded-md border border-border bg-secondary px-3 text-xs font-medium text-foreground hover:bg-accent">
                            <FileText className="h-3.5 w-3.5" />
                            {optionalVideoSrtFile ? "Changer .srt" : "Joindre un .srt"}
                            <input
                              type="file"
                              accept=".srt"
                              className="hidden"
                              onChange={(e) => {
                                const f = e.target.files?.[0];
                                if (f) {
                                  if (!f.name.toLowerCase().endsWith(".srt")) {
                                    setFileError("Seuls les fichiers .srt sont acceptés.");
                                  } else {
                                    setFileError(null);
                                    setOptionalVideoSrtFile(f);
                                  }
                                }
                                e.target.value = "";
                              }}
                            />
                          </label>
                          {optionalVideoSrtFile && (
                            <Button
                              type="button"
                              variant="ghost"
                              size="icon"
                              className="h-8 w-8"
                              onClick={() => setOptionalVideoSrtFile(null)}
                              aria-label="Retirer le SRT manuel"
                            >
                              <X className="h-3.5 w-3.5" />
                            </Button>
                          )}
                        </div>
                      </div>
                    </div>
                  )}

                  {/* Extraction steps info */}
                  <div className="space-y-2.5 rounded-lg border border-border bg-background/40 p-4">
                    <p className="text-[11px] font-medium uppercase tracking-wider text-muted-foreground">
                      Extraction automatique des sous-titres intégrés (100 % local · 0 €)
                    </p>
                    <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2">
                      {VIDEO_PIPELINE_STEPS.map((item) => {
                        const Icon = item.icon;
                        return (
                          <div
                            key={item.step}
                            className="flex items-start gap-2.5 rounded-md border border-border/80 bg-card/70 p-3"
                          >
                            <div className="flex h-7 w-7 shrink-0 items-center justify-center rounded border border-border bg-secondary/70 text-muted-foreground">
                              <Icon className="h-3.5 w-3.5" />
                            </div>
                            <div>
                              <p className="text-xs font-medium text-foreground">
                                <span className="mr-1 font-mono text-[10px] text-primary">
                                  {item.step}
                                </span>
                                {item.title}
                              </p>
                              <p className="mt-0.5 text-[11px] leading-relaxed text-muted-foreground">
                                {item.desc}
                              </p>
                            </div>
                          </div>
                        );
                      })}
                    </div>
                  </div>

                  {uploadProgress !== null && (
                    <div className="space-y-1.5 rounded-lg border border-primary/30 bg-primary/[0.07] p-3.5">
                      <div className="flex items-center justify-between text-xs">
                        <span className="font-medium text-foreground">
                          {uploadProgress < 100
                            ? "Envoi de la vidéo vers le serveur…"
                            : "Extraction de la piste SRT via FFmpeg…"}
                        </span>
                        <span className="font-mono text-primary">
                          {uploadProgress}%
                        </span>
                      </div>
                      <div className="h-2 w-full overflow-hidden rounded-full bg-secondary">
                        <div
                          className="h-full bg-primary transition-all duration-150"
                          style={{ width: `${uploadProgress}%` }}
                        />
                      </div>
                    </div>
                  )}
                </TabsContent>
              </Tabs>
            </CardContent>
          </Card>
        </div>

        {/* Right column: Project parameters */}
        <div className="space-y-5 xl:col-span-5">
          <Card>
            <CardHeader className="border-b border-border pb-4">
              <CardTitle>Paramètres du projet</CardTitle>
              <CardDescription>
                Définissez les métadonnées, langues et directives de traduction IA.
              </CardDescription>
            </CardHeader>
            <CardContent className="space-y-4 pt-5">
              <div className="space-y-1.5">
                <Label htmlFor="project-name">Nom du projet</Label>
                <Input
                  id="project-name"
                  value={projectName}
                  onChange={(e) => setProjectName(e.target.value)}
                  placeholder="Ex. Documentaire - Épisode 01"
                  required
                />
              </div>

              <div className="grid grid-cols-2 gap-3">
                <div className="space-y-1.5">
                  <Label>Langue source</Label>
                  <Select
                    value={sourceLanguage}
                    onValueChange={setSourceLanguage}
                  >
                    <SelectTrigger>
                      <SelectValue />
                    </SelectTrigger>
                    <SelectContent>
                      <SelectItem value="en">Anglais (en)</SelectItem>
                      <SelectItem value="fr">Français (fr)</SelectItem>
                      <SelectItem value="es">Espagnol (es)</SelectItem>
                      <SelectItem value="de">Allemand (de)</SelectItem>
                      <SelectItem value="it">Italien (it)</SelectItem>
                      <SelectItem value="ja">Japonais (ja)</SelectItem>
                    </SelectContent>
                  </Select>
                </div>

                <div className="space-y-1.5">
                  <Label>Langue cible</Label>
                  <Select
                    value={targetLanguage}
                    onValueChange={setTargetLanguage}
                  >
                    <SelectTrigger>
                      <SelectValue />
                    </SelectTrigger>
                    <SelectContent>
                      <SelectItem value="fr">Français (fr)</SelectItem>
                      <SelectItem value="en">Anglais (en)</SelectItem>
                      <SelectItem value="es">Espagnol (es)</SelectItem>
                      <SelectItem value="de">Allemand (de)</SelectItem>
                    </SelectContent>
                  </Select>
                </div>
              </div>

              <div className="space-y-1.5">
                <Label>Moteur IA assigné</Label>
                <Select value={aiProvider} onValueChange={setAiProvider}>
                  <SelectTrigger>
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    {(providers.length > 0
                      ? providers
                      : [
                          {
                            provider_name: "gemini",
                            display_name: "Google Gemini",
                            active: false,
                          },
                          {
                            provider_name: "openai",
                            display_name: "OpenAI",
                            active: false,
                          },
                          {
                            provider_name: "anthropic",
                            display_name: "Anthropic Claude",
                            active: false,
                          },
                        ]
                    ).map((provider) => (
                      <SelectItem
                        key={provider.provider_name}
                        value={provider.provider_name}
                      >
                        {provider.display_name}{" "}
                        {provider.active ? "· Actif" : "· Non activé"}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </div>

              <div className="grid grid-cols-2 gap-3">
                <div className="space-y-1.5">
                  <Label>Style de traduction</Label>
                  <Select
                    value={translationStyle}
                    onValueChange={(v) =>
                      setTranslationStyle(v as TranslationStyle)
                    }
                  >
                    <SelectTrigger>
                      <SelectValue />
                    </SelectTrigger>
                    <SelectContent>
                      <SelectItem value="natural">Naturelle</SelectItem>
                      <SelectItem value="faithful">Fidèle</SelectItem>
                      <SelectItem value="cinematic">
                        Cinématographique
                      </SelectItem>
                    </SelectContent>
                  </Select>
                </div>

                <div className="space-y-1.5">
                  <Label>Registre de langage</Label>
                  <Select
                    value={translationRegister}
                    onValueChange={(v) =>
                      setTranslationRegister(v as TranslationRegister)
                    }
                  >
                    <SelectTrigger>
                      <SelectValue />
                    </SelectTrigger>
                    <SelectContent>
                      <SelectItem value="casual">Familier</SelectItem>
                      <SelectItem value="neutral">Neutre</SelectItem>
                      <SelectItem value="formal">Formel</SelectItem>
                    </SelectContent>
                  </Select>
                </div>
              </div>

              <div className="border-t border-border pt-4">
                <Button
                  type="submit"
                  className="w-full"
                  disabled={!canCreateDraft || submitting}
                >
                  {submitting
                    ? mode === "srt"
                      ? "Importation et analyse SRT…"
                      : uploadProgress !== null && uploadProgress < 100
                        ? `Envoi vidéo (${uploadProgress}%)…`
                        : "Extraction du SRT via FFmpeg…"
                    : mode === "srt"
                      ? "Importer le fichier SRT et ouvrir le projet"
                      : optionalVideoSrtFile
                        ? "Importer la vidéo + SRT manuel"
                        : "Importer la vidéo et extraire le SRT"}
                </Button>
                {!selectedSourceFile && (
                  <p className="mt-2 text-center text-[11px] text-muted-foreground">
                    Sélectionnez un fichier{" "}
                    {mode === "srt" ? ".srt" : "vidéo"} à gauche pour activer la création.
                  </p>
                )}
              </div>
            </CardContent>
          </Card>
        </div>
      </form>
    </div>
  );
}
