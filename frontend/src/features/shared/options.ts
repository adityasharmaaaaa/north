import type { S } from "@/lib/api/client";
import type { Tone } from "@/components/ui/badge";

export const PRIORITIES: S["Priority"][] = ["critical", "high", "medium", "low"];
export const TASK_STATUSES: S["TaskStatus"][] = ["backlog", "todo", "in_progress", "blocked", "completed", "archived"];
export const BOARD_COLUMNS: S["TaskStatus"][] = ["backlog", "todo", "in_progress", "blocked", "completed"];
export const HORIZONS: S["GoalHorizon"][] = ["life", "annual", "quarterly", "monthly", "weekly", "daily"];
export const GOAL_STATUSES: S["GoalStatus"][] = ["draft", "active", "paused", "completed", "abandoned"];
export const MILESTONE_STATUSES: S["MilestoneStatus"][] = ["pending", "in_progress", "completed", "skipped"];

export const PRIORITY_TONE: Record<S["Priority"], Tone> = {
  critical: "danger",
  high: "warning",
  medium: "accent",
  low: "neutral",
};

export const HEALTH: Record<string, { label: string; tone: Tone }> = {
  on_track: { label: "On track", tone: "success" },
  at_risk: { label: "At risk", tone: "warning" },
  off_track: { label: "Off track", tone: "danger" },
};

export const SESSION_TONE: Record<S["SessionStatus"], Tone> = {
  planned: "accent",
  in_progress: "accent",
  completed: "success",
  partial: "warning",
  missed: "danger",
  skipped: "neutral",
};

export const RECURRENCE_PRESETS: { value: string; label: string }[] = [
  { value: "", label: "Does not repeat" },
  { value: "FREQ=DAILY", label: "Daily" },
  { value: "FREQ=WEEKLY;BYDAY=MO,TU,WE,TH,FR", label: "Every weekday" },
  { value: "FREQ=WEEKLY", label: "Weekly" },
  { value: "FREQ=WEEKLY;INTERVAL=2", label: "Every 2 weeks" },
  { value: "FREQ=MONTHLY", label: "Monthly" },
  { value: "FREQ=YEARLY", label: "Yearly" },
];

export function recurrenceLabel(rule: string | null | undefined): string | null {
  if (!rule) return null;
  return RECURRENCE_PRESETS.find((p) => p.value === rule)?.label ?? rule;
}
