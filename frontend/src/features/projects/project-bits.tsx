"use client";

import { Bug, Clock, Flag } from "lucide-react";
import Link from "next/link";

import { Badge } from "@/components/ui/badge";
import { Card, CardBody } from "@/components/ui/card";
import { ProgressBar } from "@/components/ui/progress";
import { SWATCH } from "@/features/learning/options";
import { cn, minutesLabel, percent } from "@/lib/utils";

import type { Project } from "./api";
import { STATUS_META } from "./options";

export function ProjectDot({ color, className }: { color: string; className?: string }) {
  return (
    <span
      className={cn("inline-block size-2.5 shrink-0 rounded-full", SWATCH[color as keyof typeof SWATCH], className)}
      aria-hidden
    />
  );
}

export function StatusBadge({ project }: { project: Pick<Project, "status"> }) {
  const s = STATUS_META[project.status];
  return <Badge tone={s.tone}>{s.label}</Badge>;
}

export function ProjectCard({ project }: { project: Project }) {
  return (
    <Card className="transition-colors hover:border-accent/40">
      <Link href={`/projects/${project.id}`} className="block rounded-[inherit] focus-visible:outline-none">
        <CardBody className="space-y-3">
          <div className="flex items-start justify-between gap-2">
            <div className="min-w-0">
              <h2 className="flex items-center gap-2 truncate font-medium">
                <ProjectDot color={project.color} />
                <span className="truncate">{project.name}</span>
              </h2>
              {project.description ? (
                <p className="mt-0.5 line-clamp-2 text-xs text-muted">{project.description}</p>
              ) : null}
            </div>
            <StatusBadge project={project} />
          </div>
          <div className="space-y-1">
            <div className="flex justify-between text-xs text-muted">
              <span>
                {project.tasks_done}/{project.task_count} tasks
              </span>
              <span className="tabular-nums">{percent(project.progress)}</span>
            </div>
            <ProgressBar value={project.progress} label={`${project.name} progress`} />
          </div>
          <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-muted">
            <span className={cn("inline-flex items-center gap-1", project.open_bugs > 0 && "text-danger")}>
              <Bug className="size-3" aria-hidden />
              {project.open_bugs} open {project.open_bugs === 1 ? "bug" : "bugs"}
            </span>
            <span className="inline-flex items-center gap-1">
              <Clock className="size-3" aria-hidden />
              {minutesLabel(project.minutes_this_week)} this week
            </span>
            {project.next_milestone ? (
              <span className="inline-flex min-w-0 items-center gap-1">
                <Flag className="size-3 shrink-0" aria-hidden />
                <span className="truncate">
                  {project.next_milestone.title}
                  {project.next_milestone.target_date ? ` · ${project.next_milestone.target_date}` : ""}
                </span>
              </span>
            ) : null}
          </div>
          {project.tech_stack.length ? (
            <div className="flex flex-wrap gap-1">
              {project.tech_stack.slice(0, 6).map((t) => (
                <Badge key={t}>{t}</Badge>
              ))}
            </div>
          ) : null}
        </CardBody>
      </Link>
    </Card>
  );
}
