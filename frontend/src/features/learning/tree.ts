/** Pure helpers for the topic tree: nesting the flat list the API returns, and turning a
 * drag or an indent/outdent into the `{ parent_topic_id, after_id, before_id }` move the API
 * expects. No React, so they are easy to test. */

export interface TreeTopic {
  id: string;
  parent_topic_id: string | null;
  position: string;
}

export interface Node<T extends TreeTopic> {
  topic: T;
  depth: number;
  children: Node<T>[];
}

export interface TopicMoveBody {
  parent_topic_id: string | null;
  after_id?: string | null;
  before_id?: string | null;
}

const byPosition = <T extends TreeTopic>(a: T, b: T) =>
  a.position < b.position ? -1 : a.position > b.position ? 1 : a.id < b.id ? -1 : a.id > b.id ? 1 : 0;

/** Nest a flat list. A topic whose parent is missing is shown at the top level. */
export function buildTree<T extends TreeTopic>(topics: T[]): Node<T>[] {
  const ids = new Set(topics.map((t) => t.id));
  const kids = new Map<string | null, T[]>();
  for (const t of [...topics].sort(byPosition)) {
    const parent = t.parent_topic_id && ids.has(t.parent_topic_id) ? t.parent_topic_id : null;
    kids.set(parent, [...(kids.get(parent) ?? []), t]);
  }
  const walk = (parent: string | null, depth: number): Node<T>[] =>
    (kids.get(parent) ?? []).map((topic) => ({ topic, depth, children: walk(topic.id, depth + 1) }));
  return walk(null, 0);
}

/** Depth-first list of the nodes that are visible (children of collapsed nodes hidden). */
export function visibleNodes<T extends TreeTopic>(
  tree: Node<T>[],
  collapsed: ReadonlySet<string> = new Set(),
): Node<T>[] {
  const out: Node<T>[] = [];
  const walk = (nodes: Node<T>[]) => {
    for (const n of nodes) {
      out.push(n);
      if (!collapsed.has(n.topic.id)) walk(n.children);
    }
  };
  walk(tree);
  return out;
}

function siblingsOf<T extends TreeTopic>(topics: T[], parent: string | null): T[] {
  return topics.filter((t) => t.parent_topic_id === parent).sort(byPosition);
}

/** Drop `activeId` onto `overId`'s slot among the same siblings (sortable list semantics:
 * moving down places it after the target, moving up places it before). Returns null when
 * the two aren't siblings or nothing changes. */
export function reorderMove<T extends TreeTopic>(topics: T[], activeId: string, overId: string): TopicMoveBody | null {
  if (activeId === overId) return null;
  const active = topics.find((t) => t.id === activeId);
  const over = topics.find((t) => t.id === overId);
  if (!active || !over || active.parent_topic_id !== over.parent_topic_id) return null;
  const sibs = siblingsOf(topics, active.parent_topic_id);
  const from = sibs.findIndex((t) => t.id === activeId);
  const to = sibs.findIndex((t) => t.id === overId);
  return from < to
    ? { parent_topic_id: active.parent_topic_id, after_id: overId }
    : { parent_topic_id: active.parent_topic_id, before_id: overId };
}

/** Move one step up/down among siblings (keyboard and menu alternative to dragging). */
export function stepMove<T extends TreeTopic>(topics: T[], id: string, dir: -1 | 1): TopicMoveBody | null {
  const t = topics.find((x) => x.id === id);
  if (!t) return null;
  const sibs = siblingsOf(topics, t.parent_topic_id);
  const i = sibs.findIndex((x) => x.id === id);
  const neighbour = sibs[i + dir];
  if (!neighbour) return null;
  return dir === 1
    ? { parent_topic_id: t.parent_topic_id, after_id: neighbour.id }
    : { parent_topic_id: t.parent_topic_id, before_id: neighbour.id };
}

/** Make the topic a subtopic of the sibling just above it (placed last). */
export function indentMove<T extends TreeTopic>(topics: T[], id: string): TopicMoveBody | null {
  const t = topics.find((x) => x.id === id);
  if (!t) return null;
  const sibs = siblingsOf(topics, t.parent_topic_id);
  const above = sibs[sibs.findIndex((x) => x.id === id) - 1];
  if (!above) return null;
  const lastChild = siblingsOf(topics, above.id).at(-1);
  return { parent_topic_id: above.id, after_id: lastChild?.id ?? null };
}

/** Move the topic up one level, directly after its current parent. */
export function outdentMove<T extends TreeTopic>(topics: T[], id: string): TopicMoveBody | null {
  const t = topics.find((x) => x.id === id);
  const parent = t?.parent_topic_id ? topics.find((x) => x.id === t.parent_topic_id) : undefined;
  if (!t || !parent) return null;
  return { parent_topic_id: parent.parent_topic_id, after_id: parent.id };
}

/** Ids of a topic and everything under it (it can't become its own ancestor). */
export function subtreeIds<T extends TreeTopic>(topics: T[], id: string): Set<string> {
  const out = new Set([id]);
  let grew = true;
  while (grew) {
    grew = false;
    for (const t of topics) {
      if (t.parent_topic_id && out.has(t.parent_topic_id) && !out.has(t.id)) {
        out.add(t.id);
        grew = true;
      }
    }
  }
  return out;
}
