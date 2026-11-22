import type { QueryClient } from "@tanstack/react-query";

/** Tasks, goals, sessions and calendar items all feed each other's computed numbers
 * (progress, planned vs actual, the feed, the dashboard), so a write refreshes them all. */
export function invalidatePlanning(qc: QueryClient) {
  return Promise.all(
    [
      "tasks",
      "task",
      "goals",
      "goal",
      "projects",
      "project",
      "calendar",
      "sessions",
      "dashboard",
      "activity",
      "proposals",
    ].map((k) => qc.invalidateQueries({ queryKey: [k] })),
  );
}
