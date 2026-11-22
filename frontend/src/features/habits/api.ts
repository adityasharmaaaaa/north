"use client";

import { useMutation, useQuery, useQueryClient, type QueryClient } from "@tanstack/react-query";

import { api, unwrap, type S } from "@/lib/api/client";

export type Habit = S["HabitOut"];
export type HabitSchedule = S["HabitSchedule"];

/** Habit numbers feed the dashboard and goal health, so a habit write refreshes those. */
export function invalidateHabits(qc: QueryClient) {
  return Promise.all(["habits", "dashboard", "goals", "goal"].map((k) => qc.invalidateQueries({ queryKey: [k] })));
}

export function useHabits({ days = 84, includeArchived = false } = {}) {
  return useQuery({
    queryKey: ["habits", { days, includeArchived }],
    queryFn: () =>
      unwrap(api.GET("/api/v1/habits", { params: { query: { days, include_archived: includeArchived } } })),
  });
}

export function useHabitMutations() {
  const qc = useQueryClient();
  const path = (id: string) => ({ params: { path: { habit_id: id } } });
  const done = () => invalidateHabits(qc);
  return {
    create: useMutation({
      mutationFn: (body: S["HabitCreate"]) => unwrap(api.POST("/api/v1/habits", { body })),
      onSuccess: done,
    }),
    update: useMutation({
      mutationFn: ({ id, ...body }: S["HabitPatch"] & { id: string }) =>
        unwrap(api.PATCH("/api/v1/habits/{habit_id}", { ...path(id), body })),
      onSuccess: done,
    }),
    move: useMutation({
      mutationFn: ({ id, ...body }: S["HabitMove"] & { id: string }) =>
        unwrap(api.POST("/api/v1/habits/{habit_id}/move", { ...path(id), body })),
      onSuccess: done,
    }),
    remove: useMutation({
      mutationFn: (id: string) => unwrap(api.DELETE("/api/v1/habits/{habit_id}", path(id))),
      onSuccess: done,
    }),
  };
}

/** Set a day's count. The habit list updates in place at once; the server's numbers
 * (streak, adherence) replace it when the request returns. */
export function useSetLog() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, day, count }: { id: string; day: string; count: number; today: string }) =>
      unwrap(
        api.PUT("/api/v1/habits/{habit_id}/logs/{day}", {
          params: { path: { habit_id: id, day } },
          body: { count },
        }),
      ),
    onMutate: async ({ id, day, count, today }) => {
      const patch = (h: Habit) => (h.id === id ? withCount(h, day, count, today) : h);
      await Promise.all([
        qc.cancelQueries({ queryKey: ["habits"] }),
        qc.cancelQueries({ queryKey: ["dashboard", "today"] }),
      ]);
      const snapshots = [
        ...qc.getQueriesData<unknown>({ queryKey: ["habits"] }),
        ...qc.getQueriesData<unknown>({ queryKey: ["dashboard", "today"] }),
      ];
      qc.setQueriesData<Habit[]>({ queryKey: ["habits"] }, (list) => list?.map(patch));
      qc.setQueryData<S["TodayOut"]>(["dashboard", "today"], (t) => {
        if (!t) return t;
        const habits = t.habits.habits.map(patch);
        return { ...t, habits: { ...t.habits, habits, done: habits.filter((h) => h.done_today).length } };
      });
      return { snapshots };
    },
    onError: (_e, _v, ctx) => ctx?.snapshots.forEach(([key, data]) => qc.setQueryData(key, data)),
    onSettled: () => invalidateHabits(qc),
  });
}

/** A local copy of `h` with `day` set to `count` (for optimistic updates). Streak and
 * adherence wait for the server. */
export function withCount(h: Habit, day: string, count: number, today: string): Habit {
  const days = h.days.filter((d) => d.day !== day);
  if (count > 0) days.push({ day, count });
  days.sort((a, b) => a.day.localeCompare(b.day));
  if (day !== today) return { ...h, days };
  return { ...h, days, today_count: count, done_today: count >= h.target_count };
}
