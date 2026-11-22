import type { S } from "@/lib/api/client";

export type Columns = Record<string, S["TaskOut"][]>;

export function groupByStatus(tasks: S["TaskOut"][], statuses: readonly string[]): Columns {
  const cols: Columns = Object.fromEntries(statuses.map((s) => [s, []]));
  for (const t of tasks) cols[t.status]?.push(t);
  for (const s of statuses) cols[s]!.sort((a, b) => (a.sort_key < b.sort_key ? -1 : a.sort_key > b.sort_key ? 1 : 0));
  return cols;
}

export function findColumn(cols: Columns, id: string): string | undefined {
  if (id.startsWith("col:")) return id.slice(4);
  return Object.keys(cols).find((s) => cols[s]!.some((t) => t.id === id));
}

export interface Placement {
  columns: Columns;
  status: string;
  afterId: string | null;
  beforeId: string | null;
}

/** Where a dragged card lands: the new columns plus the neighbours the API needs. */
export function placeCard(cols: Columns, activeId: string, overId: string): Placement | null {
  const from = findColumn(cols, activeId);
  const to = findColumn(cols, overId);
  if (!from || !to) return null;
  const source = [...cols[from]!];
  const index = source.findIndex((t) => t.id === activeId);
  if (index < 0) return null;
  const [card] = source.splice(index, 1);
  const target = from === to ? source : [...cols[to]!];
  let at = overId.startsWith("col:") ? target.length : target.findIndex((t) => t.id === overId);
  if (at < 0) at = target.length;
  // Dragging downward within a column lands after the card it was dropped on.
  if (from === to && !overId.startsWith("col:")) {
    const overIndex = cols[from]!.findIndex((t) => t.id === overId);
    if (overIndex > index) at = overIndex;
  }
  target.splice(at, 0, { ...card!, status: to as S["TaskStatus"] });
  const columns = { ...cols, [from]: from === to ? target : source, [to]: target };
  return {
    columns,
    status: to,
    afterId: target[at - 1]?.id ?? null,
    beforeId: target[at + 1]?.id ?? null,
  };
}
