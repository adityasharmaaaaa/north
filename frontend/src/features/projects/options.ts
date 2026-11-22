import type { Tone } from "@/components/ui/badge";

import type { ProjectStatus } from "./api";

export const PROJECT_STATUSES: { value: ProjectStatus; label: string; tone: Tone }[] = [
  { value: "idea", label: "Idea", tone: "neutral" },
  { value: "active", label: "Active", tone: "accent" },
  { value: "paused", label: "Paused", tone: "warning" },
  { value: "shipped", label: "Shipped", tone: "success" },
  { value: "archived", label: "Archived", tone: "neutral" },
];

export const STATUS_META = Object.fromEntries(PROJECT_STATUSES.map((s) => [s.value, s])) as Record<
  ProjectStatus,
  (typeof PROJECT_STATUSES)[number]
>;

/** "React, FastAPI ,, Postgres" -> ["React", "FastAPI", "Postgres"] (the server also dedupes). */
export function parseStack(text: string): string[] {
  return text
    .split(",")
    .map((s) => s.trim())
    .filter(Boolean);
}
