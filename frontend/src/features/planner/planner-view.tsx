"use client";

import { AlertTriangle, CalendarCheck, Check, RefreshCw, Sparkles, X } from "lucide-react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useState } from "react";
import { toast } from "sonner";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { EmptyState, ErrorNote, PageHeader, Skeleton } from "@/components/ui/feedback";
import { Field, Select } from "@/components/ui/input";
import { useGoal } from "@/features/goals/api";
import { useProject } from "@/features/projects/api";
import { useTimezone } from "@/features/me/api";
import { ApiError, errorMessage } from "@/lib/api/client";
import { fmtDate, fmtRelative, fmtTime } from "@/lib/time";
import { cn, minutesLabel, titleCase } from "@/lib/utils";

import { usePlannerMutations, useProposal, useProposals, type Proposal, type ProposalItem } from "./api";
import { replanMessage } from "./pending-plan";
import { CommandBox } from "./command-box";
import { groupByDay, itemMinutes } from "./group";
import { WhatIfPanel } from "./what-if";

const STATUS_TONE = { pending: "accent", approved: "success", rejected: "neutral", superseded: "neutral" } as const;

export function PlannerView() {
  const params = useSearchParams();
  const router = useRouter();
  const goalId = params.get("goal");
  const goal = useGoal(goalId ?? "");
  const projectId = goalId ? null : params.get("project");
  const project = useProject(projectId);
  const [days, setDays] = useState(7);
  const [selected, setSelected] = useState<string | null>(null);
  const list = useProposals();
  const pendingId = list.data?.find((p) => p.status === "pending")?.id;
  const currentId = selected ?? pendingId ?? null;
  const current = useProposal(currentId);
  const m = usePlannerMutations();

  const generate = () =>
    m.propose.mutate(
      { days, goal_id: goalId ?? undefined, project_id: projectId ?? undefined },
      {
        onSuccess: (p) => setSelected(p.id),
        onError: (e) => toast.error(errorMessage(e)),
      },
    );

  const checkNow = () =>
    m.replan.mutate(undefined, {
      onSuccess: (r) => {
        if (r.proposal_id) setSelected(r.proposal_id);
        toast(replanMessage(r));
      },
      onError: (e) => toast.error(errorMessage(e)),
    });

  return (
    <div className="space-y-6">
      <PageHeader
        title="Planner"
        description="Fits your open tasks into free time around your calendar. Nothing changes until you approve."
        actions={
          <Button variant="secondary" size="sm" onClick={checkNow} loading={m.replan.isPending}>
            <RefreshCw className="size-4" aria-hidden />
            Check for missed sessions
          </Button>
        }
      />

      <CommandBox onProposal={setSelected} />

      <Card>
        <CardBody className="flex flex-wrap items-end gap-4">
          <Field id="plan-days" label="Plan ahead" className="w-40">
            <Select id="plan-days" value={days} onChange={(e) => setDays(Number(e.target.value))}>
              {[1, 3, 7, 14].map((d) => (
                <option key={d} value={d}>
                  {d === 1 ? "Today" : `${d} days`}
                </option>
              ))}
            </Select>
          </Field>
          <div className="min-w-0 flex-1 text-sm text-muted">
            {goalId || projectId ? (
              <span className="inline-flex items-center gap-2">
                Only tasks from{" "}
                <span className="font-medium text-text">
                  {goalId ? (goal.data?.title ?? "this goal") : (project.data?.name ?? "this project")}
                </span>
                <button
                  className="rounded p-0.5 hover:bg-surface-2 hover:text-text"
                  aria-label="Plan all tasks instead"
                  onClick={() => router.replace("/planner")}
                >
                  <X className="size-3.5" />
                </button>
              </span>
            ) : (
              "All your to-do and in-progress tasks, by priority and deadline."
            )}
          </div>
          <Button onClick={generate} loading={m.propose.isPending}>
            <Sparkles className="size-4" aria-hidden />
            Generate plan
          </Button>
        </CardBody>
      </Card>

      {current.error ? <ErrorNote message={errorMessage(current.error)} /> : null}
      {currentId && current.isLoading ? <Skeleton className="h-64" /> : null}
      {current.data ? (
        <ProposalCard proposal={current.data} onDone={() => setSelected(current.data!.id)} />
      ) : !currentId && !list.isLoading ? (
        <EmptyState
          icon={<CalendarCheck className="size-6" />}
          title="No plan waiting for review"
          description="Generate a plan to see where your tasks could go this week."
        />
      ) : null}

      {list.data && list.data.length > 0 ? (
        <Card>
          <CardHeader title="Recent plans" />
          <CardBody className="pt-2">
            <ul className="divide-y divide-border">
              {list.data.map((p) => (
                <li key={p.id}>
                  <button
                    onClick={() => setSelected(p.id)}
                    className={cn(
                      "flex w-full items-center gap-3 rounded-md px-2 py-2 text-left text-sm hover:bg-surface-2",
                      p.id === currentId && "bg-surface-2",
                    )}
                  >
                    <span className="min-w-0 flex-1 truncate">{p.title}</span>
                    <span className="text-xs text-muted">{minutesLabel(p.total_minutes)}</span>
                    <Badge tone={STATUS_TONE[p.status]}>{titleCase(p.status)}</Badge>
                    <span className="hidden w-24 text-right text-xs text-muted sm:inline">
                      {fmtRelative(p.created_at)}
                    </span>
                  </button>
                </li>
              ))}
            </ul>
          </CardBody>
        </Card>
      ) : null}

      <WhatIfPanel />
    </div>
  );
}

