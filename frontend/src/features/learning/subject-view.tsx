"use client";

import { ArrowLeft, Archive, ArchiveRestore, Pencil, Trash2 } from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useState } from "react";
import { toast } from "sonner";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { ErrorNote, Skeleton } from "@/components/ui/feedback";
import { ProgressBar } from "@/components/ui/progress";
import { TabList, TabPanel, Tabs } from "@/components/ui/tabs";
import { errorMessage } from "@/lib/api/client";
import { cn, minutesLabel, percent } from "@/lib/utils";

import { useLearningMutations, useSubject } from "./api";
import { GraphView } from "./graph-view";
import { SWATCH } from "./options";
import { Resources } from "./resources";
import { SubjectFormDialog } from "./subject-form";
import { TopicSheet } from "./topic-sheet";
import { TopicTree } from "./topic-tree";

export function SubjectView({ id }: { id: string }) {
  const { data: subject, isLoading, error } = useSubject(id);
  const [editing, setEditing] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const { updateSubject, deleteSubject } = useLearningMutations();
  const router = useRouter();
  const pathname = usePathname();
  const params = useSearchParams();
  const openTopic = params.get("topic");
  const setOpenTopic = (topicId: string | null) =>
    router.replace(topicId ? `${pathname}?topic=${topicId}` : pathname, { scroll: false });

  if (error) return <ErrorNote message={errorMessage(error)} />;
  if (isLoading || !subject) return <Skeleton className="h-64" />;
  const t = subject.topics;

  return (
    <div className="space-y-6">
      <div>
        <Link href="/learning" className="mb-3 inline-flex items-center gap-1 text-xs text-muted hover:text-text">
          <ArrowLeft className="size-3.5" aria-hidden /> All subjects
        </Link>
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="min-w-0">
            <div className="flex items-center gap-2">
              <span className={cn("size-3 rounded-full", SWATCH[subject.color])} aria-hidden />
              <h1 className="font-display text-2xl font-medium tracking-tight">{subject.name}</h1>
              {subject.archived_at ? <Badge>Archived</Badge> : null}
            </div>
            {subject.description ? <p className="mt-1 max-w-2xl text-sm text-muted">{subject.description}</p> : null}
            {subject.goal ? (
              <p className="mt-1 text-sm text-muted">
                Serves{" "}
                <Link className="text-accent hover:underline" href={`/goals/${subject.goal.id}`}>
                  {subject.goal.title}
                </Link>
              </p>
            ) : null}
          </div>
          <div className="flex gap-2">
            <Button variant="secondary" onClick={() => setEditing(true)}>
              <Pencil className="size-4" aria-hidden /> Edit
            </Button>
            <Button
              variant="ghost"
              size="icon"
              aria-label={subject.archived_at ? "Restore subject" : "Archive subject"}
              title={subject.archived_at ? "Restore" : "Archive"}
              onClick={() =>
                updateSubject.mutate(
                  { id: subject.id, archived: !subject.archived_at },
                  { onError: (e) => toast.error(errorMessage(e)) },
                )
              }
            >
              {subject.archived_at ? <ArchiveRestore className="size-4" /> : <Archive className="size-4" />}
            </Button>
            <Button variant="ghost" size="icon" aria-label="Delete subject" onClick={() => setDeleting(true)}>
              <Trash2 className="size-4" />
            </Button>
          </div>
        </div>
      </div>

      <dl className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        <Stat label="Completed" value={`${t.completed}/${t.total}`}>
          <ProgressBar value={subject.progress} label="Topics completed" tone="success" className="mt-2" />
        </Stat>
        <Stat label="Learning now" value={String(t.learning)} />
        <Stat label="Time studied" value={minutesLabel(subject.study_minutes)} />
        <Stat
          label="Avg confidence"
          value={subject.avg_confidence != null ? `${subject.avg_confidence}/5` : "—"}
          hint={t.total ? `${percent(subject.progress)} done` : undefined}
        />
      </dl>

      <Tabs defaultValue="topics" className="space-y-4">
        <TabList
          items={[
            { value: "topics", label: "Topics" },
            { value: "graph", label: "Dependency graph" },
            {
              value: "resources",
              label: `Resources${subject.resources.length ? ` · ${subject.resources.length}` : ""}`,
            },
          ]}
        />
        <TabPanel value="topics">
          <TopicTree subject={subject} onOpen={setOpenTopic} />
        </TabPanel>
        <TabPanel value="graph">
          <GraphView subject={subject} onOpen={setOpenTopic} />
        </TabPanel>
        <TabPanel value="resources">
          <Resources subject={subject} />
        </TabPanel>
      </Tabs>

      <TopicSheet topicId={openTopic} subject={subject} onClose={() => setOpenTopic(null)} onOpen={setOpenTopic} />
      <SubjectFormDialog open={editing} onOpenChange={setEditing} subject={subject} />
      <Dialog
        open={deleting}
        onOpenChange={setDeleting}
        title={`Delete ${subject.name}?`}
        description="Its topics, notes, prerequisites and resources are deleted. Study tasks and focus history stay, without the topic link. Archiving keeps everything instead."
        footer={
          <>
            <Button variant="secondary" onClick={() => setDeleting(false)}>
              Cancel
            </Button>
            <Button
              variant="danger"
              loading={deleteSubject.isPending}
              onClick={() =>
                deleteSubject.mutate(subject.id, {
                  onSuccess: () => router.push("/learning"),
                  onError: (e) => toast.error(errorMessage(e)),
                })
              }
            >
              Delete subject
            </Button>
          </>
        }
      />
    </div>
  );
}

function Stat({
  label,
  value,
  hint,
  children,
}: {
  label: string;
  value: string;
  hint?: string;
  children?: React.ReactNode;
}) {
  return (
    <div className="rounded-lg border border-border bg-surface px-4 py-3 shadow-xs">
      <dt className="text-xs text-muted">{label}</dt>
      <dd className="mt-0.5 text-lg font-semibold tabular-nums">{value}</dd>
      {hint ? <dd className="text-xs text-muted">{hint}</dd> : null}
      {children ? <dd>{children}</dd> : null}
    </div>
  );
}
