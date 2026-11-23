"use client";

import { ArrowLeft, Bug, ExternalLink, GitBranch, Pencil, Plus, Sparkles, Trash2 } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState, type ReactNode } from "react";

import { useQuickAdd } from "@/components/shell/quick-add";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { ChartFigure, Segmented, StackedBars } from "@/components/ui/chart";
import { Dialog } from "@/components/ui/dialog";
import { EmptyState, ErrorNote, Skeleton } from "@/components/ui/feedback";
import { ProgressBar } from "@/components/ui/progress";
import { TabList, TabPanel, Tabs } from "@/components/ui/tabs";
import { ActivityPanel } from "@/features/activity/activity-panel";
import { Markdown } from "@/components/ui/markdown";
import { useTimezone } from "@/features/me/api";
import { useTasks } from "@/features/tasks/api";
import { useCompleteTask } from "@/features/tasks/complete";
import { KanbanBoard } from "@/features/tasks/kanban";
import { TaskRow } from "@/features/tasks/task-row";
import { TaskSheet } from "@/features/tasks/task-sheet";
import { errorMessage } from "@/lib/api/client";
import { fmtDate, localDate } from "@/lib/time";
import { minutesLabel, percent, titleCase } from "@/lib/utils";

import { useProject, useProjectMutations, type ProjectDetail } from "./api";
import { ProjectDot, StatusBadge } from "./project-bits";
import { ProjectFormDialog } from "./project-form";
import { ProjectCode } from "@/features/integrations/project-code";
import { DocumentsPanel } from "@/features/knowledge/documents-panel";

import { EngineeringJournal } from "./engineering-journal";
import { ProjectTimeline } from "./project-timeline";

