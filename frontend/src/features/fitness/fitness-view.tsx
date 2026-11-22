"use client";

import { ChevronDown, Dumbbell, Play, Target, Trophy } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { toast } from "sonner";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { EmptyState, ErrorNote, PageHeader, Skeleton } from "@/components/ui/feedback";
import { Menu, MenuContent, MenuItem, MenuLabel, MenuSeparator, MenuTrigger } from "@/components/ui/menu";
import { TabList, TabPanel, Tabs } from "@/components/ui/tabs";
import { useTimezone } from "@/features/me/api";
import { errorMessage } from "@/lib/api/client";
import { fmtDate } from "@/lib/time";

import { useFitnessMutations, useFitnessToday, useRoutines, useWorkouts, type WorkoutSummary } from "./api";
import { trim } from "./format";
import { Library } from "./library";
import { ProgressTab } from "./progress";
import { TargetsDialog } from "./targets-dialog";
import { BodyCard, NutritionCard, RunsCard, WaterCard, WeekCard } from "./today-cards";

export function FitnessView() {
  const today = useFitnessToday();
  const [targetsOpen, setTargetsOpen] = useState(false);
  const [tab, setTab] = useState("today");

  return (
    <div className="space-y-6">
      <PageHeader
        title="Fitness"
        description="Training, runs, food, water and how your body is doing, against your weekly targets."
        actions={
          <>
            <Button variant="secondary" onClick={() => setTargetsOpen(true)}>
              <Target className="size-4" aria-hidden /> Targets
            </Button>
            <StartWorkoutMenu />
          </>
        }
      />
      {today.error ? <ErrorNote message={errorMessage(today.error)} /> : null}
      <Tabs value={tab} onValueChange={setTab}>
        <TabList
          items={[
            { value: "today", label: "Today" },
            { value: "workouts", label: "Workouts" },
            { value: "progress", label: "Progress" },
            { value: "library", label: "Routines & exercises" },
          ]}
        />
        <TabPanel value="today" className="mt-4">
          {today.data ? (
            <div className="space-y-4">
              {today.data.open_workout ? <ResumeBanner workout={today.data.open_workout} /> : null}
              <div className="grid gap-4 lg:grid-cols-3">
                <WeekCard today={today.data} />
                <NutritionCard today={today.data} />
                <WaterCard today={today.data} />
              </div>
              <div className="grid gap-4 lg:grid-cols-2">
                <RunsCard today={today.data} />
                <BodyCard today={today.data} />
              </div>
            </div>
          ) : (
            <div className="grid gap-4 lg:grid-cols-3">
              {[0, 1, 2].map((i) => (
                <Skeleton key={i} className="h-48" />
              ))}
            </div>
          )}
        </TabPanel>
        <TabPanel value="workouts" className="mt-4">
          <WorkoutHistory />
        </TabPanel>
        <TabPanel value="progress" className="mt-4">
          <ProgressTab />
        </TabPanel>
        <TabPanel value="library" className="mt-4">
          <Library />
        </TabPanel>
      </Tabs>
      <TargetsDialog open={targetsOpen} onOpenChange={setTargetsOpen} />
    </div>
  );
}

/** Start an empty workout or one from a routine, then open the logger. */
export function StartWorkoutMenu() {
  const routines = useRoutines();
  const { startWorkout } = useFitnessMutations();
  const router = useRouter();

  async function start(routineId?: string) {
    try {
      const w = await startWorkout.mutateAsync({ routine_id: routineId ?? null });
      router.push(`/fitness/workouts/${w.id}`);
    } catch (e) {
      toast.error(errorMessage(e));
    }
  }

  return (
    <Menu>
      <MenuTrigger asChild>
        <Button loading={startWorkout.isPending}>
          <Play className="size-4" aria-hidden /> Start workout <ChevronDown className="size-3.5" aria-hidden />
        </Button>
      </MenuTrigger>
      <MenuContent>
        <MenuItem onSelect={() => start()} icon={<Dumbbell className="size-4 text-muted" aria-hidden />}>
          Empty workout
        </MenuItem>
        {routines.data?.length ? (
          <>
            <MenuSeparator />
            <MenuLabel>From a routine</MenuLabel>
            {routines.data.map((r) => (
              <MenuItem key={r.id} onSelect={() => start(r.id)}>
                {r.name}
              </MenuItem>
            ))}
          </>
        ) : null}
      </MenuContent>
    </Menu>
  );
}

function ResumeBanner({ workout: w }: { workout: WorkoutSummary }) {
  return (
    <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-accent/30 bg-accent-soft px-4 py-3 text-sm">
      <span>
        <span className="font-medium">{w.name}</span> is in progress · {w.set_count} set{w.set_count === 1 ? "" : "s"}
      </span>
      <Link
        href={`/fitness/workouts/${w.id}`}
        className="inline-flex h-8 items-center rounded-md bg-accent px-2.5 text-xs text-accent-fg shadow-sm hover:opacity-90"
      >
        Resume
      </Link>
    </div>
  );
}

function WorkoutHistory() {
  const tz = useTimezone();
  const workouts = useWorkouts(60);
  if (workouts.error) return <ErrorNote message={errorMessage(workouts.error)} />;
  if (workouts.isLoading) return <Skeleton className="h-48" />;
  if (!workouts.data?.length)
    return (
      <EmptyState
        icon={<Dumbbell className="size-6" />}
        title="No workouts yet"
        description="Start one from a routine or from scratch; the next time, every set is prefilled from this one."
      />
    );
  return (
    <Card>
      <CardHeader title="Workouts" description="Most recent first" />
      <CardBody className="px-0 pb-1">
        <ul className="divide-y divide-border">
          {workouts.data.map((w) => (
            <li key={w.id}>
              <Link
                href={`/fitness/workouts/${w.id}`}
                className="flex flex-wrap items-center gap-x-4 gap-y-1 px-4 py-3 hover:bg-surface-2/60"
              >
                <span className="w-28 shrink-0 text-sm text-muted">{fmtDate(w.started_at, tz)}</span>
                <span className="min-w-0 flex-1">
                  <span className="block truncate text-sm font-medium">{w.name}</span>
                  <span className="block truncate text-xs text-muted">{w.exercise_names.join(", ") || "No sets"}</span>
                </span>
                <span className="flex shrink-0 items-center gap-2 text-xs text-muted tabular-nums">
                  {w.record_count ? (
                    <Badge tone="success">
                      <Trophy className="size-3" aria-hidden /> {w.record_count}
                    </Badge>
                  ) : null}
                  {w.set_count} sets · {trim(w.volume_kg, 0)} kg
                  {w.ended_at ? null : <Badge tone="accent">In progress</Badge>}
                </span>
              </Link>
            </li>
          ))}
        </ul>
      </CardBody>
    </Card>
  );
}
