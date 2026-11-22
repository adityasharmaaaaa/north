"use client";

import {
  ArrowLeft,
  Archive,
  ArchiveRestore,
  ExternalLink,
  Link2,
  MoreHorizontal,
  Pin,
  PinOff,
  Trash2,
} from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import { toast } from "sonner";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardBody } from "@/components/ui/card";
import { Segmented } from "@/components/ui/chart";
import { ErrorNote, Skeleton } from "@/components/ui/feedback";
import { Field, Input, Select } from "@/components/ui/input";
import { Markdown } from "@/components/ui/markdown";
import { Menu, MenuContent, MenuItem, MenuTrigger } from "@/components/ui/menu";
import { DocumentsPanel } from "@/features/knowledge/documents-panel";
import { useTagMutations, useTags } from "@/features/me/api";
import { ProjectSelect } from "@/features/projects/project-select";
import { errorMessage, type S } from "@/lib/api/client";
import { fmtRelative } from "@/lib/time";
import { cn } from "@/lib/utils";

import { useFolders, useNote, useNoteMutations, type NoteDetail, type NoteKind } from "./api";
import { LinkTextarea } from "./link-textarea";
import { folderTree, kindLabel, NOTE_KINDS } from "./text";

const AUTOSAVE_MS = 1000;

export function NoteEditorView({ id, startEditing }: { id: string; startEditing?: boolean }) {
  const { data, isLoading, error } = useNote(id);
  if (error) return <ErrorNote message={errorMessage(error)} />;
  if (isLoading || !data) {
    return (
      <div className="space-y-4">
        <Skeleton className="h-8 w-80" />
        <Skeleton className="h-96" />
      </div>
    );
  }
  // Keyed by id so moving between linked notes starts from that note's saved text.
  return <NoteEditor key={data.id} note={data} startEditing={startEditing || !data.body} />;
}

type SaveState = "saved" | "dirty" | "saving" | "error";

