import Link from "next/link";

import { Badge } from "@/components/ui/badge";
import { ProgressBar } from "@/components/ui/progress";
import { HEALTH, PRIORITY_TONE } from "@/features/shared/options";
import type { S } from "@/lib/api/client";
import { percent, titleCase } from "@/lib/utils";

export function HealthBadge({ goal }: { goal: Pick<S["GoalOut"], "health" | "expected_progress"> }) {
  if (!goal.health) return null;
  const h = HEALTH[goal.health]!;
  return (
    <Badge
      tone={h.tone}
      title={`Estimate: compares progress with the share of time elapsed (${percent(goal.expected_progress ?? 0)} expected by now).`}
    >
      {h.label}
    </Badge>
  );
}

export function healthTone(health: string | null | undefined) {
  return health === "off_track"
    ? "danger"
    : health === "at_risk"
      ? "warning"
      : health === "on_track"
        ? "success"
        : "accent";
}

export function GoalCard({ goal }: { goal: S["GoalOut"] }) {
  return (
    <Link
      href={`/goals/${goal.id}`}
      className="group block rounded-lg border border-border/90 bg-surface p-4 shadow-[var(--shadow-card)] transition-all duration-150 hover:-translate-y-0.5 hover:border-accent/45 hover:shadow-md dark:ring-1 dark:ring-inset dark:ring-white/[0.04]"
    >
      <div className="mb-3 flex items-start justify-between gap-2">
        <h3 className="text-sm leading-snug font-medium text-text transition-colors group-hover:text-accent">
          {goal.title}
        </h3>
        <span className="font-mono text-xs font-semibold text-text tabular-nums">{percent(goal.progress)}</span>
      </div>
      <ProgressBar
        value={goal.progress}
        marker={goal.expected_progress}
        tone={healthTone(goal.health)}
        label={`${goal.title} progress`}
      />
      <div className="mt-3 flex flex-wrap items-center gap-1.5">
        <HealthBadge goal={goal} />
        {goal.status !== "active" ? <Badge>{titleCase(goal.status)}</Badge> : null}
        {goal.priority !== "medium" ? (
          <Badge tone={PRIORITY_TONE[goal.priority]}>{titleCase(goal.priority)}</Badge>
        ) : null}
        {goal.target_date ? <span className="text-xs text-muted">Target {goal.target_date}</span> : null}
      </div>
    </Link>
  );
}
