"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import {
  Activity,
  ArrowUpRight,
  CheckCircle2,
  Cpu,
  FileCheck2,
  FolderKanban,
  Plus,
} from "lucide-react";
import { ApiErrorBanner } from "@/components/common/ApiErrorBanner";
import { EmptyState } from "@/components/common/EmptyState";
import { PageHeader } from "@/components/common/PageHeader";
import {
  DeleteProjectDialog,
  EditProjectDialog,
} from "@/components/dashboard/ProjectActionDialogs";
import { ProjectRow } from "@/components/dashboard/ProjectRow";
import { StatCard } from "@/components/dashboard/StatCard";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { dashboardService } from "@/services/dashboard.service";
import type { DashboardSummary, Project } from "@/types";

export function DashboardView() {
  const [summary, setSummary] = useState<DashboardSummary | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [editingProject, setEditingProject] = useState<Project | null>(null);
  const [deletingProject, setDeletingProject] = useState<Project | null>(null);

  const loadSummary = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await dashboardService.getSummary();
      setSummary(data);
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Impossible de charger le tableau de bord."
      );
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadSummary();
  }, [loadSummary]);

  return (
    <div className="space-y-6">
      <PageHeader
        title="Tableau de bord"
        description="Vue d'ensemble de vos projets de sous-titrage, traductions en cours et moteurs IA configurés."
        actions={
          <>
            <Button variant="outline" size="sm" asChild>
              <Link href="/providers">
                <Cpu className="h-3.5 w-3.5" />
                Moteurs IA
              </Link>
            </Button>
            <Button size="sm" asChild>
              <Link href="/projects/new">
                <Plus className="h-3.5 w-3.5" />
                Nouveau projet
              </Link>
            </Button>
          </>
        }
      />

      {error && <ApiErrorBanner message={error} onRetry={loadSummary} />}

      {/* Stats Grid */}
      <section className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
        {loading ? (
          Array.from({ length: 4 }).map((_, idx) => (
            <Skeleton key={idx} className="h-[104px] rounded-lg" />
          ))
        ) : (
          <>
            <StatCard
              label="Projets totaux"
              value={summary?.stats.total_projects ?? 0}
              helper={`${summary?.stats.pending_projects ?? 0} en attente`}
              icon={<FolderKanban className="h-4 w-4" />}
            />
            <StatCard
              label="Fichiers traduits"
              value={summary?.stats.translated_files ?? 0}
              helper="Exports prêts"
              icon={<FileCheck2 className="h-4 w-4 text-emerald-400" />}
            />
            <StatCard
              label="Projets en cours"
              value={summary?.stats.processing_projects ?? 0}
              helper={
                summary?.stats.error_projects
                  ? `${summary.stats.error_projects} en erreur`
                  : "Aucune erreur"
              }
              icon={<Activity className="h-4 w-4 text-sky-400" />}
            />
            <StatCard
              label="Projets terminés"
              value={summary?.stats.completed_projects ?? 0}
              helper={`${summary?.stats.configured_providers ?? 0}/3 moteurs actifs`}
              icon={<CheckCircle2 className="h-4 w-4 text-indigo-400" />}
            />
          </>
        )}
      </section>

      {/* Recent Projects */}
      <Card>
        <CardHeader className="flex flex-row items-center justify-between space-y-0 border-b border-border py-4">
          <div className="space-y-0.5">
            <CardTitle>Projets récents</CardTitle>
            <p className="text-xs text-muted-foreground">
              Derniers projets créés ou modifiés dans votre espace de travail.
            </p>
          </div>
          <Button variant="ghost" size="sm" asChild>
            <Link href="/projects">
              Voir tout
              <ArrowUpRight className="h-3.5 w-3.5" />
            </Link>
          </Button>
        </CardHeader>

        <CardContent className="p-0">
          {loading ? (
            <div className="space-y-2 p-5">
              <Skeleton className="h-12 w-full" />
              <Skeleton className="h-12 w-full" />
              <Skeleton className="h-12 w-full" />
            </div>
          ) : summary && summary.recent_projects.length > 0 ? (
            <div className="overflow-x-auto">
              <table className="w-full text-left">
                <thead>
                  <tr className="border-b border-border bg-secondary/30 text-[11px] font-medium uppercase tracking-wider text-muted-foreground">
                    <th className="py-2.5 pl-4 pr-3">Projet & source</th>
                    <th className="px-3 py-2.5">Langues</th>
                    <th className="px-3 py-2.5">Moteur IA</th>
                    <th className="px-3 py-2.5">Statut</th>
                    <th className="px-3 py-2.5">Dernière modification</th>
                    <th className="py-2.5 pl-3 pr-4 text-right">Actions</th>
                  </tr>
                </thead>
                <tbody>
                  {summary.recent_projects.map((project) => (
                    <ProjectRow
                      key={project.id}
                      project={project}
                      onEdit={setEditingProject}
                      onDelete={setDeletingProject}
                    />
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <div className="p-5">
              <EmptyState
                icon={<FolderKanban className="h-5 w-5" />}
                title="Aucun projet enregistré"
                description="Créez votre premier projet SRT ou vidéo pour démarrer la préparation de vos sous-titres, ou configurez vos clés API dans Moteurs IA."
                action={
                  <>
                    <Button size="sm" asChild>
                      <Link href="/projects/new">
                        <Plus className="h-3.5 w-3.5" />
                        Créer un projet
                      </Link>
                    </Button>
                    <Button variant="outline" size="sm" asChild>
                      <Link href="/providers">Configurer un moteur IA</Link>
                    </Button>
                  </>
                }
              />
            </div>
          )}
        </CardContent>
      </Card>

      <EditProjectDialog
        project={editingProject}
        open={Boolean(editingProject)}
        onOpenChange={(open) => {
          if (!open) setEditingProject(null);
        }}
        onUpdated={() => loadSummary()}
      />

      <DeleteProjectDialog
        project={deletingProject}
        open={Boolean(deletingProject)}
        onOpenChange={(open) => {
          if (!open) setDeletingProject(null);
        }}
        onDeleted={() => loadSummary()}
      />
    </div>
  );
}