export function ProjectDetailView({ id }: { id: string }) {
  const { data: project, isLoading, error } = useProject(id);
  const [editing, setEditing] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [openTask, setOpenTask] = useState<string | null>(null);
  const { remove } = useProjectMutations();
  const router = useRouter();
  const add = useQuickAdd();

  if (error) return <ErrorNote message={errorMessage(error)} />;
  if (isLoading || !project) return <Skeleton className="h-64" />;

  return (
    <div className="space-y-6">
      <div>
        <Link href="/projects" className="mb-3 inline-flex items-center gap-1 text-xs text-muted hover:text-text">
          <ArrowLeft className="size-3.5" /> All projects
        </Link>
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="min-w-0">
            <div className="mb-1 flex flex-wrap items-center gap-1.5">
              <StatusBadge project={project} />
              {project.tech_stack.map((t) => (
                <Badge key={t}>{t}</Badge>
              ))}
            </div>
            <h1 className="flex items-center gap-2 font-display text-2xl font-medium tracking-tight">
              <ProjectDot color={project.color} className="size-3" />
              {project.name}
            </h1>
            {project.description ? <p className="mt-1 text-sm text-muted">{project.description}</p> : null}
            <ProjectLinks project={project} />
          </div>
          <div className="flex gap-2">
            <Link href={`/planner?project=${project.id}`}>
              <Button>
                <Sparkles className="size-4" /> Plan this project
              </Button>
            </Link>
            <Button variant="secondary" onClick={() => setEditing(true)}>
              <Pencil className="size-4" /> Edit
            </Button>
            <Button variant="ghost" size="icon" aria-label="Delete project" onClick={() => setDeleting(true)}>
              <Trash2 className="size-4" />
            </Button>
          </div>
        </div>
      </div>

      <div className="grid gap-4 lg:grid-cols-3">
        <Card className="lg:col-span-2">
          <CardBody className="space-y-4">
            <div className="flex items-end justify-between">
              <div>
                <p className="text-xs text-muted">Progress</p>
                <p className="text-3xl font-semibold tabular-nums">{percent(project.progress)}</p>
              </div>
              <p className="text-right text-xs text-muted">Share of estimated work done</p>
            </div>
            <ProgressBar value={project.progress} label="Project progress" className="h-2" />
            <dl className="grid grid-cols-2 gap-3 text-sm sm:grid-cols-4">
              <Stat label="Tasks done">
                {project.tasks_done}/{project.task_count}
              </Stat>
              <Stat label="Open bugs">{project.open_bugs}</Stat>
              <Stat label="This week">{minutesLabel(project.minutes_this_week)}</Stat>
              <Stat label="All time">{minutesLabel(project.total_minutes)}</Stat>
            </dl>
          </CardBody>
        </Card>
        <Card>
          <CardHeader title="Hours per week" description="Time logged on this project's tasks" />
          <CardBody>
            <WeeklyHours project={project} />
          </CardBody>
        </Card>
      </div>

      <Card>
        <CardHeader
          title="Work"
          action={
            <div className="flex gap-2">
              <Button size="sm" variant="secondary" onClick={() => add.task({ project_id: project.id })}>
                <Plus className="size-3.5" /> Task
              </Button>
              <Button size="sm" variant="secondary" onClick={() => add.task({ project_id: project.id, kind: "bug" })}>
                <Bug className="size-3.5" /> Bug
              </Button>
            </div>
          }
        />
        <CardBody>
          <Tabs defaultValue="board">
            <div className="mb-3">
              <TabList
                items={[
                  { value: "board", label: "Board" },
                  { value: "list", label: "List" },
                  { value: "timeline", label: "Timeline" },
                  { value: "journal", label: "Journal" },
                  { value: "code", label: "Code" },
                ]}
              />
            </div>
            <TabPanel value="board">
              <KanbanBoard projectId={project.id} onOpen={setOpenTask} />
            </TabPanel>
            <TabPanel value="list">
              <ProjectTasks projectId={project.id} onOpen={setOpenTask} />
            </TabPanel>
            <TabPanel value="timeline">
              <ProjectTimeline project={project} onOpen={setOpenTask} />
            </TabPanel>
            <TabPanel value="journal">
              <EngineeringJournal project={project} />
            </TabPanel>
            <TabPanel value="code">
              <ProjectCode projectId={project.id} />
            </TabPanel>
          </Tabs>
        </CardBody>
      </Card>

      <div className="grid gap-4 lg:grid-cols-2">
        <Card>
          <CardHeader
            title="Goals and milestones"
            description="Link a goal to this project from the goal's editor. Its milestones show here."
          />
          <CardBody>
            <GoalsAndMilestones project={project} />
          </CardBody>
        </Card>
        <Card>
          <CardHeader title="Objectives" />
          <CardBody>
            {project.objectives ? (
              <div className="text-sm">
                <Markdown source={project.objectives} />
              </div>
            ) : (
              <p className="text-xs text-muted">No objectives yet. Add them with Edit.</p>
            )}
          </CardBody>
        </Card>
      </div>

      <Card>
        <CardBody>
          <DocumentsPanel links={{ project_id: project.id }} title="Files: specs, papers, designs" />
        </CardBody>
      </Card>

      <Card>
        <CardHeader title="History" />
        <CardBody>
          <ActivityPanel entityType="project" entityId={project.id} />
        </CardBody>
      </Card>

      <ProjectFormDialog open={editing} onOpenChange={setEditing} project={project} />
      <TaskSheet taskId={openTask} onClose={() => setOpenTask(null)} onOpen={setOpenTask} />
      <Dialog
        open={deleting}
        onOpenChange={setDeleting}
        title="Delete this project?"
        description="Its tasks, bugs and goals are kept but unlinked. To keep the project, set its status to Archived instead."
        footer={
          <>
            <Button variant="secondary" onClick={() => setDeleting(false)}>
              Cancel
            </Button>
            <Button
              variant="danger"
              loading={remove.isPending}
              onClick={async () => {
                await remove.mutateAsync(project.id);
                router.push("/projects");
              }}
            >
              Delete project
            </Button>
          </>
        }
      />
    </div>
  );
}

function Stat({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div>
      <dt className="text-xs text-muted">{label}</dt>
      <dd className="mt-0.5 font-medium tabular-nums">{children}</dd>
    </div>
  );
}

function ProjectLinks({ project }: { project: ProjectDetail }) {
  if (!project.repo_url && !project.deploy_url) return null;
  return (
    <p className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-xs">
      {project.repo_url ? (
        <a
          href={project.repo_url}
          target="_blank"
          rel="noreferrer noopener"
          className="inline-flex items-center gap-1 text-accent hover:underline"
        >
          <GitBranch className="size-3.5" aria-hidden /> Repository
        </a>
      ) : null}
      {project.deploy_url ? (
        <a
          href={project.deploy_url}
          target="_blank"
          rel="noreferrer noopener"
          className="inline-flex items-center gap-1 text-accent hover:underline"
        >
          <ExternalLink className="size-3.5" aria-hidden /> Live site
        </a>
      ) : null}
    </p>
  );
}

