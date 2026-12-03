"use client";

import { useCallback, useEffect, useState } from "react";
import { History, RefreshCw, Trash2 } from "lucide-react";
import { ApiErrorBanner } from "@/components/common/ApiErrorBanner";
import { EmptyState } from "@/components/common/EmptyState";
import { PageHeader } from "@/components/common/PageHeader";
import { JobStatusBadge } from "@/components/common/StatusBadge";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { formatRelativeDate } from "@/lib/utils";
import { jobsService } from "@/services/jobs.service";
import type { JobStatus, JobType, ProcessingJob } from "@/types";

const JOB_TYPE_LABELS: Record<JobType, string> = {
  srt_parse: "Analyse SRT",
  audio_extract: "Extraction audio FFmpeg",
  transcription: "Transcription Whisper",
  translation: "Traduction IA par lots",
  export: "Export SRT / VTT",
};

const STATUS_FILTERS: { label: string; value: JobStatus | "all" }[] = [
  { label: "Toutes", value: "all" },
  { label: "En file", value: "queued" },
  { label: "En cours", value: "running" },
  { label: "Terminées", value: "completed" },
  { label: "En échec", value: "failed" },
];

export function HistoryView() {
  const [jobs, setJobs] = useState<ProcessingJob[]>([]);
  const [statusFilter, setStatusFilter] = useState<JobStatus | "all">("all");
  const [loading, setLoading] = useState(true);
  const [clearing, setClearing] = useState(false);
  const [deletingJobId, setDeletingJobId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const loadJobs = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await jobsService.list({ status: statusFilter });
      setJobs(data);
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Impossible de charger l'historique des traitements."
      );
    } finally {
      setLoading(false);
    }
  }, [statusFilter]);

  useEffect(() => {
    loadJobs();
  }, [loadJobs]);

  const handleDeleteJob = async (jobId: string) => {
    setDeletingJobId(jobId);
    setError(null);
    try {
      await jobsService.remove(jobId);
      setJobs((prev) => prev.filter((item) => item.id !== jobId));
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Impossible de supprimer cette tâche."
      );
    } finally {
      setDeletingJobId(null);
    }
  };

  const handleClearFinished = async () => {
    setClearing(true);
    setError(null);
    try {
      await jobsService.clearFinished();
      await loadJobs();
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Impossible de vider l'historique."
      );
    } finally {
      setClearing(false);
    }
  };

  const hasFinishedJobs = jobs.some(
    (j) => j.status !== "queued" && j.status !== "running"
  );

  return (
    <div className="space-y-6">
      <PageHeader
        title="Historique des traitements"
        description="Journal temps réel des tâches asynchrones Celery (analyse SRT, traduction et exports)."
        actions={
          <>
            {hasFinishedJobs && (
              <Button
                variant="outline"
                size="sm"
                disabled={clearing}
                onClick={handleClearFinished}
              >
                <Trash2 className="h-3.5 w-3.5" />
                {clearing ? "Nettoyage…" : "Vider l'historique"}
              </Button>
            )}
            <Button variant="outline" size="sm" onClick={loadJobs}>
              <RefreshCw className="h-3.5 w-3.5" />
              Actualiser
            </Button>
          </>
        }
      />

      {error && <ApiErrorBanner message={error} onRetry={loadJobs} />}

      <div className="flex flex-wrap items-center gap-1.5">
        {STATUS_FILTERS.map((filter) => {
          const active = statusFilter === filter.value;
          return (
            <button
              key={filter.value}
              type="button"
              onClick={() => setStatusFilter(filter.value)}
              className={`rounded-md border px-3 py-1.5 text-xs font-medium transition-colors ${
                active
                  ? "border-primary/40 bg-primary/15 text-foreground"
                  : "border-border bg-card text-muted-foreground hover:bg-accent hover:text-foreground"
              }`}
            >
              {filter.label}
            </button>
          );
        })}
      </div>

      <Card>
        <CardContent className="p-0">
          {loading ? (
            <div className="space-y-2 p-5">
              <Skeleton className="h-12 w-full" />
              <Skeleton className="h-12 w-full" />
            </div>
          ) : jobs.length > 0 ? (
            <div className="overflow-x-auto">
              <table className="w-full text-left">
                <thead>
                  <tr className="border-b border-border bg-secondary/30 text-[11px] font-medium uppercase tracking-wider text-muted-foreground">
                    <th className="py-2.5 pl-4 pr-3">Projet</th>
                    <th className="px-3 py-2.5">Opération</th>
                    <th className="px-3 py-2.5">Progression</th>
                    <th className="px-3 py-2.5">Statut</th>
                    <th className="px-3 py-2.5">Créée le</th>
                    <th className="py-2.5 pl-3 pr-4 text-right">Actions</th>
                  </tr>
                </thead>
                <tbody>
                  {jobs.map((job) => (
                    <tr
                      key={job.id}
                      className="border-b border-border/70 last:border-b-0 hover:bg-accent/35"
                    >
                      <td className="py-3.5 pl-4 pr-3 text-sm font-medium text-foreground">
                        {job.project_name ?? job.project_id}
                      </td>
                      <td className="px-3 py-3.5 text-xs text-muted-foreground">
                        {JOB_TYPE_LABELS[job.job_type] ?? job.job_type}
                      </td>
                      <td className="px-3 py-3.5">
                        <div className="flex items-center gap-2">
                          <div className="h-1.5 w-24 overflow-hidden rounded-full bg-secondary">
                            <div
                              className="h-full bg-primary transition-all"
                              style={{ width: `${job.progress}%` }}
                            />
                          </div>
                          <span className="font-mono text-[11px] text-muted-foreground">
                            {job.progress}%
                          </span>
                        </div>
                      </td>
                      <td className="px-3 py-3.5">
                        <JobStatusBadge status={job.status} />
                      </td>
                      <td className="px-3 py-3.5 font-mono text-xs text-muted-foreground">
                        {formatRelativeDate(job.created_at)}
                      </td>
                      <td className="py-3.5 pl-3 pr-4 text-right">
                        <Button
                          type="button"
                          variant="ghost"
                          size="icon"
                          className="h-8 w-8 text-muted-foreground hover:text-rose-400"
                          disabled={
                            deletingJobId === job.id ||
                            job.status === "queued" ||
                            job.status === "running"
                          }
                          onClick={() => handleDeleteJob(job.id)}
                          title="Supprimer cette entrée"
                          aria-label="Supprimer cette tâche"
                        >
                          <Trash2 className="h-3.5 w-3.5" />
                        </Button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <div className="p-5">
              <EmptyState
                icon={<History className="h-5 w-5" />}
                title="Aucune tâche exécutée"
                description="Les tâches de traitement asynchrone (extraction FFmpeg, transcription Whisper et traduction par lots) apparaîtront ici dès leur lancement."
              />
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
