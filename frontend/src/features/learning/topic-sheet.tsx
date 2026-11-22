"use client";

import { ExternalLink, Lock, Play, Plus, SquareCheckBig, Trash2, X } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { toast } from "sonner";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Sheet } from "@/components/ui/dialog";
import { Skeleton } from "@/components/ui/feedback";
import { Input, Label, Select, Textarea } from "@/components/ui/input";
import { errorMessage } from "@/lib/api/client";
import { fmtRelative } from "@/lib/time";
import { cn, minutesLabel, titleCase } from "@/lib/utils";

import {
  useAllTopics,
  useLearningMutations,
  useTopic,
  type SubjectDetail,
  type TopicDetail,
  type TopicStatus,
} from "./api";
import { DocumentsPanel } from "@/features/knowledge/documents-panel";

import { TopicCards, TopicRevisions } from "./cards";
import { Markdown } from "@/components/ui/markdown";
import { CONFIDENCE_LABEL, RESOURCE_KINDS, TOPIC_STATUSES } from "./options";
import { useStudyActions } from "./study";

const STATE_BADGE = {
  locked: { label: "Locked", tone: "warning" },
  ready: { label: "Ready", tone: "accent" },
  done: { label: "Done", tone: "success" },
} as const;

export function TopicSheet({
  topicId,
  subject,
  onClose,
  onOpen,
}: {
  topicId: string | null;
  subject: SubjectDetail;
  onClose: () => void;
  onOpen: (id: string) => void;
}) {
  const { data: topic, isLoading } = useTopic(topicId);
  const { deleteTopic } = useLearningMutations();

  return (
    <Sheet
      open={!!topicId}
      onOpenChange={(o) => !o && onClose()}
      title={topic?.title ?? "Topic"}
      headerAction={
        topic ? (
          <Button
            variant="ghost"
            size="icon"
            aria-label="Delete topic"
            onClick={() => {
              if (window.confirm(`Delete “${topic.title}”? Its subtopics move up a level.`))
                deleteTopic.mutate(topic.id, { onSuccess: onClose, onError: (e) => toast.error(errorMessage(e)) });
            }}
          >
            <Trash2 className="size-4" />
          </Button>
        ) : null
      }
    >
      {isLoading || !topic ? (
        <div className="space-y-3 p-5">
          <Skeleton className="h-6 w-2/3" />
          <Skeleton className="h-24" />
        </div>
      ) : (
        <TopicBody key={topic.id} topic={topic} subject={subject} onOpen={onOpen} />
      )}
    </Sheet>
  );
}

