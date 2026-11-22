"use client";

import { Plus, Target, Wand2 } from "lucide-react";
import Link from "next/link";
import { useState } from "react";

import { useQuickAdd } from "@/components/shell/quick-add";
import { Button } from "@/components/ui/button";
import { EmptyState, PageHeader, Skeleton } from "@/components/ui/feedback";
import { Select } from "@/components/ui/input";
import { HORIZONS } from "@/features/shared/options";
import type { S } from "@/lib/api/client";
import { titleCase } from "@/lib/utils";

import { useGoals } from "./api";
import { GoalCard } from "./goal-bits";

export function GoalList() {
  const [status, setStatus] = useState<"open" | S["GoalStatus"]>("open");
  const { data, isLoading } = useGoals(
    status === "open" ? { status: ["active", "draft", "paused"] } : { status: [status] },
  );
  const add = useQuickAdd();

  return (
    <>
      <PageHeader
        title="GoalPilot"
        description="Goals and milestones, with progress computed from the work you finish."
        actions={
          <>
            <Select
              aria-label="Goal status"
              className="w-auto"
              value={status}
              onChange={(e) => setStatus(e.target.value as typeof status)}
            >
              <option value="open">Current</option>
              <option value="active">Active</option>
              <option value="paused">Paused</option>
              <option value="completed">Completed</option>
              <option value="abandoned">Abandoned</option>
            </Select>
            <Link
              href="/goals/pilot"
              className="inline-flex h-9 items-center gap-2 rounded-md border border-border bg-surface px-3.5 text-sm font-medium hover:bg-surface-2"
            >
              <Wand2 className="size-4" aria-hidden /> Plan with AI
            </Link>
            <Button onClick={() => add.goal()}>
              <Plus className="size-4" /> New goal
            </Button>
          </>
        }
      />
      {isLoading ? (
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
          <Skeleton className="h-32" />
          <Skeleton className="h-32" />
          <Skeleton className="h-32" />
        </div>
      ) : !data?.length ? (
        <EmptyState
          icon={<Target className="size-6" />}
          title="No goals here yet"
          description="Start with an outcome and a target date. Break it into milestones, then link tasks to it."
          action={<Button onClick={() => add.goal()}>Create a goal</Button>}
        />
      ) : (
        <div className="space-y-8">
          {HORIZONS.map((h) => {
            const goals = data.filter((g) => g.horizon === h);
            if (!goals.length) return null;
            return (
              <section key={h} aria-labelledby={`h-${h}`}>
                <h2 id={`h-${h}`} className="mb-3 text-xs font-semibold tracking-wide text-muted uppercase">
                  {titleCase(h)} <span className="font-normal">· {goals.length}</span>
                </h2>
                <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
                  {goals.map((g) => (
                    <GoalCard key={g.id} goal={g} />
                  ))}
                </div>
              </section>
            );
          })}
        </div>
      )}
    </>
  );
}