function ProposalCard({ proposal: p, onDone }: { proposal: Proposal; onDone: () => void }) {
  const tz = useTimezone();
  const m = usePlannerMutations();
  const pending = p.status === "pending";
  const groups = groupByDay(p.items, tz);
  const missed = p.items.filter((i) => i.action === "mark_missed");
  const moves = p.items.filter((i) => i.action === "move");
  const accepted = p.items.filter((i) => i.action === "create" && i.accepted).length;
  const acceptedMoves = moves.filter((i) => i.accepted).length;
  const total = accepted + acceptedMoves;
  const [stale, setStale] = useState<string[] | null>(null);

  const toggle = (item: ProposalItem) =>
    m.setAccepted.mutate(
      { id: p.id, accepted: { [item.id]: !item.accepted } },
      { onError: (e) => toast.error(errorMessage(e)) },
    );
  const approve = () =>
    m.approve.mutate(p.id, {
      onSuccess: () => {
        toast.success(
          [
            accepted ? `Added ${accepted} block${accepted === 1 ? "" : "s"}` : null,
            acceptedMoves ? `moved ${acceptedMoves} session${acceptedMoves === 1 ? "" : "s"}` : null,
          ]
            .filter(Boolean)
            .join(", ") || "Applied",
        );
        onDone();
      },
      onError: (e) => {
        if (e instanceof ApiError && e.code === "proposal_stale") setStale([e.message]);
        else toast.error(errorMessage(e));
      },
    });

  return (
    <Card>
      <CardHeader
        title={<span className="font-display text-lg font-medium">{p.title}</span>}
        description={`${minutesLabel(p.total_minutes)} of focused work · ${fmtDate(p.window_start, tz)} – ${fmtDate(p.window_end, tz)}`}
        action={<Badge tone={STATUS_TONE[p.status]}>{titleCase(p.status)}</Badge>}
      />
      <CardBody className="space-y-5">
        {stale ? <ErrorNote message={stale[0]!} /> : null}

        {p.request.kind === "auto" ? (
          <p className="text-sm text-muted">
            Prepared automatically after missed sessions or changes to your calendar. Nothing changes until you approve;
            untick anything you&apos;d rather handle yourself.
          </p>
        ) : null}

        {p.warnings.length > 0 ? (
          <ul className="space-y-1.5 rounded-md border border-warning/30 bg-warning-soft px-3 py-2.5 text-sm">
            {p.warnings.map((w, i) => (
              <li key={i} className="flex gap-2 text-text">
                <AlertTriangle className="mt-0.5 size-3.5 shrink-0 text-warning" aria-hidden />
                {w.message}
              </li>
            ))}
          </ul>
        ) : null}

        {missed.length > 0 ? (
          <section>
            <h3 className="mb-2 text-xs font-medium tracking-wide text-muted uppercase">Missed, will be re-planned</h3>
            <ul className="space-y-1">
              {missed.map((i) => (
                <ItemRow key={i.id} item={i} tz={tz} pending={pending} onToggle={toggle} />
              ))}
            </ul>
          </section>
        ) : null}

        {moves.length > 0 ? (
          <section>
            <h3 className="mb-2 text-xs font-medium tracking-wide text-muted uppercase">Moved sessions</h3>
            <ul className="space-y-1">
              {moves.map((i) => (
                <ItemRow key={i.id} item={i} tz={tz} pending={pending} onToggle={toggle} />
              ))}
            </ul>
          </section>
        ) : null}

        {groups.length === 0 && moves.length === 0 ? (
          <p className="text-sm text-muted">Nothing to schedule. Every open task is already planned or done.</p>
        ) : (
          groups.map((g) => (
            <section key={g.day}>
              <div className="mb-2 flex items-baseline justify-between border-b border-border pb-1">
                <h3 className="font-display text-base">{fmtDate(`${g.day}T12:00:00Z`, "UTC", "EEEE, d MMMM")}</h3>
                <span className="text-xs text-muted">{minutesLabel(g.minutes)}</span>
              </div>
              <ul className="space-y-1">
                {g.items.map((i) => (
                  <ItemRow key={i.id} item={i} tz={tz} pending={pending} onToggle={toggle} />
                ))}
              </ul>
            </section>
          ))
        )}

        {pending ? (
          <div className="flex flex-wrap items-center justify-end gap-2 border-t border-border pt-4">
            <span className="mr-auto text-xs text-muted">Untick anything you don&apos;t want before approving.</span>
            <Button
              variant="secondary"
              onClick={() => m.reject.mutate(p.id, { onError: (e) => toast.error(errorMessage(e)) })}
              loading={m.reject.isPending}
            >
              Discard
            </Button>
            <Button onClick={approve} loading={m.approve.isPending} disabled={total === 0 && missed.length === 0}>
              <Check className="size-4" aria-hidden />
              {acceptedMoves
                ? `Approve ${total} change${total === 1 ? "" : "s"}`
                : `Approve ${accepted} block${accepted === 1 ? "" : "s"}`}
            </Button>
          </div>
        ) : p.status === "approved" ? (
          <p className="border-t border-border pt-4 text-sm text-muted">
            Applied. See it on your{" "}
            <Link href="/calendar" className="text-accent underline-offset-2 hover:underline">
              calendar
            </Link>
            .
          </p>
        ) : null}
      </CardBody>
    </Card>
  );
}