function TopicBody({
  topic: t,
  subject,
  onOpen,
}: {
  topic: TopicDetail;
  subject: SubjectDetail;
  onOpen: (id: string) => void;
}) {
  const { updateTopic } = useLearningMutations();
  const study = useStudyActions();
  const [title, setTitle] = useState(t.title);
  const state = STATE_BADGE[t.state];
  const patch = (body: { title?: string; status?: TopicStatus; confidence?: number | null; notes?: string | null }) =>
    updateTopic.mutate({ id: t.id, ...body }, { onError: (e) => toast.error(errorMessage(e)) });

  return (
    <div className="space-y-6 p-5">
      <section className="space-y-3">
        <Input
          aria-label="Topic title"
          value={title}
          maxLength={300}
          onChange={(e) => setTitle(e.target.value)}
          onBlur={() => title.trim() && title.trim() !== t.title && patch({ title: title.trim() })}
          onKeyDown={(e) => e.key === "Enter" && e.currentTarget.blur()}
          className="font-display h-10 text-lg font-medium"
        />
        <div className="flex flex-wrap items-center gap-2 text-xs text-muted">
          <Badge tone={state.tone} title={t.state === "locked" ? "A prerequisite isn't completed yet" : undefined}>
            {t.state === "locked" ? <Lock className="size-3" aria-hidden /> : null}
            {state.label}
          </Badge>
          <span>{t.subject.name}</span>
          {t.parent ? (
            <>
              <span aria-hidden>›</span>
              <button type="button" className="hover:text-text hover:underline" onClick={() => onOpen(t.parent!.id)}>
                {t.parent.title}
              </button>
            </>
          ) : null}
          <span aria-hidden>·</span>
          <span>
            {t.study_minutes ? `${minutesLabel(t.study_minutes)} studied` : "Not studied yet"}
            {t.last_studied_at ? `, last ${fmtRelative(t.last_studied_at)}` : ""}
          </span>
        </div>
        <div className="flex flex-wrap gap-2">
          <Button size="sm" loading={study.busy === `focus:${t.id}`} onClick={() => study.startFocus(t)}>
            <Play className="size-3.5" aria-hidden /> Focus on it now
          </Button>
          <Button
            size="sm"
            variant="secondary"
            loading={study.busy === `task:${t.id}`}
            onClick={() => study.createTask(t, { goalId: subject.goal_id })}
          >
            <SquareCheckBig className="size-3.5" aria-hidden /> Add a study task
          </Button>
        </div>
      </section>

      <section className="grid gap-4 sm:grid-cols-2">
        <div className="flex flex-col gap-1.5">
          <Label htmlFor="t-status">Status</Label>
          <Select id="t-status" value={t.status} onChange={(e) => patch({ status: e.target.value as TopicStatus })}>
            {TOPIC_STATUSES.map((s) => (
              <option key={s.value} value={s.value}>
                {s.label}
              </option>
            ))}
          </Select>
        </div>
        <fieldset className="flex flex-col gap-1.5">
          <legend className="mb-1.5 text-xs font-medium text-muted">
            Confidence{t.confidence ? `: ${CONFIDENCE_LABEL[t.confidence]}` : ""}
          </legend>
          <div className="flex gap-1">
            {[1, 2, 3, 4, 5].map((i) => (
              <button
                key={i}
                type="button"
                aria-pressed={t.confidence === i}
                aria-label={`Confidence ${i} of 5, ${CONFIDENCE_LABEL[i]}`}
                title={CONFIDENCE_LABEL[i]}
                onClick={() => patch({ confidence: t.confidence === i ? null : i })}
                className={cn(
                  "h-9 flex-1 rounded-md border text-sm tabular-nums transition-colors",
                  t.confidence && i <= t.confidence
                    ? "border-accent bg-accent-soft text-accent"
                    : "border-border text-muted hover:bg-surface-2",
                )}
              >
                {i}
              </button>
            ))}
          </div>
        </fieldset>
      </section>

      <Notes topic={t} onSave={(notes) => patch({ notes })} saving={updateTopic.isPending} />
      <TopicRevisions topic={t} />
      <TopicCards topic={t} />
      <DocumentsPanel links={{ topic_id: t.id }} title="Files" />
      <Prerequisites topic={t} onOpen={onOpen} />

      {t.resources.length ? (
        <section className="space-y-2">
          <h3 className="text-xs font-medium text-muted">Resources</h3>
          <ul className="space-y-1.5 text-sm">
            {t.resources.map((r) => (
              <li key={r.id} className="flex items-center gap-2">
                <Badge>{RESOURCE_KINDS.find((k) => k.value === r.kind)?.label ?? r.kind}</Badge>
                {r.url ? (
                  <a
                    href={r.url}
                    target="_blank"
                    rel="noreferrer noopener"
                    className="truncate text-accent hover:underline"
                  >
                    {r.title} <ExternalLink className="inline size-3" aria-hidden />
                  </a>
                ) : (
                  <span className="truncate">{r.title}</span>
                )}
                <span className="ml-auto text-xs text-muted tabular-nums">{r.progress}%</span>
              </li>
            ))}
          </ul>
        </section>
      ) : null}

      <section className="space-y-2">
        <h3 className="text-xs font-medium text-muted">Study tasks</h3>
        {t.tasks.length ? (
          <ul className="space-y-1.5 text-sm">
            {t.tasks.map((task) => (
              <li key={task.id} className="flex items-center gap-2">
                <Link href={`/tasks?task=${task.id}`} className="truncate hover:text-accent hover:underline">
                  {task.title}
                </Link>
                <Badge className="ml-auto">{titleCase(task.status)}</Badge>
              </li>
            ))}
          </ul>
        ) : (
          <p className="text-sm text-muted">None yet. “Add a study task” lets the planner schedule this topic.</p>
        )}
      </section>
    </div>
  );
}

