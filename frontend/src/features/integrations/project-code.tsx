"use client";

import { CircleDot, GitCommitHorizontal, GitPullRequest, Plus } from "lucide-react";
import Link from "next/link";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import { ChartFigure, StackedBars } from "@/components/ui/chart";
import { EmptyState, ErrorNote, Skeleton } from "@/components/ui/feedback";
import { errorMessage } from "@/lib/api/client";
import { fmtRelative } from "@/lib/time";

import { useGitHubActivity, useGitHubMutations, useIntegrations, type GitHubItem } from "./api";

/** A project's "Code" tab: commits per week in its linked repos, open PRs and issues (an
 * issue can become a task), and the latest commits. */
export function ProjectCode({ projectId }: { projectId: string }) {
  const integrations = useIntegrations();
  const connected = !!integrations.data?.find((i) => i.provider === "github" && i.connected);
  const activity = useGitHubActivity(projectId, connected);
  if (integrations.data && !connected)
    return (
      <EmptyState
        icon={<GitCommitHorizontal className="size-6" />}
        title="GitHub isn't connected"
        description="Connect it in Settings › Integrations and link a repository to this project."
        action={
          <Link href="/settings#integrations" className="text-sm text-accent hover:underline">
            Open Settings
          </Link>
        }
      />
    );
  if (activity.error) return <ErrorNote message={errorMessage(activity.error)} />;
  if (!activity.data) return <Skeleton className="h-40" />;
  const a = activity.data;
  if (!a.repos.length)
    return (
      <EmptyState
        icon={<GitCommitHorizontal className="size-6" />}
        title="No repository linked"
        description="Link one to this project in Settings › Integrations › GitHub."
      />
    );
  const label = (d: string) =>
    new Date(`${d}T00:00:00`).toLocaleDateString(undefined, { day: "numeric", month: "short" });
  return (
    <div className="space-y-6">
      <p className="text-xs text-muted">{a.repos.map((r) => r.full_name).join(", ")}</p>
      <ChartFigure
        label="Your commits per week"
        table={{ columns: ["Week of", "Commits"], rows: a.commits_per_week.map((w) => [w.week_start, w.commits]) }}
      >
        <StackedBars
          height={100}
          labelEvery={3}
          columns={a.commits_per_week.map((w) => ({
            key: w.week_start,
            label: label(w.week_start),
            title: `${w.commits} commits`,
            segments: [{ key: "c", value: w.commits, className: "bg-accent" }],
          }))}
        />
      </ChartFigure>
      <div className="grid gap-6 md:grid-cols-2">
        <ItemList title="Open pull requests" icon={<GitPullRequest className="size-4" />} items={a.open_prs} />
        <ItemList
          title="Open issues assigned to you"
          icon={<CircleDot className="size-4" />}
          items={a.open_issues}
          canTask
        />
      </div>
      <ItemList title="Recent commits" icon={<GitCommitHorizontal className="size-4" />} items={a.recent_commits} />
    </div>
  );
}

function ItemList({
  title,
  icon,
  items,
  canTask = false,
}: {
  title: string;
  icon: React.ReactNode;
  items: GitHubItem[];
  canTask?: boolean;
}) {
  const { makeTask } = useGitHubMutations();
  return (
    <section aria-label={title}>
      <h3 className="mb-2 flex items-center gap-1.5 text-xs font-medium text-muted">
        {icon} {title}
      </h3>
      {items.length ? (
        <ul className="space-y-1.5 text-sm">
          {items.map((i) => (
            <li key={i.id} className="flex items-center gap-2">
              <a href={i.url} target="_blank" rel="noreferrer" className="min-w-0 truncate hover:text-accent">
                {i.kind === "commit" ? i.title : `#${i.key} ${i.title}`}
              </a>
              <span className="ml-auto shrink-0 text-[11px] text-muted">{fmtRelative(i.occurred_at)}</span>
              {canTask ? (
                i.task_id ? (
                  <Link href={`/tasks?task=${i.task_id}`} className="shrink-0 text-[11px] text-accent hover:underline">
                    Task
                  </Link>
                ) : (
                  <Button
                    size="sm"
                    variant="ghost"
                    aria-label={`Make a task from #${i.key}`}
                    onClick={() =>
                      makeTask.mutate(i.id, {
                        onSuccess: () => toast.success("Task created. It completes when the issue closes."),
                        onError: (e) => toast.error(errorMessage(e)),
                      })
                    }
                  >
                    <Plus className="size-3.5" /> Task
                  </Button>
                )
              ) : null}
            </li>
          ))}
        </ul>
      ) : (
        <p className="text-xs text-muted">None.</p>
      )}
    </section>
  );
}