function NoteEditor({ note, startEditing }: { note: NoteDetail; startEditing: boolean }) {
  const router = useRouter();
  const [mode, setMode] = useState<"edit" | "preview">(startEditing ? "edit" : "preview");
  const [title, setTitle] = useState(note.title);
  const [body, setBody] = useState(note.body);
  const [state, setState] = useState<SaveState>("saved");
  const [titleError, setTitleError] = useState<string>();
  const saved = useRef({ title: note.title, body: note.body });
  const { create, update, remove } = useNoteMutations();

  const save = useCallback(() => {
    const patch: { title?: string; body?: string } = {};
    const t = title.trim().replace(/\s+/g, " ");
    if (t && t !== saved.current.title) patch.title = t;
    if (body !== saved.current.body) patch.body = body;
    if (!Object.keys(patch).length) {
      setState(t ? "saved" : "error");
      return;
    }
    setState("saving");
    update.mutate(
      { id: note.id, ...patch },
      {
        onSuccess: (n) => {
          saved.current = { title: n.title, body: n.body };
          setTitleError(undefined);
          setState("saved");
        },
        onError: (e) => {
          setState("error");
          if (patch.title) setTitleError(errorMessage(e));
          else toast.error(errorMessage(e));
        },
      },
    );
  }, [title, body, note.id, update]);

  // Autosave a moment after typing stops.
  useEffect(() => {
    const t = title.trim().replace(/\s+/g, " ");
    if (t === saved.current.title && body === saved.current.body) return;
    setState("dirty");
    const timer = setTimeout(save, AUTOSAVE_MS);
    return () => clearTimeout(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps -- `save` changes with every keystroke
  }, [title, body]);

  // Leaving the note (through a link, say) saves what the timer hasn't yet.
  const latestSave = useRef(save);
  useEffect(() => {
    latestSave.current = save;
  });
  useEffect(() => () => latestSave.current(), []);

  // Warn before leaving with unsaved text.
  useEffect(() => {
    const onUnload = (e: BeforeUnloadEvent) => {
      if (state === "dirty" || state === "saving") e.preventDefault();
    };
    window.addEventListener("beforeunload", onUnload);
    return () => window.removeEventListener("beforeunload", onUnload);
  }, [state]);

  const patch = (body: S["NotePatch"] & { id: string }) =>
    update.mutate(body, { onError: (e) => toast.error(errorMessage(e)) });

  const resolved = new Map(note.links.map((l) => [l.title.toLowerCase(), l.note]));
  const wikiLink = (target: string, label: string): ReactNode => {
    const hit = resolved.get(target.toLowerCase());
    if (hit) {
      return (
        <Link href={`/notes/${hit.id}`} className="text-accent underline decoration-accent/40 underline-offset-2">
          {label}
        </Link>
      );
    }
    return (
      <button
        type="button"
        title={`Create a note called "${target}"`}
        className="text-muted underline decoration-dashed underline-offset-2 hover:text-text"
        onClick={() =>
          create.mutate(
            { title: target },
            {
              onSuccess: (n) => router.push(`/notes/${n.id}?edit=1`),
              onError: (e) => toast.error(errorMessage(e)),
            },
          )
        }
      >
        {label}
      </button>
    );
  };

  const archived = !!note.archived_at;

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-2">
        <Link href="/notes" className="inline-flex items-center gap-1 text-xs text-muted hover:text-text">
          <ArrowLeft className="size-3.5" aria-hidden /> Notes
        </Link>
        <span className="ml-auto text-xs text-muted" role="status" aria-live="polite">
          {state === "saving"
            ? "Saving…"
            : state === "dirty"
              ? "Unsaved changes"
              : state === "error"
                ? "Not saved"
                : `Saved · edited ${fmtRelative(note.updated_at)}`}
        </span>
        <Segmented
          label="View"
          value={mode}
          onChange={setMode}
          options={[
            { value: "edit", label: "Edit" },
            { value: "preview", label: "Preview" },
          ]}
        />
        <Button
          variant="ghost"
          size="sm"
          aria-pressed={note.pinned}
          onClick={() => patch({ id: note.id, pinned: !note.pinned })}
        >
          {note.pinned ? <PinOff className="size-4" /> : <Pin className="size-4" />}
          {note.pinned ? "Unpin" : "Pin"}
        </Button>
        <Menu>
          <MenuTrigger
            aria-label="Note actions"
            className="rounded-md p-2 text-muted hover:bg-surface-2 hover:text-text"
          >
            <MoreHorizontal className="size-4" />
          </MenuTrigger>
          <MenuContent>
            <MenuItem
              icon={archived ? <ArchiveRestore className="size-4" /> : <Archive className="size-4" />}
              onSelect={() => patch({ id: note.id, archived: !archived })}
            >
              {archived ? "Unarchive" : "Archive"}
            </MenuItem>
            <MenuItem
              danger
              icon={<Trash2 className="size-4" />}
              onSelect={() => {
                if (!confirm(`Delete "${note.title}"? Links to it will stop working.`)) return;
                remove.mutate(note.id, {
                  onSuccess: () => router.push("/notes"),
                  onError: (e) => toast.error(errorMessage(e)),
                });
              }}
            >
              Delete note
            </MenuItem>
          </MenuContent>
        </Menu>
      </div>

      {archived ? <Badge tone="warning">Archived</Badge> : null}

      <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_17rem]">
        <div className="min-w-0 space-y-3">
          <div>
            <label htmlFor="note-title" className="sr-only">
              Title
            </label>
            <input
              id="note-title"
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              maxLength={200}
              aria-invalid={!!titleError || !title.trim()}
              aria-describedby={titleError ? "note-title-error" : undefined}
              className="w-full rounded-md bg-transparent px-1 font-display text-2xl font-medium tracking-tight outline-none focus-visible:ring-2 focus-visible:ring-ring/30"
            />
            {titleError ? (
              <p id="note-title-error" role="alert" className="px-1 text-xs text-danger">
                {titleError}
              </p>
            ) : null}
          </div>
          {mode === "edit" ? (
            <LinkTextarea
              id="note-body"
              aria-label="Note text (markdown)"
              value={body}
              onChange={setBody}
              excludeId={note.id}
              placeholder={"Write in markdown. [[ links a note, $x^2$ is maths, ``` starts code."}
              className="min-h-[60vh]"
              onKeyDown={(e) => {
                if ((e.metaKey || e.ctrlKey) && e.key === "s") {
                  e.preventDefault();
                  save();
                }
              }}
            />
          ) : (
            <Card>
              <CardBody className="min-h-[40vh]">
                {body.trim() ? (
                  <Markdown source={body} wikiLink={wikiLink} />
                ) : (
                  <p className="text-sm text-muted">
                    Empty note.{" "}
                    <button type="button" className="text-accent hover:underline" onClick={() => setMode("edit")}>
                      Start writing
                    </button>
                  </p>
                )}
              </CardBody>
            </Card>
          )}
        </div>
        <NoteSidebar note={note} onPatch={patch} />
      </div>
    </div>
  );
}

