"use client";

import { CalendarClock, ChevronRight } from "lucide-react";
import Link from "next/link";

import type { S } from "@/lib/api/client";
import { fmtRelative } from "@/lib/time";

export type PendingPlan = S["PendingPlan"];
export type ReplanCheck = S["ReplanCheckOut"];

/** Dashboard badge: a schedule proposal is waiting for review (often one that background
 * re-planning prepared after missed sessions or calendar clashes). */
export function PendingPlanBanner({ plan }: { plan: PendingPlan }) {
  const changes = `${plan.item_count} change${plan.item_count === 1 ? "" : "s"}`;
  return (
    <Link
      href="/planner"
      className="group flex items-center gap-3.5 rounded-lg border border-accent/35 bg-accent-soft/85 px-4 py-3 text-sm shadow-xs transition-all duration-150 hover:border-accent/65 hover:bg-accent-soft"
    >
      <span className="flex size-9 shrink-0 items-center justify-center rounded-md bg-surface text-accent shadow-2xs ring-1 ring-accent/20">
        <CalendarClock className="size-4.5" aria-hidden />
      </span>
      <span className="min-w-0 flex-1">
        <span className="block font-medium text-text">
          {plan.automatic ? "Your plan needs attention" : "A plan is waiting for review"}
        </span>
        <span className="block truncate text-xs text-muted">
          {plan.title} · {changes} · {plan.automatic ? "prepared" : "made"} {fmtRelative(plan.created_at)}
        </span>
      </span>
      <span className="inline-flex shrink-0 items-center gap-1 rounded-md bg-surface px-2.5 py-1 text-xs font-medium text-accent shadow-2xs transition-transform group-hover:translate-x-0.5">
        Review
        <ChevronRight className="size-3.5" aria-hidden />
      </span>
    </Link>
  );
}

/** One line for the result of "Check now". */
export function replanMessage(r: ReplanCheck): string {
  if (r.proposal_id) return "Found things to fix — a new plan is ready to review.";
  switch (r.skipped) {
    case "already_proposed":
      return "Nothing new since the last automatic plan.";
    case "user_reviewing":
      return "Finish reviewing your current plan first; it was left as it is.";
    default:
      return "All good — no missed sessions or clashes.";
  }
}