function ItemRow({
  item,
  tz,
  pending,
  onToggle,
}: {
  item: ProposalItem;
  tz: string;
  pending: boolean;
  onToggle: (i: ProposalItem) => void;
}) {
  const id = `item-${item.id}`;
  const isMissed = item.action === "mark_missed";
  const isMove = item.action === "move";
  return (
    <li
      className={cn(
        "flex items-center gap-3 rounded-md px-2 py-1.5 text-sm transition-colors hover:bg-surface-2",
        !item.accepted && "opacity-50",
      )}
    >
      <input
        id={id}
        type="checkbox"
        className="size-4 accent-[var(--accent)]"
        checked={item.accepted}
        disabled={!pending}
        onChange={() => onToggle(item)}
      />
      <label htmlFor={id} className={cn("shrink-0 text-muted tabular-nums", isMove ? "w-44" : "w-28")}>
        {item.start_at && item.end_at
          ? isMove && item.from_start_at
            ? `${fmtDate(item.from_start_at, tz, "EEE HH:mm")} → ${fmtDate(item.start_at, tz, "EEE HH:mm")}`
            : isMissed
              ? fmtDate(item.start_at, tz, "EEE HH:mm")
              : `${fmtTime(item.start_at, tz)}–${fmtTime(item.end_at, tz)}`
          : null}
      </label>
      <div className="min-w-0 flex-1">
        <p className={cn("truncate", isMissed && "line-through decoration-muted")}>{item.task?.title ?? "Task"}</p>
        <p className="truncate text-xs text-muted">
          {item.goal ? `${item.goal.title} · ` : ""}
          {item.reason}
        </p>
      </div>
      {!isMissed ? <span className="text-xs text-muted tabular-nums">{minutesLabel(itemMinutes(item))}</span> : null}
    </li>
  );
}