function Notes({
  topic,
  onSave,
  saving,
}: {
  topic: TopicDetail;
  onSave: (notes: string | null) => void;
  saving: boolean;
}) {
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState(topic.notes ?? "");

  return (
    <section className="space-y-2">
      <div className="flex items-center justify-between">
        <h3 className="text-xs font-medium text-muted">Notes</h3>
        {!editing ? (
          <Button
            size="sm"
            variant="ghost"
            onClick={() => {
              setDraft(topic.notes ?? "");
              setEditing(true);
            }}
          >
            {topic.notes ? "Edit" : "Write notes"}
          </Button>
        ) : null}
      </div>
      {editing ? (
        <div className="space-y-2">
          <Textarea
            aria-label="Notes (Markdown)"
            autoFocus
            value={draft}
            maxLength={100_000}
            onChange={(e) => setDraft(e.target.value)}
            className="min-h-48 font-mono text-xs"
            placeholder={"## Key ideas\n- **Definition**: …\n- See [the chapter](https://…)"}
          />
          <div className="flex justify-between gap-2">
            <p className="text-xs text-muted">Markdown: headings, lists, **bold**, `code`, links.</p>
            <div className="flex gap-2">
              <Button size="sm" variant="secondary" onClick={() => setEditing(false)}>
                Cancel
              </Button>
              <Button
                size="sm"
                loading={saving}
                onClick={() => {
                  onSave(draft.trim() ? draft : null);
                  setEditing(false);
                }}
              >
                Save notes
              </Button>
            </div>
          </div>
        </div>
      ) : topic.notes ? (
        <div className="rounded-md border border-border bg-surface-2/40 p-3">
          <Markdown source={topic.notes} />
        </div>
      ) : (
        <p className="text-sm text-muted">No notes yet.</p>
      )}
    </section>
  );
}

function Prerequisites({ topic: t, onOpen }: { topic: TopicDetail; onOpen: (id: string) => void }) {
  const [adding, setAdding] = useState(false);
  const [pick, setPick] = useState("");
  const all = useAllTopics(adding);
  const { addPrerequisite, removePrerequisite } = useLearningMutations();
  const taken = new Set([t.id, ...t.prerequisites.map((p) => p.id)]);
  const options = (all.data ?? []).filter((o) => !taken.has(o.id));

  return (
    <section className="space-y-2">
      <div className="flex items-center justify-between">
        <h3 className="text-xs font-medium text-muted">Prerequisites</h3>
        {!adding ? (
          <Button size="sm" variant="ghost" onClick={() => setAdding(true)}>
            <Plus className="size-3.5" aria-hidden /> Add
          </Button>
        ) : null}
      </div>
      {t.prerequisites.length ? (
        <ul className="space-y-1.5 text-sm">
          {t.prerequisites.map((p) => (
            <li key={p.id} className="flex items-center gap-2">
              <button
                type="button"
                className="truncate text-left hover:text-accent hover:underline"
                onClick={() => onOpen(p.id)}
              >
                {p.title}
              </button>
              {p.subject_id !== t.subject_id ? <span className="text-xs text-muted">({p.subject_name})</span> : null}
              <Badge tone={p.status === "completed" ? "success" : "neutral"} className="ml-auto">
                {TOPIC_STATUSES.find((s) => s.value === p.status)?.label}
              </Badge>
              <Button
                size="icon"
                variant="ghost"
                aria-label={`Remove prerequisite ${p.title}`}
                onClick={() =>
                  removePrerequisite.mutate(
                    { id: t.id, prerequisiteId: p.id },
                    { onError: (e) => toast.error(errorMessage(e)) },
                  )
                }
              >
                <X className="size-3.5" />
              </Button>
            </li>
          ))}
        </ul>
      ) : !adding ? (
        <p className="text-sm text-muted">None. This topic is ready whenever you are.</p>
      ) : null}
      {adding ? (
        <form
          className="flex gap-2"
          onSubmit={(e) => {
            e.preventDefault();
            if (!pick) return;
            addPrerequisite.mutate(
              { id: t.id, prerequisiteId: pick },
              {
                onSuccess: () => {
                  setPick("");
                  setAdding(false);
                },
                onError: (err) => toast.error(errorMessage(err)),
              },
            );
          }}
        >
          <Select
            aria-label="Prerequisite topic"
            value={pick}
            onChange={(e) => setPick(e.target.value)}
            className="flex-1"
          >
            <option value="">{all.isLoading ? "Loading topics…" : "Choose a topic"}</option>
            {options.map((o) => (
              <option key={o.id} value={o.id}>
                {o.subject_id === t.subject_id ? o.title : `${o.title} (${o.subject_name})`}
              </option>
            ))}
          </Select>
          <Button type="submit" size="sm" loading={addPrerequisite.isPending} disabled={!pick}>
            Add
          </Button>
          <Button type="button" size="sm" variant="ghost" onClick={() => setAdding(false)}>
            Cancel
          </Button>
        </form>
      ) : null}
      {t.dependents.length ? (
        <p className="text-xs text-muted">
          Unlocks:{" "}
          {t.dependents.map((d, i) => (
            <span key={d.id}>
              {i ? ", " : ""}
              <button type="button" className="hover:text-text hover:underline" onClick={() => onOpen(d.id)}>
                {d.title}
              </button>
            </span>
          ))}
        </p>
      ) : null}
    </section>
  );
}
