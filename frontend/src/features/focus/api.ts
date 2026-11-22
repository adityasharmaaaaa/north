"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api, unwrap, type S } from "@/lib/api/client";
import { invalidatePlanning } from "@/lib/api/invalidate";

export function useCurrentFocus() {
  return useQuery({
    queryKey: ["focus", "current"],
    queryFn: () => unwrap(api.GET("/api/v1/focus/current")),
    // Another tab may start or stop the timer.
    refetchInterval: 60_000,
    refetchOnWindowFocus: true,
  });
}

export function useFocusSummary() {
  return useQuery({ queryKey: ["focus", "summary"], queryFn: () => unwrap(api.GET("/api/v1/focus/summary")) });
}

/** Recent finished sessions, newest first, for the history list. */
export function useFocusHistory(days = 14) {
  return useQuery({
    queryKey: ["sessions", "focus-history", days],
    queryFn: async () => {
      const start = new Date(Date.now() - days * 86_400_000).toISOString();
      const rows = await unwrap(
        api.GET("/api/v1/sessions", { params: { query: { start, status: ["completed", "partial"], limit: 200 } } }),
      );
      return [...rows].sort((a, b) => (b.actual_start_at ?? "").localeCompare(a.actual_start_at ?? ""));
    },
  });
}

export function useFocusMutations() {
  const qc = useQueryClient();
  const path = (id: string) => ({ params: { path: { session_id: id } } });
  const setCurrent = (s: S["SessionOut"] | null) => {
    qc.setQueryData(["focus", "current"], s);
  };
  const refreshAll = async () => {
    await qc.invalidateQueries({ queryKey: ["focus"] });
    await invalidatePlanning(qc);
  };
  return {
    start: useMutation({
      mutationFn: (body: S["FocusStart"]) => unwrap(api.POST("/api/v1/focus/start", { body })),
      onSuccess: async (s) => {
        setCurrent(s);
        await invalidatePlanning(qc);
      },
    }),
    pause: useMutation({
      mutationFn: (id: string) => unwrap(api.POST("/api/v1/focus/{session_id}/pause", path(id))),
      onSuccess: setCurrent,
    }),
    resume: useMutation({
      mutationFn: (id: string) => unwrap(api.POST("/api/v1/focus/{session_id}/resume", path(id))),
      onSuccess: setCurrent,
    }),
    stop: useMutation({
      mutationFn: ({ id, ...body }: S["FocusStop"] & { id: string }) =>
        unwrap(api.POST("/api/v1/focus/{session_id}/stop", { ...path(id), body })),
      onSuccess: async () => {
        setCurrent(null);
        await refreshAll();
      },
    }),
    discard: useMutation({
      mutationFn: (id: string) => unwrap(api.POST("/api/v1/focus/{session_id}/discard", path(id))),
      onSuccess: async () => {
        setCurrent(null);
        await refreshAll();
      },
    }),
  };
}

/** Heatmap, planned vs actual and attention by goal over the last `weeks` weeks. Keyed
 * under "sessions" so any session or planning write refreshes it. */
export function useFocusAnalytics(weeks: number) {
  return useQuery({
    queryKey: ["sessions", "focus-analytics", weeks],
    queryFn: () => unwrap(api.GET("/api/v1/focus/analytics", { params: { query: { weeks } } })),
  });
}
