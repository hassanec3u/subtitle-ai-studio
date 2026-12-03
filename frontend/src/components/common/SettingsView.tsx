"use client";

import { useCallback, useEffect, useState } from "react";
import { CheckCircle2, RotateCcw, Save } from "lucide-react";
import { ApiErrorBanner } from "@/components/common/ApiErrorBanner";
import { PageHeader } from "@/components/common/PageHeader";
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
import { Skeleton } from "@/components/ui/skeleton";
import { Textarea } from "@/components/ui/textarea";
import { formatRelativeDate } from "@/lib/utils";
import { settingsService } from "@/services/settings.service";
import type {
  AppSettings,
  TranslationRegister,
  TranslationStyle,
} from "@/types";

export function SettingsView() {
  const [settings, setSettings] = useState<AppSettings | null>(null);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [resetting, setResetting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [savedNotice, setSavedNotice] = useState<string | null>(null);

  const loadSettings = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await settingsService.get();
      setSettings(data);
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Impossible de charger les paramètres."
      );
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadSettings();
  }, [loadSettings]);

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!settings) return;
    setSaving(true);
    setError(null);
    setSavedNotice(null);
    try {
      const updated = await settingsService.update({
        default_source_language: settings.default_source_language,
        default_target_language: settings.default_target_language,
        default_ai_provider: settings.default_ai_provider,
        default_translation_style: settings.default_translation_style,
        default_translation_register: settings.default_translation_register,
        system_prompt: settings.system_prompt,
        max_chars_per_line: settings.max_chars_per_line,
        batch_size: settings.batch_size,
        autosave_interval_seconds: settings.autosave_interval_seconds,
      });
      setSettings(updated);
      setSavedNotice("Paramètres sauvegardés en base de données.");
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Impossible de sauvegarder les paramètres."
      );
    } finally {
      setSaving(false);
    }
  };

  const handleResetPrompt = async () => {
    setResetting(true);
    setError(null);
    setSavedNotice(null);
    try {
      const updated = await settingsService.resetPrompt();
      setSettings(updated);
      setSavedNotice("Le prompt système par défaut a été restauré.");
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Impossible de réinitialiser le prompt système."
      );
    } finally {
      setResetting(false);
    }
  };

  return (
    <div className="space-y-6">
      <PageHeader
        title="Paramètres du studio"
        description="Définissez les préférences de traduction par défaut, le prompt système audiovisuel et les contraintes de sous-titrage."
      />

      {error && <ApiErrorBanner message={error} onRetry={loadSettings} />}

      {savedNotice && (
        <div className="flex items-center gap-2 rounded-lg border border-emerald-500/25 bg-emerald-500/10 px-4 py-2.5 text-xs text-emerald-300">
          <CheckCircle2 className="h-4 w-4 shrink-0" />
          <span>{savedNotice}</span>
        </div>
      )}

      {loading || !settings ? (
        <div className="space-y-4">
          <Skeleton className="h-56 w-full rounded-lg" />
          <Skeleton className="h-64 w-full rounded-lg" />
        </div>
      ) : (
        <form onSubmit={handleSave} className="space-y-6">
          {/* Defaults card */}
          <Card>
            <CardHeader className="border-b border-border pb-4">
              <CardTitle>Préférences de traduction par défaut</CardTitle>
              <CardDescription>
                Ces valeurs pré-remplissent automatiquement l&apos;écran de création de projet.
              </CardDescription>
            </CardHeader>
            <CardContent className="grid grid-cols-1 gap-4 pt-5 sm:grid-cols-2 lg:grid-cols-3">
              <div className="space-y-1.5">
                <Label>Langue source par défaut</Label>
                <Select
                  value={settings.default_source_language}
                  onValueChange={(value) =>
                    setSettings({ ...settings, default_source_language: value })
                  }
                >
                  <SelectTrigger>
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="en">Anglais (en)</SelectItem>
                    <SelectItem value="fr">Français (fr)</SelectItem>
                    <SelectItem value="es">Espagnol (es)</SelectItem>
                    <SelectItem value="de">Allemand (de)</SelectItem>
                    <SelectItem value="ja">Japonais (ja)</SelectItem>
                  </SelectContent>
                </Select>
              </div>

              <div className="space-y-1.5">
                <Label>Langue cible par défaut</Label>
                <Select
                  value={settings.default_target_language}
                  onValueChange={(value) =>
                    setSettings({ ...settings, default_target_language: value })
                  }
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

              <div className="space-y-1.5">
                <Label>Moteur IA par défaut</Label>
                <Select
                  value={settings.default_ai_provider}
                  onValueChange={(value) =>
                    setSettings({ ...settings, default_ai_provider: value })
                  }
                >
                  <SelectTrigger>
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="gemini">Google Gemini</SelectItem>
                    <SelectItem value="openai">OpenAI</SelectItem>
                    <SelectItem value="anthropic">Anthropic Claude</SelectItem>
                  </SelectContent>
                </Select>
              </div>

              <div className="space-y-1.5">
                <Label>Style de traduction</Label>
                <Select
                  value={settings.default_translation_style}
                  onValueChange={(value) =>
                    setSettings({
                      ...settings,
                      default_translation_style: value as TranslationStyle,
                    })
                  }
                >
                  <SelectTrigger>
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="natural">Traduction naturelle</SelectItem>
                    <SelectItem value="faithful">Traduction fidèle</SelectItem>
                    <SelectItem value="cinematic">
                      Adaptation cinématographique
                    </SelectItem>
                  </SelectContent>
                </Select>
              </div>

              <div className="space-y-1.5">
                <Label>Registre de langage</Label>
                <Select
                  value={settings.default_translation_register}
                  onValueChange={(value) =>
                    setSettings({
                      ...settings,
                      default_translation_register: value as TranslationRegister,
                    })
                  }
                >
                  <SelectTrigger>
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="casual">Registre familier</SelectItem>
                    <SelectItem value="neutral">Registre neutre</SelectItem>
                    <SelectItem value="formal">Registre formel</SelectItem>
                  </SelectContent>
                </Select>
              </div>
            </CardContent>
          </Card>

          {/* System Prompt card */}
          <Card>
            <CardHeader className="flex flex-col gap-3 border-b border-border pb-4 sm:flex-row sm:items-center sm:justify-between">
              <div className="space-y-1">
                <CardTitle>Prompt système de traduction audiovisuelle</CardTitle>
                <CardDescription>
                  Instructions envoyées au moteur IA lors de la traduction contextuelle par lots (Phase 3).
                </CardDescription>
              </div>
              <Button
                type="button"
                variant="outline"
                size="sm"
                disabled={resetting}
                onClick={handleResetPrompt}
              >
                <RotateCcw className="h-3.5 w-3.5" />
                {resetting ? "Restauration…" : "Réinitialiser"}
              </Button>
            </CardHeader>
            <CardContent className="pt-5">
              <Textarea
                rows={10}
                value={settings.system_prompt}
                onChange={(e) =>
                  setSettings({ ...settings, system_prompt: e.target.value })
                }
                className="font-mono text-xs leading-relaxed"
              />
            </CardContent>
          </Card>

          {/* Technical subtitle constraints */}
          <Card>
            <CardHeader className="border-b border-border pb-4">
              <CardTitle>Contraintes techniques & éditeur</CardTitle>
              <CardDescription>
                Paramètres de découpage par lots, lisibilité des sous-titres et sauvegarde automatique.
              </CardDescription>
            </CardHeader>
            <CardContent className="grid grid-cols-1 gap-4 pt-5 sm:grid-cols-3">
              <div className="space-y-1.5">
                <Label htmlFor="max-chars">Caractères max par ligne</Label>
                <Input
                  id="max-chars"
                  type="number"
                  min={20}
                  max={120}
                  value={settings.max_chars_per_line}
                  onChange={(e) =>
                    setSettings({
                      ...settings,
                      max_chars_per_line: Number(e.target.value) || 42,
                    })
                  }
                  className="font-mono"
                />
                <p className="text-[11px] text-muted-foreground">
                  Standard audiovisuel recommandé : 42 caractères.
                </p>
              </div>

              <div className="space-y-1.5">
                <Label htmlFor="batch-size">Taille des lots IA (lignes)</Label>
                <Input
                  id="batch-size"
                  type="number"
                  min={5}
                  max={100}
                  value={settings.batch_size}
                  onChange={(e) =>
                    setSettings({
                      ...settings,
                      batch_size: Number(e.target.value) || 20,
                    })
                  }
                  className="font-mono"
                />
                <p className="text-[11px] text-muted-foreground">
                  Nombre de sous-titres envoyés par requête contextuelle.
                </p>
              </div>

              <div className="space-y-1.5">
                <Label htmlFor="autosave">Sauvegarde auto (secondes)</Label>
                <Input
                  id="autosave"
                  type="number"
                  min={3}
                  max={300}
                  value={settings.autosave_interval_seconds}
                  onChange={(e) =>
                    setSettings({
                      ...settings,
                      autosave_interval_seconds: Number(e.target.value) || 10,
                    })
                  }
                  className="font-mono"
                />
                <p className="text-[11px] text-muted-foreground">
                  Fréquence d&apos;enregistrement dans l&apos;éditeur bilingue.
                </p>
              </div>
            </CardContent>
          </Card>

          <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
            <p className="font-mono text-xs text-muted-foreground">
              Dernière mise à jour : {formatRelativeDate(settings.updated_at)}
            </p>
            <Button type="submit" disabled={saving}>
              <Save className="h-4 w-4" />
              {saving ? "Sauvegarde…" : "Enregistrer les paramètres"}
            </Button>
          </div>
        </form>
      )}
    </div>
  );
}
