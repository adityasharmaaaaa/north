import type { S } from "@/lib/api/client";

export type WidgetId = S["Widget-Output"]["id"];

/** "hero" widgets span the full width above the stats; "panel" widgets pack in columns. */
export type WidgetKind = "hero" | "stat" | "panel";

export const WIDGET_META: Record<WidgetId, { label: string; kind: WidgetKind }> = {
  briefing: { label: "Today's briefing", kind: "hero" },
  progress: { label: "Today's progress", kind: "stat" },
  free_time: { label: "Free time left", kind: "stat" },
  focus: { label: "Focused time", kind: "stat" },
  learning: { label: "Learning hours", kind: "stat" },
  agenda: { label: "Today's agenda", kind: "panel" },
  needs_review: { label: "Sessions to review", kind: "panel" },
  overdue: { label: "Overdue", kind: "panel" },
  upcoming: { label: "Upcoming deadlines", kind: "panel" },
  habits: { label: "Habits today", kind: "panel" },
  review: { label: "Review today", kind: "panel" },
  goals: { label: "Active goals", kind: "panel" },
  projects: { label: "Active projects", kind: "panel" },
  journal: { label: "Journal", kind: "panel" },
  notes: { label: "Quick capture", kind: "panel" },
  fitness: { label: "Fitness today", kind: "panel" },
  finance: { label: "Spending this month", kind: "panel" },
};

export function visibleWidgets(layout: S["Layout-Output"], kind: WidgetKind): WidgetId[] {
  return layout.widgets.filter((w) => w.visible && WIDGET_META[w.id].kind === kind).map((w) => w.id);
}

export function moveWidget(widgets: S["Widget-Output"][], index: number, delta: -1 | 1): S["Widget-Output"][] {
  const to = index + delta;
  if (to < 0 || to >= widgets.length) return widgets;
  const next = [...widgets];
  [next[index], next[to]] = [next[to]!, next[index]!];
  return next;
}
