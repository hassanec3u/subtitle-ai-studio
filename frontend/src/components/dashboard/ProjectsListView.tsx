"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { FolderKanban, Plus, Search } from "lucide-react";
import { ApiErrorBanner } from "@/components/common/ApiErrorBanner";
import { EmptyState } from "@/components/common/EmptyState";
import { PageHeader } from "@/components/common/PageHeader";
import {
  DeleteProjectDialog,
  EditProjectDialog,
} from "@/components/dashboard/ProjectActionDialogs";
import { ProjectRow } from "@/components/dashboard/ProjectRow";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { projectsService } from "@/services/projects.service";
import type { Project, ProjectStatus } from "@/types";

const STATUS_FILTERS: { label: string; value: ProjectStatus | "all" }[] = [
  { label: "Tous", value: "all" },
  { label: "En attente", value: "pending" },
  { label: "En cours", value: "processing" },
  { label: "Terminés", value: "completed" },
  { label: "En erreur", value: "error" },
];

export function ProjectsListView() {
  const [projects, setProjects] = useState<Project[]>([]);
  const [statusFilter, setStatusFilter] = useState<ProjectStatus | "all">("all");
  const [search, setSearch] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [editingProject, setEditingProject] = useState<Project | null>(null);
  const [deletingProject, setDeletingProject] = useState<Project | null>(null);

  const loadProjects = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await projectsService.list({
        status: statusFilter,
        search,
      });
      setProjects(data);
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Impossible de récupérer les projets."
      );
    } finally {
      setLoading(false);
    }
  }, [statusFilter, search]);

  useEffect(() => {
    const timer = setTimeout(() => {
      loadProjects();
    }, 150);
    return () => clearTimeout(timer);
  }, [loadProjects]);

  return (
    <div className="space-y-6">
      <PageHeader
        title="Mes projets"
        description="Retrouvez, filtrez et gérez tous vos projets de sous-titrage SRT et vidéo."
        actions={
          <Button size="sm" asChild>
            <Link href="/projects/new">
              <Plus className="h-3.5 w-3.5" />
              Nouveau projet
            </Link>
          </Button>
        }
      />

      {error && <ApiErrorBanner message={error} onRetry={loadProjects} />}

      {/* Toolbar */}
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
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

        <div className="relative w-full sm:w-72">
          <Search className="pointer-events-none absolute left-3 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-muted-foreground" />
          <Input
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Rechercher par nom ou fichier…"
            className="pl-8 text-xs"
          />
        </div>
      </div>

      {/* Table */}
      <Card>
        <CardContent className="p-0">
          {loading ? (
            <div className="space-y-2 p-5">
              <Skeleton className="h-12 w-full" />
              <Skeleton className="h-12 w-full" />
              <Skeleton className="h-12 w-full" />
            </div>
          ) : projects.length > 0 ? (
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
                  {projects.map((project) => (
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
                title={
                  search || statusFilter !== "all"
                    ? "Aucun projet ne correspond à ce filtre"
                    : "Aucun projet pour le moment"
                }
                description={
                  search || statusFilter !== "all"
                    ? "Modifiez vos critères de recherche ou réinitialisez les filtres de statut."
                    : "Démarrez en créant un projet à partir d'un fichier SRT ou d'une vidéo."
                }
                action={
                  search || statusFilter !== "all" ? (
                    <Button
                      variant="outline"
                      size="sm"
                      onClick={() => {
                        setSearch("");
                        setStatusFilter("all");
                      }}
                    >
                      Réinitialiser les filtres
                    </Button>
                  ) : (
                    <Button size="sm" asChild>
                      <Link href="/projects/new">
                        <Plus className="h-3.5 w-3.5" />
                        Nouveau projet
                      </Link>
                    </Button>
                  )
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
        onUpdated={(updated) =>
          setProjects((prev) =>
            prev.map((item) => (item.id === updated.id ? updated : item))
          )
        }
      />

      <DeleteProjectDialog
        project={deletingProject}
        open={Boolean(deletingProject)}
        onOpenChange={(open) => {
          if (!open) setDeletingProject(null);
        }}
        onDeleted={(deletedId) =>
          setProjects((prev) => prev.filter((item) => item.id !== deletedId))
        }
      />
    </div>
  );
}
