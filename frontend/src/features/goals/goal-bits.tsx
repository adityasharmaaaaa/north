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
      className="block rounded-lg border border-border bg-surface p-4 shadow-xs transition-colors hover:border-accent/40"
    >
      <div className="mb-3 flex items-start justify-between gap-2">
        <h3 className="text-sm leading-snug font-medium">{goal.title}</h3>
        <span className="text-sm font-semibold tabular-nums">{percent(goal.progress)}</span>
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
