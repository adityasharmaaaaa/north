"use client";

import { BookOpen, ExternalLink, Minus, Plus, Trash2 } from "lucide-react";
import { useState, type FormEvent } from "react";
import { toast } from "sonner";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { EmptyState } from "@/components/ui/feedback";
import { Field, Input, Select } from "@/components/ui/input";
import { ProgressBar } from "@/components/ui/progress";
import { errorMessage, type S } from "@/lib/api/client";

import { useLearningMutations, type Resource, type SubjectDetail } from "./api";
import { RESOURCE_KINDS } from "./options";

type ResourceStatus = S["ResourceStatus"];

const RESOURCE_STATUSES: { value: ResourceStatus; label: string }[] = [
  { value: "not_started", label: "Not started" },
  { value: "in_progress", label: "In progress" },
  { value: "completed", label: "Completed" },
];

const kindLabel = (k: Resource["kind"]) => RESOURCE_KINDS.find((x) => x.value === k)?.label ?? k;

export function Resources({ subject }: { subject: SubjectDetail }) {
  const topicTitle = new Map(subject.topic_list.map((t) => [t.id, t.title]));
  return (
    <div className="space-y-4">
      {subject.resources.length ? (
        <ul
          className="divide-y divide-border rounded-lg border border-border bg-surface shadow-xs"
          aria-label="Resources"
        >
          {subject.resources.map((r) => (
            <ResourceRow key={r.id} resource={r} topicTitle={r.topic_id ? topicTitle.get(r.topic_id) : undefined} />
          ))}
        </ul>
      ) : (
        <EmptyState
          icon={<BookOpen className="size-6" />}
          title="No resources yet"
          description="Track the books, courses, videos and problem sets you're using, and how far through each you are."
        />
      )}
      <AddResource subject={subject} />
    </div>
  );
}

function ResourceRow({ resource: r, topicTitle }: { resource: Resource; topicTitle?: string }) {
  const { updateResource, deleteResource } = useLearningMutations();
  const [progress, setProgress] = useState(String(r.progress));
  const patch = (body: S["ResourcePatch"]) =>
    updateResource.mutate({ id: r.id, ...body }, { onError: (e) => toast.error(errorMessage(e)) });

  const saveProgress = () => {
    const n = Math.max(0, Math.min(100, Math.round(Number(progress) || 0)));
    setProgress(String(n));
    if (n !== r.progress)
      patch({ progress: n, ...(n === 100 && r.status !== "completed" ? { status: "completed" } : {}) });
  };

  return (
    <li className="space-y-2 px-4 py-3">
      <div className="flex flex-wrap items-center gap-2">
        <Badge>{kindLabel(r.kind)}</Badge>
        {r.url ? (
          <a
            href={r.url}
            target="_blank"
            rel="noreferrer noopener"
            className="min-w-0 truncate text-sm font-medium hover:text-accent hover:underline"
          >
            {r.title} <ExternalLink className="inline size-3" aria-hidden />
          </a>
        ) : (
          <span className="min-w-0 truncate text-sm font-medium">{r.title}</span>
        )}
        {topicTitle ? <span className="text-xs text-muted">· {topicTitle}</span> : null}
        <Button
          variant="ghost"
          size="icon"
          className="ml-auto"
          aria-label={`Delete ${r.title}`}
          onClick={() => {
            if (window.confirm(`Delete “${r.title}”?`))
              deleteResource.mutate(r.id, { onError: (e) => toast.error(errorMessage(e)) });
          }}
        >
          <Trash2 className="size-4" />
        </Button>
      </div>
      <div className="flex flex-wrap items-center gap-3">
        <Select
          aria-label={`Status of ${r.title}`}
          value={r.status}
          onChange={(e) => patch({ status: e.target.value as ResourceStatus })}
          className="h-8 w-36 text-xs"
        >
          {RESOURCE_STATUSES.map((s) => (
            <option key={s.value} value={s.value}>
              {s.label}
            </option>
          ))}
        </Select>
        <div className="flex min-w-40 flex-1 items-center gap-2">
          <ProgressBar value={r.progress / 100} label={`${r.title} progress`} className="flex-1" />
          <Input
            aria-label={`Progress of ${r.title} (percent)`}
            type="number"
            min={0}
            max={100}
            value={progress}
            onChange={(e) => setProgress(e.target.value)}
            onBlur={saveProgress}
            onKeyDown={(e) => e.key === "Enter" && e.currentTarget.blur()}
            className="h-8 w-16 text-xs tabular-nums"
          />
          <span className="text-xs text-muted">%</span>
        </div>
        {r.kind === "problem_set" ? (
          <div className="flex items-center gap-1 text-xs text-muted">
            <Button
              size="icon"
              variant="ghost"
              className="size-7"
              aria-label={`One fewer problem solved in ${r.title}`}
              disabled={r.problems_solved <= 0}
              onClick={() => patch({ problems_solved: r.problems_solved - 1 })}
            >
              <Minus className="size-3.5" />
            </Button>
            <span className="tabular-nums" aria-live="polite">
              {r.problems_solved} solved
            </span>
            <Button
              size="icon"
              variant="ghost"
              className="size-7"
              aria-label={`One more problem solved in ${r.title}`}
              onClick={() => patch({ problems_solved: r.problems_solved + 1 })}
            >
              <Plus className="size-3.5" />
            </Button>
          </div>
        ) : null}
      </div>
    </li>
  );
}

