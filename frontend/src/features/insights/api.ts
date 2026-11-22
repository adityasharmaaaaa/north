"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api, unwrap, type S } from "@/lib/api/client";

export type DailyBriefing = S["DailyBriefing"];
export type Review = S["Review"];
export type ReviewKind = "weekly" | "monthly";

export function useDailyBriefing() {
  return useQuery({
    queryKey: ["insights", "daily"],
    queryFn: () => unwrap(api.GET("/api/v1/insights/daily")),
    refetchInterval: 10 * 60_000,
  });
}

/** Writes (or rewrites) today's narrative. The facts come back with it. */
export function useWriteDaily() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () => unwrap(api.POST("/api/v1/insights/daily/narrative")),
    onSuccess: (data) => qc.setQueryData(["insights", "daily"], data),
  });
}

export function useReview(kind: ReviewKind, day: string | null) {
  return useQuery({
    queryKey: ["insights", "review", kind, day],
    queryFn: () => unwrap(api.GET("/api/v1/insights/review", { params: { query: { kind, day: day ?? undefined } } })),
  });
}

export function useReviewList() {
  return useQuery({
    queryKey: ["insights", "reviews"],
    queryFn: () => unwrap(api.GET("/api/v1/insights/reviews")),
  });
}

export function useWriteReview() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: { kind: ReviewKind; start: string }) =>
      unwrap(api.POST("/api/v1/insights/review/narrative", { body })),
    onSuccess: (data, vars) => {
      qc.setQueryData(["insights", "review", vars.kind, vars.start], data);
      return Promise.all([
        qc.invalidateQueries({ queryKey: ["insights", "reviews"] }),
        qc.invalidateQueries({ queryKey: ["insights", "review", vars.kind] }),
      ]);
    },
  });
}
