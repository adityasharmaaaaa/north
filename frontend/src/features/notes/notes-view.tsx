"use client";

import {
  Archive,
  Folder as FolderIcon,
  FolderPlus,
  MoreHorizontal,
  NotebookText,
  Pin,
  Plus,
  Search,
  Sparkles,
} from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState, type FormEvent } from "react";
import { toast } from "sonner";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { EmptyState, ErrorNote, PageHeader, Skeleton } from "@/components/ui/feedback";
import { Field, Input, Select } from "@/components/ui/input";
import { Menu, MenuContent, MenuItem, MenuTrigger } from "@/components/ui/menu";
import { KnowledgeResults } from "@/features/knowledge/search-results";
import { useTags } from "@/features/me/api";
import { ProjectSelect } from "@/features/projects/project-select";
import { errorMessage } from "@/lib/api/client";
import { fmtRelative } from "@/lib/time";
import { cn } from "@/lib/utils";

import {
  useFolderMutations,
  useFolders,
  useNoteMutations,
  useNotes,
  type Folder,
  type Note,
  type NoteKind,
} from "./api";
import { folderTree, kindLabel, NOTE_KINDS, splitMarks } from "./text";

type Scope = { type: "all" } | { type: "pinned" } | { type: "archived" } | { type: "folder"; id: string };

export function NotesView() {
  const router = useRouter();
  const [scope, setScope] = useState<Scope>({ type: "all" });
  const [search, setSearch] = useState("");
  const [q, setQ] = useState("");
  const [kind, setKind] = useState<NoteKind | "">("");
  const [tagId, setTagId] = useState("");
  const [projectId, setProjectId] = useState("");
  // "By meaning": hybrid search over notes, uploaded documents and the journal.
  const [semantic, setSemantic] = useState(false);
  const tags = useTags();
  const folders = useFolders();
  const { create } = useNoteMutations();

  useEffect(() => {
    const t = setTimeout(() => setQ(search.trim()), 250);
    return () => clearTimeout(t);
  }, [search]);

  const notes = useNotes({
    q: q || undefined,
    kind: kind || undefined,
    tag_id: tagId || undefined,
    project_id: projectId || undefined,
    folder_id: scope.type === "folder" ? scope.id : undefined,
    pinned: scope.type === "pinned" ? true : undefined,
    archived: scope.type === "archived",
  });

  const newNote = () =>
    create.mutate(
      {
        kind: kind || "quick",
        folder_id: scope.type === "folder" ? scope.id : null,
        project_id: projectId || null,
      },
      {
        onSuccess: (n) => router.push(`/notes/${n.id}?edit=1`),
        onError: (e) => toast.error(errorMessage(e)),
      },
    );

  const filtered = !!(q || kind || tagId || projectId);

  return (
    <div>
      <PageHeader
        title="Notes"
        description="Your knowledge base: markdown notes linked with [[Title]], searchable in full."
        actions={
          <Button onClick={newNote} loading={create.isPending}>
            <Plus className="size-4" /> New note
          </Button>
        }
      />
      <div className="grid gap-6 lg:grid-cols-[14rem_minmax(0,1fr)]">
        <FolderNav scope={scope} onScope={setScope} folders={folders.data ?? []} />
        <div className="min-w-0 space-y-4">
          <div className="flex flex-wrap items-end gap-2">
            <div className="relative min-w-56 flex-1">
              <Search className="pointer-events-none absolute top-2.5 left-2.5 size-4 text-muted" aria-hidden />
              <Input
                type="search"
                aria-label="Search notes"
                placeholder={semantic ? "Describe what you're looking for" : 'Search: words, "a phrase", -exclude'}
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                className="pl-8"
              />
            </div>
            <Button
              variant={semantic ? "secondary" : "ghost"}
              aria-pressed={semantic}
              onClick={() => setSemantic((v) => !v)}
              title="Search by meaning across notes, documents and the journal"
            >
              <Sparkles className="size-4" /> By meaning
            </Button>
            <Select
              aria-label="Kind"
              value={kind}
              onChange={(e) => setKind(e.target.value as NoteKind | "")}
              className="w-auto"
            >
              <option value="">All kinds</option>
              {NOTE_KINDS.map((k) => (
                <option key={k.value} value={k.value}>
                  {k.label}
                </option>
              ))}
            </Select>
            <Select aria-label="Tag" value={tagId} onChange={(e) => setTagId(e.target.value)} className="w-auto">
              <option value="">All tags</option>
              {tags.data?.map((t) => (
                <option key={t.id} value={t.id}>
                  #{t.name}
                </option>
              ))}
            </Select>
            <div className="w-44">
              <label className="sr-only" htmlFor="notes-project">
                Project
              </label>
              <ProjectSelect id="notes-project" value={projectId} onChange={setProjectId} />
            </div>
          </div>

          {semantic && q ? (
            <KnowledgeResults q={q} />
          ) : notes.error ? (
            <ErrorNote message={errorMessage(notes.error)} />
          ) : notes.isLoading ? (
            <div className="space-y-2">
              {[0, 1, 2, 3].map((i) => (
                <Skeleton key={i} className="h-16" />
              ))}
            </div>
          ) : notes.data?.length ? (
            <ul className="divide-y divide-border rounded-lg border border-border bg-surface">
              {notes.data.map((n) => (
                <NoteListItem key={n.id} note={n} folders={folders.data ?? []} />
              ))}
            </ul>
          ) : (
            <EmptyState
              icon={<NotebookText className="size-6" />}
              title={filtered ? "No notes match" : scope.type === "archived" ? "Nothing archived" : "No notes here yet"}
              description={
                filtered
                  ? "Try fewer words or clear a filter."
                  : "Capture an idea, a snippet or what you read. Link notes by typing [[ and a title."
              }
              action={
                !filtered && scope.type !== "archived" ? (
                  <Button size="sm" onClick={newNote}>
                    <Plus className="size-4" /> New note
                  </Button>
                ) : undefined
              }
            />
          )}
        </div>
      </div>
    </div>
  );
}

