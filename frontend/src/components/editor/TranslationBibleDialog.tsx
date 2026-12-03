"use client";

import { useEffect, useState } from "react";
import { BookOpen, Loader2, Save, Sparkles } from "lucide-react";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Textarea } from "@/components/ui/textarea";
import { projectsService } from "@/services/projects.service";
import { subtitlesService } from "@/services/subtitles.service";

interface TranslationBibleDialogProps {
  projectId: string;
  initialBible: string;
  aiProvider: string;
  selectedModel: string;
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onSaved: (bible: string) => void;
}

export function TranslationBibleDialog({
  projectId,
  initialBible,
  aiProvider,
  selectedModel,
  open,
  onOpenChange,
  onSaved,
}: TranslationBibleDialogProps) {
  const [bible, setBible] = useState(initialBible);
  const [generating, setGenerating] = useState(false);
  const [saving, setSaving] = useState(false);
  const [feedback, setFeedback] = useState<{
    tone: "success" | "error";
    text: string;
  } | null>(null);

  useEffect(() => {
    if (open) {
      setBible(initialBible);
      setFeedback(null);
    }
  }, [open, initialBible]);

  const handleGenerate = async () => {
    setGenerating(true);
    setFeedback(null);
    try {
      const res = await subtitlesService.generateBible(projectId, {
        ai_provider: aiProvider,
        model: selectedModel || undefined,
      });
      setBible(res.translation_bible);
      onSaved(res.translation_bible);
      setFeedback({
        tone: "success",
        text: "Bible de traduction (Passe 1) générée et enregistrée. Vous pouvez l'ajuster ci-dessous avant de lancer la traduction.",
      });
    } catch (err) {
      setFeedback({
        tone: "error",
        text:
          err instanceof Error
            ? err.message
            : "Impossible de générer la Bible de traduction.",
      });
    } finally {
      setGenerating(false);
    }
  };

  const handleSave = async () => {
    setSaving(true);
    setFeedback(null);
    try {
      await projectsService.update(projectId, {
        translation_bible: bible.trim(),
      });
      onSaved(bible.trim());
      setFeedback({
        tone: "success",
        text: "Bible & glossaire sauvegardés. Ils seront injectés dans tous les lots de traduction.",
      });
    } catch (err) {
      setFeedback({
        tone: "error",
        text:
          err instanceof Error
            ? err.message
            : "Impossible d'enregistrer la Bible.",
      });
    } finally {
      setSaving(false);
    }
  };

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-w-2xl">
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2">
            <BookOpen className="h-4 w-4 text-primary" />
            Bible de traduction & Glossaire (Passe 1)
          </DialogTitle>
          <DialogDescription>
            L&apos;IA lit tout le script en une passe pour établir le ton, les personnages, les règles de tutoiement/vouvoiement et le glossaire. Ce guide est ensuite injecté dans chaque lot pour une cohérence parfaite sur tout le film.
          </DialogDescription>
        </DialogHeader>

        <div className="space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="font-mono text-[11px] text-muted-foreground">
              Moteur : {aiProvider} · {selectedModel || "modèle par défaut"}
            </span>
            <Button
              type="button"
              variant="secondary"
              size="sm"
              disabled={generating}
              onClick={handleGenerate}
            >
              {generating ? (
                <Loader2 className="h-3.5 w-3.5 animate-spin" />
              ) : (
                <Sparkles className="h-3.5 w-3.5" />
              )}
              {generating
                ? "Analyse intégrale du script…"
                : bible.trim()
                  ? "Régénérer automatiquement (Passe 1)"
                  : "Générer depuis le script (Passe 1)"}
            </Button>
          </div>

          <Textarea
            rows={12}
            value={bible}
            onChange={(e) => setBible(e.target.value)}
            placeholder={
              "Ex.\n1. Contexte & Ton : Série dramatique, Los Angeles 1983, argot de rue naturel.\n2. Personnages & Tu/Vous : Franklin tutoie Jerome et Leon, vouvoie les policiers.\n3. Glossaire : ..."
            }
            className="font-mono text-xs leading-relaxed"
          />

          {feedback && (
            <div
              className={`rounded-md border px-3 py-2 text-xs ${
                feedback.tone === "success"
                  ? "border-emerald-500/25 bg-emerald-500/10 text-emerald-300"
                  : "border-rose-500/30 bg-rose-500/10 text-rose-200"
              }`}
            >
              {feedback.text}
            </div>
          )}
        </div>

        <DialogFooter>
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
            disabled={saving || generating}
            onClick={handleSave}
          >
            {saving ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin" />
            ) : (
              <Save className="h-3.5 w-3.5" />
            )}
            Enregistrer la Bible
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