function NoteSidebar({
  note,
  onPatch,
}: {
  note: NoteDetail;
  onPatch: (body: S["NotePatch"] & { id: string }) => void;
}) {
  const folders = useFolders();
  const tags = useTags();
  const tagMutations = useTagMutations();
  const [url, setUrl] = useState(note.url ?? "");
  const [newTag, setNewTag] = useState("");
  const tagIds = note.tags.map((t) => t.id);

  const toggleTag = (id: string) =>
    onPatch({ id: note.id, tag_ids: tagIds.includes(id) ? tagIds.filter((t) => t !== id) : [...tagIds, id] });

  return (
    <aside className="space-y-5" aria-label="Note details">
      <div className="space-y-3">
        <Field id="note-kind" label="Kind">
          <Select
            id="note-kind"
            value={note.kind}
            onChange={(e) => onPatch({ id: note.id, kind: e.target.value as NoteKind })}
          >
            {NOTE_KINDS.map((k) => (
              <option key={k.value} value={k.value}>
                {k.label}
              </option>
            ))}
          </Select>
        </Field>
        <Field id="note-folder" label="Folder">
          <Select
            id="note-folder"
            value={note.folder_id ?? ""}
            onChange={(e) => onPatch({ id: note.id, folder_id: e.target.value || null })}
          >
            <option value="">No folder</option>
            {folderTree(folders.data ?? []).map((f) => (
              <option key={f.id} value={f.id}>
                {"  ".repeat(f.depth)}
                {f.name}
              </option>
            ))}
          </Select>
        </Field>
        <Field
          id="note-project"
          label="Project"
          hint={note.kind === "engineering" ? "Engineering notes form the project's journal." : undefined}
        >
          <ProjectSelect
            id="note-project"
            value={note.project_id ?? ""}
            onChange={(v) => onPatch({ id: note.id, project_id: v || null })}
          />
        </Field>
        <Field id="note-url" label="Source link">
          <div className="flex gap-1">
            <Input
              id="note-url"
              type="url"
              inputMode="url"
              placeholder="https://"
              value={url}
              onChange={(e) => setUrl(e.target.value)}
              onBlur={() => url !== (note.url ?? "") && onPatch({ id: note.id, url: url || null })}
            />
            {note.url ? (
              <a
                href={note.url}
                target="_blank"
                rel="noreferrer noopener"
                aria-label="Open source link"
                className="inline-flex size-9 shrink-0 items-center justify-center rounded-md text-muted hover:bg-surface-2 hover:text-text"
              >
                <ExternalLink className="size-4" />
              </a>
            ) : null}
          </div>
        </Field>
        <div>
          <p className="mb-1.5 text-xs font-medium text-muted">Tags</p>
          <div className="flex flex-wrap gap-1.5">
            {tags.data?.map((t) => {
              const on = tagIds.includes(t.id);
              return (
                <button
                  key={t.id}
                  type="button"
                  aria-pressed={on}
                  onClick={() => toggleTag(t.id)}
                  className={cn(
                    "rounded-full border px-2 py-0.5 text-xs",
                    on ? "border-accent bg-accent-soft text-accent" : "border-border text-muted hover:text-text",
                  )}
                >
                  #{t.name}
                </button>
              );
            })}
          </div>
          <form
            className="mt-2"
            onSubmit={(e) => {
              e.preventDefault();
              const name = newTag.trim();
              if (!name) return;
              tagMutations.create.mutate(
                { name },
                {
                  onSuccess: (t) => {
                    setNewTag("");
                    onPatch({ id: note.id, tag_ids: [...tagIds, t.id] });
                  },
                  onError: (err) => toast.error(errorMessage(err)),
                },
              );
            }}
          >
            <Input
              aria-label="New tag"
              placeholder="New tag, then Enter"
              value={newTag}
              onChange={(e) => setNewTag(e.target.value)}
              maxLength={40}
              className="h-8 text-xs"
            />
          </form>
        </div>
      </div>

      <RefList title="Links" empty="Type [[ to link another note.">
        {note.links.map((l) =>
          l.note ? (
            <li key={l.title}>
              <Link href={`/notes/${l.note.id}`} className="flex items-center gap-1.5 hover:text-accent">
                <Link2 className="size-3.5 shrink-0 text-muted" aria-hidden />
                <span className="truncate">{l.note.title}</span>
              </Link>
            </li>
          ) : (
            <li key={l.title} className="flex items-center gap-1.5 text-muted" title="No note with this title yet">
              <Link2 className="size-3.5 shrink-0" aria-hidden />
              <span className="truncate">{l.title}</span>
              <span className="ml-auto shrink-0 text-[10px]">missing</span>
            </li>
          ),
        )}
      </RefList>
      <RefList title="Backlinks" empty="No notes link here yet.">
        {note.backlinks.map((b) => (
          <li key={b.id}>
            <Link href={`/notes/${b.id}`} className="block truncate hover:text-accent">
              {b.title}
            </Link>
          </li>
        ))}
      </RefList>
      <RefList title="Related" empty="Notes sharing tags, links or ideas show here.">
        {note.related.map((r) => (
          <li key={r.id} className="flex items-center gap-2">
            <Link href={`/notes/${r.id}`} className="min-w-0 truncate hover:text-accent">
              {r.title}
            </Link>
            <span className="ml-auto shrink-0 text-[10px] text-muted">
              {[
                r.linked ? "linked" : null,
                r.shared_tags ? `${r.shared_tags} tag${r.shared_tags > 1 ? "s" : ""}` : null,
                r.similar ? "similar" : null,
              ]
                .filter(Boolean)
                .join(" · ")}
            </span>
          </li>
        ))}
      </RefList>
      <DocumentsPanel links={{ note_id: note.id }} />
      <p className="text-[11px] text-muted">
        {kindLabel(note.kind)} note · created {fmtRelative(note.created_at)}
      </p>
    </aside>
  );
}

function RefList({ title, empty, children }: { title: string; empty: string; children: ReactNode[] }) {
  return (
    <section>
      <h2 className="mb-1.5 text-xs font-medium text-muted">{title}</h2>
      {children.length ? (
        <ul className="space-y-1 text-sm">{children}</ul>
      ) : (
        <p className="text-xs text-muted">{empty}</p>
      )}
    </section>
  );
}