function NoteListItem({ note, folders }: { note: Note; folders: Folder[] }) {
  const folder = note.folder_id ? folders.find((f) => f.id === note.folder_id) : undefined;
  return (
    <li>
      <Link href={`/notes/${note.id}`} className="block px-4 py-3 hover:bg-surface-2/60">
        <div className="flex items-center gap-2">
          {note.pinned ? <Pin className="size-3.5 shrink-0 text-accent" aria-label="Pinned" /> : null}
          <span className="truncate text-sm font-medium">{note.title}</span>
          <Badge className="ml-auto shrink-0">{kindLabel(note.kind)}</Badge>
        </div>
        {note.snippet ? (
          <p className="mt-1 line-clamp-2 text-xs text-muted">
            {splitMarks(note.snippet).map((p, i) =>
              p.mark ? (
                <mark key={i} className="rounded-sm bg-accent-soft px-0.5 text-text">
                  {p.text}
                </mark>
              ) : (
                <span key={i}>{p.text}</span>
              ),
            )}
          </p>
        ) : null}
        <p className="mt-1 flex flex-wrap gap-x-2 text-[11px] text-muted">
          <span>Edited {fmtRelative(note.updated_at)}</span>
          {folder ? <span>· {folder.name}</span> : null}
          {note.project ? <span>· {note.project.name}</span> : null}
          {note.tags.map((t) => (
            <span key={t.id}>#{t.name}</span>
          ))}
        </p>
      </Link>
    </li>
  );
}