function WeeklyHours({ project }: { project: ProjectDetail }) {
  const tz = useTimezone();
  const weeks = project.weekly_minutes;
  const label = (w: string) => fmtDate(`${w}T12:00:00Z`, tz, "d MMM");
  if (!weeks.some((w) => w.minutes > 0))
    return <p className="text-xs text-muted">No time logged in the last 12 weeks.</p>;
  return (
    <ChartFigure
      label="Minutes logged per week"
      table={{
        columns: ["Week of", "Time"],
        rows: weeks.map((w) => [label(w.week_start), minutesLabel(w.minutes)]),
      }}
    >
      <StackedBars
        height={110}
        labelEvery={3}
        columns={weeks.map((w) => ({
          key: w.week_start,
          label: label(w.week_start),
          title: `${label(w.week_start)}: ${minutesLabel(w.minutes)}`,
          segments: [{ key: "m", value: w.minutes, className: "bg-accent" }],
        }))}
      />
    </ChartFigure>
  );
}

type ListFilter = "open" | "bugs" | "all";

function ProjectTasks({ projectId, onOpen }: { projectId: string; onOpen: (id: string) => void }) {
  const [filter, setFilter] = useState<ListFilter>("open");
  const { data, isLoading } = useTasks({
    project_id: projectId,
    top_level: true,
    include_completed: filter === "all",
    kind: filter === "bugs" ? "bug" : undefined,
    order: "due",
    limit: 200,
  });
  const { complete, dialog } = useCompleteTask();
  return (
    <div className="space-y-3">
      <Segmented
        label="Show"
        value={filter}
        onChange={setFilter}
        options={[
          { value: "open", label: "Open" },
          { value: "bugs", label: "Open bugs" },
          { value: "all", label: "Everything" },
        ]}
      />
      {isLoading ? (
        <Skeleton className="h-24" />
      ) : data?.items.length ? (
        <ul className="-mx-4 divide-y divide-border">
          {data.items.map((t) => (
            <TaskRow key={t.id} task={t} onOpen={onOpen} onComplete={(id) => complete(id)} />
          ))}
        </ul>
      ) : (
        <EmptyState
          title={filter === "bugs" ? "No open bugs" : "No tasks here"}
          description="Add tasks and bugs here, or pick this project in any task's editor."
        />
      )}
      {dialog}
    </div>
  );
}

function GoalsAndMilestones({ project }: { project: ProjectDetail }) {
  const tz = useTimezone();
  const today = localDate(tz);
  if (!project.goals.length)
    return <p className="text-xs text-muted">No goals linked. Milestones come from the project&apos;s goals.</p>;
  return (
    <div className="space-y-4">
      {project.goals.map((g) => {
        const ms = project.milestones.filter((m) => m.goal_id === g.id);
        return (
          <div key={g.id}>
            <Link href={`/goals/${g.id}`} className="text-sm font-medium hover:underline">
              {g.title}
            </Link>
            {ms.length ? (
              <ul className="mt-1.5 space-y-1">
                {ms.map((m) => {
                  const late = m.target_date && m.target_date < today && m.status !== "completed";
                  return (
                    <li key={m.id} className="flex items-center justify-between gap-2 text-sm">
                      <span className={m.status === "completed" ? "text-muted line-through" : ""}>{m.title}</span>
                      <span className="flex shrink-0 items-center gap-1.5 text-xs text-muted">
                        {m.target_date ? (
                          <span className={late ? "font-medium text-danger" : ""}>{m.target_date}</span>
                        ) : null}
                        {m.status !== "pending" ? (
                          <Badge tone={m.status === "completed" ? "success" : "neutral"}>{titleCase(m.status)}</Badge>
                        ) : null}
                      </span>
                    </li>
                  );
                })}
              </ul>
            ) : (
              <p className="mt-1 text-xs text-muted">No milestones.</p>
            )}
          </div>
        );
      })}
    </div>
  );
}
