"use client";

import Link from "next/link";
import {
  ArrowRight,
  ArrowUpRight,
  Cpu,
  Edit3,
  FileText,
  Film,
  Play,
  Trash2,
} from "lucide-react";
import { ProjectStatusBadge } from "@/components/common/StatusBadge";
import { Button } from "@/components/ui/button";
import { formatRelativeDate, getLanguageLabel } from "@/lib/utils";
import type { Project } from "@/types";

const PROVIDER_LABELS: Record<string, string> = {
  gemini: "Google Gemini",
  openai: "OpenAI",
  anthropic: "Anthropic Claude",
};

interface ProjectRowProps {
  project: Project;
  onEdit?: (project: Project) => void;
  onDelete?: (project: Project) => void;
  deletingId?: string | null;
}

export function ProjectRow({
  project,
  onEdit,
  onDelete,
  deletingId,
}: ProjectRowProps) {
  const isVideo = project.source_type === "video";
  const isDeleting = deletingId === project.id;

  return (
    <tr className="group border-b border-border/70 transition-colors hover:bg-accent/35 last:border-b-0">
      <td className="py-3.5 pl-4 pr-3">
        <Link
          href={`/projects/${project.id}`}
          className="flex items-center gap-3 group/link"
        >
          <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-md border border-border bg-secondary/80 text-muted-foreground transition-colors group-hover/link:border-primary/40 group-hover/link:text-primary">
            {isVideo ? (
              <Film className="h-4 w-4 text-indigo-400" />
            ) : (
              <FileText className="h-4 w-4 text-zinc-300" />
            )}
          </div>
          <div className="min-w-0">
            <div className="flex items-center gap-2">
              <p className="truncate text-sm font-medium text-foreground group-hover/link:text-primary transition-colors">
                {project.name}
              </p>
              {project.subtitle_count > 0 && (
                <span className="shrink-0 rounded border border-border bg-secondary/70 px-1.5 py-0.5 font-mono text-[10px] text-muted-foreground">
                  {project.subtitle_count} lignes
                </span>
              )}
            </div>
            <p className="truncate font-mono text-[11px] text-muted-foreground">
              {project.source_file}
            </p>
          </div>
        </Link>
      </td>

      <td className="px-3 py-3.5 whitespace-nowrap">
        <div className="inline-flex items-center gap-1.5 rounded-md border border-border bg-secondary/60 px-2 py-1 text-xs text-foreground/90">
          <span>{getLanguageLabel(project.source_language)}</span>
          <ArrowRight className="h-3 w-3 text-muted-foreground" />
          <span>{getLanguageLabel(project.target_language)}</span>
        </div>
      </td>

      <td className="px-3 py-3.5 whitespace-nowrap">
        <span className="inline-flex items-center gap-1.5 text-xs text-muted-foreground">
          <Cpu className="h-3.5 w-3.5 text-zinc-400" />
          {PROVIDER_LABELS[project.ai_provider] ?? project.ai_provider}
        </span>
      </td>

      <td className="px-3 py-3.5 whitespace-nowrap">
        <ProjectStatusBadge status={project.status} />
      </td>

      <td className="px-3 py-3.5 whitespace-nowrap font-mono text-xs text-muted-foreground">
        {formatRelativeDate(project.updated_at)}
      </td>

      <td className="py-3.5 pl-3 pr-4 text-right whitespace-nowrap">
        <div className="inline-flex items-center gap-1">
          {isVideo && (
            <Button
              variant="secondary"
              size="sm"
              className="h-8 px-2.5 text-xs"
              asChild
            >
              <Link href={`/projects/${project.id}?view=cinema`}>
                <Play className="h-3.5 w-3.5 fill-current" />
                Regarder
              </Link>
            </Button>
          )}
          <Button variant="ghost" size="sm" className="h-8 px-2.5 text-xs" asChild>
            <Link href={`/projects/${project.id}`}>
              Ouvrir
              <ArrowUpRight className="h-3.5 w-3.5" />
            </Link>
          </Button>
          {onEdit && (
            <Button
              variant="ghost"
              size="icon"
              className="h-8 w-8 text-muted-foreground hover:text-foreground"
              onClick={() => onEdit(project)}
              title="Modifier le projet"
              aria-label={`Modifier ${project.name}`}
            >
              <Edit3 className="h-3.5 w-3.5" />
            </Button>
          )}
          {onDelete && (
            <Button
              variant="ghost"
              size="icon"
              className="h-8 w-8 text-muted-foreground hover:text-rose-400"
              disabled={isDeleting}
              onClick={() => onDelete(project)}
              title="Supprimer le projet"
              aria-label={`Supprimer ${project.name}`}
            >
              <Trash2 className="h-3.5 w-3.5" />
            </Button>
          )}
        </div>
      </td>
    </tr>
  );
}
