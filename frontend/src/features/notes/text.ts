import type { S } from "@/lib/api/client";

export const NOTE_KINDS: { value: S["NoteKind"]; label: string }[] = [
  { value: "quick", label: "Quick" },
  { value: "technical", label: "Technical" },
  { value: "math", label: "Maths" },
  { value: "paper", label: "Paper" },
  { value: "book", label: "Book" },
  { value: "idea", label: "Idea" },
  { value: "snippet", label: "Snippet" },
  { value: "link", label: "Link" },
  { value: "engineering", label: "Engineering" },
];

export function kindLabel(kind: S["NoteKind"]): string {
  return NOTE_KINDS.find((k) => k.value === kind)?.label ?? kind;
}

// The server marks search matches with these (see notes/schemas.py).
const MARK_START = "⟪";
const MARK_STOP = "⟫";

/** A search snippet split into plain and matched parts, so matches render as <mark>. */
export function splitMarks(snippet: string): { text: string; mark: boolean }[] {
  const out: { text: string; mark: boolean }[] = [];
  let rest = snippet;
  while (rest) {
    const start = rest.indexOf(MARK_START);
    if (start < 0) {
      out.push({ text: rest, mark: false });
      break;
    }
    if (start > 0) out.push({ text: rest.slice(0, start), mark: false });
    const stop = rest.indexOf(MARK_STOP, start + 1);
    const end = stop < 0 ? rest.length : stop;
    out.push({ text: rest.slice(start + 1, end), mark: true });
    rest = stop < 0 ? "" : rest.slice(stop + 1);
  }
  return out.filter((p) => p.text);
}

/** While the caret sits inside an unfinished `[[…`, the text typed after the brackets. */
export function linkQueryAt(text: string, caret: number): string | null {
  const before = text.slice(0, caret);
  const m = /\[\[([^[\]\n|]{0,80})$/.exec(before);
  return m ? m[1]! : null;
}

/** Completes the `[[…` before the caret with `title]]`, replacing what was typed. */
export function insertLink(text: string, caret: number, title: string): { text: string; caret: number } {
  const query = linkQueryAt(text, caret) ?? "";
  const start = caret - query.length;
  // Skip a `]]` the user already typed after the caret.
  const after = text.slice(caret).startsWith("]]") ? text.slice(caret + 2) : text.slice(caret);
  const inserted = `${title}]]`;
  return { text: text.slice(0, start) + inserted + after, caret: start + inserted.length };
}

export type FolderNode = S["FolderOut"] & { depth: number };

/** Folders in tree order (parents before children, siblings by name) with their depth. */
export function folderTree(folders: S["FolderOut"][]): FolderNode[] {
  const children = new Map<string | null, S["FolderOut"][]>();
  for (const f of folders) {
    const key = f.parent_id ?? null;
    children.set(key, [...(children.get(key) ?? []), f]);
  }
  const out: FolderNode[] = [];
  const walk = (parent: string | null, depth: number) => {
    const list = [...(children.get(parent) ?? [])].sort((a, b) => a.name.localeCompare(b.name));
    for (const f of list) {
      out.push({ ...f, depth });
      walk(f.id, depth + 1);
    }
  };
  walk(null, 0);
  return out;
}