function FolderNav({ scope, onScope, folders }: { scope: Scope; onScope: (s: Scope) => void; folders: Folder[] }) {
  const [editing, setEditing] = useState<{ folder?: Folder; parentId?: string | null } | null>(null);
  const { remove } = useFolderMutations();
  const item = (active: boolean) =>
    cn(
      "flex w-full items-center gap-2 rounded-md px-2 py-1.5 text-left text-sm text-muted hover:bg-surface-2 hover:text-text",
      active && "bg-surface-2 font-medium text-text",
    );

  return (
    <nav aria-label="Note folders" className="space-y-4">
      <ul className="space-y-0.5">
        <li>
          <button
            type="button"
            className={item(scope.type === "all")}
            aria-current={scope.type === "all"}
            onClick={() => onScope({ type: "all" })}
          >
            <NotebookText className="size-4" aria-hidden /> All notes
          </button>
        </li>
        <li>
          <button
            type="button"
            className={item(scope.type === "pinned")}
            aria-current={scope.type === "pinned"}
            onClick={() => onScope({ type: "pinned" })}
          >
            <Pin className="size-4" aria-hidden /> Pinned
          </button>
        </li>
        <li>
          <button
            type="button"
            className={item(scope.type === "archived")}
            aria-current={scope.type === "archived"}
            onClick={() => onScope({ type: "archived" })}
          >
            <Archive className="size-4" aria-hidden /> Archived
          </button>
        </li>
      </ul>
      <div>
        <div className="mb-1 flex items-center justify-between px-2">
          <h2 className="text-xs font-medium text-muted">Folders</h2>
          <button
            type="button"
            aria-label="New folder"
            onClick={() => setEditing({ parentId: null })}
            className="rounded p-1 text-muted hover:bg-surface-2 hover:text-text"
          >
            <FolderPlus className="size-3.5" />
          </button>
        </div>
        {folders.length ? (
          <ul className="space-y-0.5">
            {folderTree(folders).map((f) => {
              const active = scope.type === "folder" && scope.id === f.id;
              return (
                <li key={f.id} className="group flex items-center" style={{ paddingLeft: f.depth * 12 }}>
                  <button
                    type="button"
                    className={item(active)}
                    aria-current={active}
                    onClick={() => onScope({ type: "folder", id: f.id })}
                  >
                    <FolderIcon className="size-4 shrink-0" aria-hidden />
                    <span className="truncate">{f.name}</span>
                    <span className="ml-auto text-[11px] tabular-nums">{f.note_count || ""}</span>
                  </button>
                  <Menu>
                    <MenuTrigger
                      aria-label={`${f.name} folder actions`}
                      className="rounded p-1 text-muted opacity-60 group-hover:opacity-100 hover:bg-surface-2 focus-visible:opacity-100"
                    >
                      <MoreHorizontal className="size-3.5" />
                    </MenuTrigger>
                    <MenuContent>
                      <MenuItem onSelect={() => setEditing({ parentId: f.id })}>New subfolder</MenuItem>
                      <MenuItem onSelect={() => setEditing({ folder: f })}>Rename or move</MenuItem>
                      <MenuItem
                        danger
                        onSelect={() => {
                          if (!confirm(`Delete "${f.name}"? Its notes and subfolders move up a level.`)) return;
                          remove.mutate(f.id, {
                            onSuccess: () => active && onScope({ type: "all" }),
                            onError: (e) => toast.error(errorMessage(e)),
                          });
                        }}
                      >
                        Delete folder
                      </MenuItem>
                    </MenuContent>
                  </Menu>
                </li>
              );
            })}
          </ul>
        ) : (
          <p className="px-2 text-xs text-muted">No folders yet.</p>
        )}
      </div>
      {editing ? (
        <FolderDialog
          folder={editing.folder}
          parentId={editing.parentId ?? null}
          folders={folders}
          onClose={() => setEditing(null)}
        />
      ) : null}
    </nav>
  );
}

function FolderDialog({
  folder,
  parentId,
  folders,
  onClose,
}: {
  folder?: Folder;
  parentId: string | null;
  folders: Folder[];
  onClose: () => void;
}) {
  const [name, setName] = useState(folder?.name ?? "");
  const [parent, setParent] = useState(folder ? (folder.parent_id ?? "") : (parentId ?? ""));
  const [error, setError] = useState<string>();
  const { create, update } = useFolderMutations();
  const busy = create.isPending || update.isPending;

  const submit = (e: FormEvent) => {
    e.preventDefault();
    const body = { name: name.trim(), parent_id: parent || null };
    const opts = { onSuccess: onClose, onError: (err: unknown) => setError(errorMessage(err)) };
    if (folder) update.mutate({ id: folder.id, ...body }, opts);
    else create.mutate(body, opts);
  };

  return (
    <Dialog
      open
      onOpenChange={(o) => !o && onClose()}
      title={folder ? "Rename folder" : "New folder"}
      footer={
        <>
          <Button variant="ghost" onClick={onClose}>
            Cancel
          </Button>
          <Button type="submit" form="folder-form" loading={busy} disabled={!name.trim()}>
            Save
          </Button>
        </>
      }
    >
      <form id="folder-form" onSubmit={submit} className="space-y-4">
        <Field id="folder-name" label="Name" error={error}>
          <Input id="folder-name" value={name} onChange={(e) => setName(e.target.value)} maxLength={80} autoFocus />
        </Field>
        <Field id="folder-parent" label="Inside">
          <Select id="folder-parent" value={parent} onChange={(e) => setParent(e.target.value)}>
            <option value="">Top level</option>
            {folderTree(folders)
              .filter((f) => f.id !== folder?.id)
              .map((f) => (
                <option key={f.id} value={f.id}>
                  {"  ".repeat(f.depth)}
                  {f.name}
                </option>
              ))}
          </Select>
        </Field>
      </form>
    </Dialog>
  );
}
