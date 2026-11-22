"use client";

import { FolderKanban, Plus } from "lucide-react";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { Button } from "@/components/ui/button";
import { Segmented } from "@/components/ui/chart";
import { EmptyState, ErrorNote, PageHeader, Skeleton } from "@/components/ui/feedback";
import { errorMessage } from "@/lib/api/client";

import { useProjects, type ProjectStatus } from "./api";
import { ProjectCard } from "./project-bits";
import { ProjectFormDialog } from "./project-form";

const FILTERS: { value: string; label: string; status?: ProjectStatus[] }[] = [
  { value: "current", label: "Current" },
  { value: "shipped", label: "Shipped", status: ["shipped"] },
  { value: "archived", label: "Archived", status: ["archived"] },
];

export function ProjectsView() {
  const [filter, setFilter] = useState("current");
  const [creating, setCreating] = useState(false);
  const router = useRouter();
  const status = FILTERS.find((f) => f.value === filter)?.status;
  const { data, isLoading, error } = useProjects(status);
  // "Current" hides shipped projects too; they have their own tab.
  const projects = filter === "current" ? data?.filter((p) => p.status !== "shipped") : data;

  return (
    <div>
      <PageHeader
        title="Projects"
        description="Your technical projects: tasks, bugs, milestones and the hours you put in."
        actions={
          <Button onClick={() => setCreating(true)}>
            <Plus className="size-4" /> New project
          </Button>
        }
      />
      <div className="mb-4">
        <Segmented
          label="Show"
          value={filter}
          onChange={setFilter}
          options={FILTERS.map((f) => ({ value: f.value, label: f.label }))}
        />
      </div>
      {error ? <ErrorNote message={errorMessage(error)} /> : null}
      {isLoading ? (
        <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
          {[0, 1, 2].map((i) => (
            <Skeleton key={i} className="h-44" />
          ))}
        </div>
      ) : projects?.length ? (
        <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
          {projects.map((p) => (
            <ProjectCard key={p.id} project={p} />
          ))}
        </div>
      ) : (
        <EmptyState
          icon={<FolderKanban className="size-6" />}
          title={filter === "current" ? "No projects yet" : `No ${filter} projects`}
          description="A project groups tasks, bugs and goals, and tracks the hours you spend on it."
          action={
            filter === "current" ? (
              <Button size="sm" onClick={() => setCreating(true)}>
                <Plus className="size-4" /> New project
              </Button>
            ) : undefined
          }
        />
      )}
      <ProjectFormDialog open={creating} onOpenChange={setCreating} onSaved={(id) => router.push(`/projects/${id}`)} />
    </div>
  );
}