function AddResource({ subject }: { subject: SubjectDetail }) {
  const [open, setOpen] = useState(false);
  const [kind, setKind] = useState<Resource["kind"]>("book");
  const [title, setTitle] = useState("");
  const [url, setUrl] = useState("");
  const [topicId, setTopicId] = useState("");
  const { createResource } = useLearningMutations();

  if (!open)
    return (
      <Button variant="secondary" onClick={() => setOpen(true)}>
        <Plus className="size-4" aria-hidden /> Add resource
      </Button>
    );

  function submit(e: FormEvent) {
    e.preventDefault();
    createResource.mutate(
      { subjectId: subject.id, kind, title: title.trim(), url: url.trim() || null, topic_id: topicId || null },
      {
        onSuccess: () => {
          setTitle("");
          setUrl("");
          setTopicId("");
          setOpen(false);
        },
        onError: (err) => toast.error(errorMessage(err)),
      },
    );
  }

  return (
    <form onSubmit={submit} className="grid gap-3 rounded-lg border border-border bg-surface p-4 sm:grid-cols-2">
      <Field id="r-title" label="Title" className="sm:col-span-2">
        <Input
          id="r-title"
          autoFocus
          required
          maxLength={300}
          value={title}
          onChange={(e) => setTitle(e.target.value)}
        />
      </Field>
      <Field id="r-kind" label="Kind">
        <Select id="r-kind" value={kind} onChange={(e) => setKind(e.target.value as Resource["kind"])}>
          {RESOURCE_KINDS.map((k) => (
            <option key={k.value} value={k.value}>
              {k.label}
            </option>
          ))}
        </Select>
      </Field>
      <Field id="r-topic" label="Topic">
        <Select id="r-topic" value={topicId} onChange={(e) => setTopicId(e.target.value)}>
          <option value="">Whole subject</option>
          {subject.topic_list.map((t) => (
            <option key={t.id} value={t.id}>
              {t.title}
            </option>
          ))}
        </Select>
      </Field>
      <Field id="r-url" label="Link" hint="Optional, http(s) only." className="sm:col-span-2">
        <Input
          id="r-url"
          type="url"
          maxLength={2000}
          placeholder="https://"
          value={url}
          onChange={(e) => setUrl(e.target.value)}
        />
      </Field>
      <div className="flex justify-end gap-2 sm:col-span-2">
        <Button type="button" variant="ghost" onClick={() => setOpen(false)}>
          Cancel
        </Button>
        <Button type="submit" loading={createResource.isPending} disabled={!title.trim()}>
          Add resource
        </Button>
      </div>
    </form>
  );
}
