"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import {
  ArrowRight,
  BookOpen,
  Film,
  FolderOpen,
  HardDrive,
  Loader2,
  Plus,
  Search,
  Trash2,
} from "lucide-react";
import { ApiErrorBanner } from "@/components/common/ApiErrorBanner";
import { EmptyState } from "@/components/common/EmptyState";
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
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import { Textarea } from "@/components/ui/textarea";
import { getLanguageLabel } from "@/lib/utils";
import { seriesService } from "@/services/series.service";
import type { Series, TranslationRegister, TranslationStyle } from "@/types";

export function SeriesListView() {
  const router = useRouter();
  const [seriesList, setSeriesList] = useState<Series[]>([]);
  const [search, setSearch] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  // Create series dialog
  const [showCreate, setShowCreate] = useState(false);
  const [newName, setNewName] = useState("");
  const [newDesc, setNewDesc] = useState("");
  const [sourceLang, setSourceLang] = useState("en");
  const [targetLang, setTargetLang] = useState("fr");
  const [style, setStyle] = useState<TranslationStyle>("cinematic");
  const [register, setRegister] = useState<TranslationRegister>("casual");
  const [creating, setCreating] = useState(false);

  const loadSeries = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await seriesService.list(search);
      setSeriesList(data);
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Impossible de charger les séries."
      );
    } finally {
      setLoading(false);
    }
  }, [search]);

  useEffect(() => {
    const timer = setTimeout(loadSeries, 150);
    return () => clearTimeout(timer);
  }, [loadSeries]);

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newName.trim()) return;
    setCreating(true);
    setError(null);
    try {
      const created = await seriesService.create({
        name: newName.trim(),
        description: newDesc.trim(),
        source_language: sourceLang,
        target_language: targetLang,
        translation_style: style,
        translation_register: register,
      });
      setShowCreate(false);
      setNewName("");
      setNewDesc("");
      router.push(`/series/${created.id}`);
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Impossible de créer cette série."
      );
    } finally {
      setCreating(false);
    }
  };

  const handleDelete = async (series: Series) => {
    const confirmed = window.confirm(
      `Supprimer la série « ${series.name} » ? Les épisodes déjà importés resteront accessibles dans Mes projets.`
    );
    if (!confirmed) return;
    try {
      await seriesService.delete(series.id, false);
      setSeriesList((prev) => prev.filter((s) => s.id !== series.id));
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Impossible de supprimer la série."
      );
    }
  };

  return (
    <div className="space-y-6">
      <PageHeader
        title="Séries & Dossiers"
        description="Regroupez vos épisodes dans une série avec une Bible & Glossaire partagés, déposez toute une saison et traduisez à la carte ou en lot."
        actions={
          <div className="flex flex-wrap items-center gap-2">
            <Button variant="outline" size="sm" asChild>
              <Link href="/library">
                <HardDrive className="h-3.5 w-3.5" />
                Importer depuis Vidéos
              </Link>
            </Button>
            <Button size="sm" onClick={() => setShowCreate(true)}>
              <Plus className="h-3.5 w-3.5" />
              Nouvelle série / dossier
            </Button>
          </div>
        }
      />

      {error && <ApiErrorBanner message={error} onRetry={loadSeries} />}

      <div className="relative max-w-md">
        <Search className="pointer-events-none absolute left-3 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-muted-foreground" />
        <Input
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          placeholder="Rechercher une série ou un dossier…"
          className="pl-8"
        />
      </div>

      {loading ? (
        <div className="grid grid-cols-1 gap-4 md:grid-cols-2 xl:grid-cols-3">
          {Array.from({ length: 3 }).map((_, idx) => (
            <Skeleton key={idx} className="h-44 rounded-lg" />
          ))}
        </div>
      ) : seriesList.length === 0 ? (
        <Card>
          <CardContent className="p-6">
            <EmptyState
              icon={<FolderOpen className="h-5 w-5" />}
              title="Aucune série ou dossier créé"
              description="Créez une série pour y glisser plusieurs épisodes avec une Bible partagée, ou importez directement un dossier depuis votre Bibliothèque Vidéos sans copier les fichiers."
              action={
                <div className="flex flex-wrap items-center justify-center gap-2">
                  <Button size="sm" variant="outline" asChild>
                    <Link href="/library">
                      <HardDrive className="h-3.5 w-3.5" />
                      Ouvrir ma Bibliothèque Vidéos
                    </Link>
                  </Button>
                  <Button size="sm" onClick={() => setShowCreate(true)}>
                    <Plus className="h-3.5 w-3.5" />
                    Créer une série
                  </Button>
                </div>
              }
            />
          </CardContent>
        </Card>
      ) : (
        <div className="grid grid-cols-1 gap-4 md:grid-cols-2 xl:grid-cols-3">
          {seriesList.map((series) => {
            const pct =
              series.total_cues > 0
                ? Math.round((series.translated_cues / series.total_cues) * 100)
                : 0;
            return (
              <Card
                key={series.id}
                className="group flex flex-col justify-between transition-colors hover:border-primary/40"
              >
                <CardContent className="p-5 space-y-4">
                  <div className="flex items-start justify-between gap-2">
                    <Link href={`/series/${series.id}`} className="min-w-0 flex-1">
                      <div className="flex items-center gap-2">
                        <FolderOpen className="h-4 w-4 shrink-0 text-primary" />
                        <h3 className="truncate text-sm font-semibold text-foreground group-hover:text-primary transition-colors">
                          {series.name}
                        </h3>
                      </div>
                      {series.description && (
                        <p className="mt-1 line-clamp-2 text-xs text-muted-foreground">
                          {series.description}
                        </p>
                      )}
                    </Link>
                    <Button
                      variant="ghost"
                      size="icon"
                      className="h-7 w-7 shrink-0 text-muted-foreground hover:text-rose-400"
                      onClick={() => handleDelete(series)}
                      title="Supprimer cette série"
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                    </Button>
                  </div>

                  <div className="flex flex-wrap items-center gap-1.5 text-[11px]">
                    <span className="inline-flex items-center gap-1 rounded border border-border bg-secondary/60 px-2 py-0.5 text-muted-foreground">
                      <Film className="h-3 w-3 text-indigo-400" />
                      {series.episode_count} épisode{series.episode_count > 1 ? "s" : ""}
                    </span>
                    <span className="inline-flex items-center gap-1 rounded border border-border bg-secondary/60 px-2 py-0.5 text-muted-foreground">
                      {getLanguageLabel(series.source_language)}
                      <ArrowRight className="h-2.5 w-2.5" />
                      {getLanguageLabel(series.target_language)}
                    </span>
                    {series.translation_bible ? (
                      <span className="inline-flex items-center gap-1 rounded border border-emerald-500/30 bg-emerald-500/10 px-2 py-0.5 text-emerald-300">
                        <BookOpen className="h-3 w-3" />
                        Bible partagée
                      </span>
                    ) : (
                      <span className="inline-flex items-center gap-1 rounded border border-border bg-secondary/40 px-2 py-0.5 text-muted-foreground">
                        <BookOpen className="h-3 w-3" />
                        Sans Bible
                      </span>
                    )}
                  </div>

                  <div className="space-y-1.5">
                    <div className="flex items-center justify-between text-[11px] text-muted-foreground">
                      <span>
                        {series.completed_episodes}/{series.episode_count} épisodes terminés
                      </span>
                      <span className="font-mono text-foreground">{pct}%</span>
                    </div>
                    <div className="h-1.5 w-full overflow-hidden rounded-full bg-secondary">
                      <div
                        className="h-full rounded-full bg-primary transition-all"
                        style={{ width: `${pct}%` }}
                      />
                    </div>
                  </div>

                  <Button size="sm" variant="secondary" className="w-full" asChild>
                    <Link href={`/series/${series.id}`}>
                      Ouvrir la série
                      <ArrowRight className="h-3.5 w-3.5" />
                    </Link>
                  </Button>
                </CardContent>
              </Card>
            );
          })}
        </div>
      )}

      {/* Create Series Modal */}
      <Dialog open={showCreate} onOpenChange={setShowCreate}>
        <DialogContent className="max-w-lg">
          <DialogHeader>
            <DialogTitle>Nouvelle série / dossier</DialogTitle>
            <DialogDescription>
              Centralisez plusieurs épisodes dans un même dossier avec une Bible & Glossaire partagés.
            </DialogDescription>
          </DialogHeader>
          <form onSubmit={handleCreate} className="space-y-4">
            <div className="space-y-1.5">
              <Label htmlFor="series-name">Nom de la série ou du dossier</Label>
              <Input
                id="series-name"
                value={newName}
                onChange={(e) => setNewName(e.target.value)}
                placeholder="ex. Snowfall — Saison 1"
                required
              />
            </div>

            <div className="space-y-1.5">
              <Label htmlFor="series-desc">Description (optionnel)</Label>
              <Textarea
                id="series-desc"
                value={newDesc}
                onChange={(e) => setNewDesc(e.target.value)}
                placeholder="Notes générales, saison, contexte…"
                rows={2}
              />
            </div>

            <div className="grid grid-cols-2 gap-3">
              <div className="space-y-1.5">
                <Label>Langue source</Label>
                <Select value={sourceLang} onValueChange={setSourceLang}>
                  <SelectTrigger className="h-9 text-xs">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="en">Anglais (en)</SelectItem>
                    <SelectItem value="es">Espagnol (es)</SelectItem>
                    <SelectItem value="de">Allemand (de)</SelectItem>
                    <SelectItem value="ja">Japonais (ja)</SelectItem>
                  </SelectContent>
                </Select>
              </div>
              <div className="space-y-1.5">
                <Label>Langue cible</Label>
                <Select value={targetLang} onValueChange={setTargetLang}>
                  <SelectTrigger className="h-9 text-xs">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="fr">Français (fr)</SelectItem>
                    <SelectItem value="en">Anglais (en)</SelectItem>
                    <SelectItem value="es">Espagnol (es)</SelectItem>
                  </SelectContent>
                </Select>
              </div>
            </div>

            <div className="grid grid-cols-2 gap-3">
              <div className="space-y-1.5">
                <Label>Style de traduction</Label>
                <Select
                  value={style}
                  onValueChange={(v) => setStyle(v as TranslationStyle)}
                >
                  <SelectTrigger className="h-9 text-xs">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="cinematic">Cinématographique</SelectItem>
                    <SelectItem value="natural">Naturelle</SelectItem>
                    <SelectItem value="faithful">Fidèle</SelectItem>
                  </SelectContent>
                </Select>
              </div>
              <div className="space-y-1.5">
                <Label>Registre</Label>
                <Select
                  value={register}
                  onValueChange={(v) => setRegister(v as TranslationRegister)}
                >
                  <SelectTrigger className="h-9 text-xs">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="casual">Familier</SelectItem>
                    <SelectItem value="neutral">Neutre</SelectItem>
                    <SelectItem value="formal">Soutenu</SelectItem>
                  </SelectContent>
                </Select>
              </div>
            </div>

            <DialogFooter>
              <Button
                type="button"
                variant="outline"
                onClick={() => setShowCreate(false)}
              >
                Annuler
              </Button>
              <Button type="submit" disabled={creating || !newName.trim()}>
                {creating && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
                Créer et ouvrir
              </Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>
    </div>
  );
}
