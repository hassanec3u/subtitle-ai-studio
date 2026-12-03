import { Badge } from "@/components/ui/badge";
import type { JobStatus, ProjectStatus } from "@/types";

const PROJECT_STATUS_MAP: Record<
  ProjectStatus,
  { label: string; variant: "secondary" | "info" | "success" | "danger"; dot: string }
> = {
  pending: { label: "En attente", variant: "secondary", dot: "bg-zinc-400" },
  processing: {
    label: "En cours",
    variant: "info",
    dot: "bg-sky-400 animate-pulse",
  },
  completed: { label: "Terminé", variant: "success", dot: "bg-emerald-400" },
  error: { label: "Erreur", variant: "danger", dot: "bg-rose-400" },
};

const JOB_STATUS_MAP: Record<
  JobStatus,
  { label: string; variant: "secondary" | "info" | "success" | "danger" | "warning"; dot: string }
> = {
  queued: { label: "En file", variant: "secondary", dot: "bg-zinc-400" },
  running: { label: "Exécution", variant: "info", dot: "bg-sky-400 animate-pulse" },
  completed: { label: "Terminé", variant: "success", dot: "bg-emerald-400" },
  failed: { label: "Échec", variant: "danger", dot: "bg-rose-400" },
  cancelled: { label: "Annulé", variant: "warning", dot: "bg-amber-400" },
};

export function ProjectStatusBadge({ status }: { status: ProjectStatus }) {
  const cfg = PROJECT_STATUS_MAP[status] ?? PROJECT_STATUS_MAP.pending;
  return (
    <Badge variant={cfg.variant}>
      <span className={`h-1.5 w-1.5 rounded-full ${cfg.dot}`} />
      {cfg.label}
    </Badge>
  );
}

export function JobStatusBadge({ status }: { status: JobStatus }) {
  const cfg = JOB_STATUS_MAP[status] ?? JOB_STATUS_MAP.queued;
  return (
    <Badge variant={cfg.variant}>
      <span className={`h-1.5 w-1.5 rounded-full ${cfg.dot}`} />
      {cfg.label}
    </Badge>
  );
}
