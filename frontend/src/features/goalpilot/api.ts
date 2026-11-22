"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api, unwrap, type S } from "@/lib/api/client";
import { invalidatePlanning } from "@/lib/api/invalidate";

export type Draft = S["DraftOut"];
export type Plan = S["DraftPlan-Output"];
export type PlanMilestone = Plan["milestones"][number];
export type PlanTask = PlanMilestone["tasks"][number];

export function useAiStatus() {
  return useQuery({
    queryKey: ["goalpilot-status"],
    staleTime: 5 * 60_000,
    queryFn: () => unwrap(api.GET("/api/v1/goalpilot/status")),
  });
}

export function useDrafts() {
  return useQuery({
    queryKey: ["goal-drafts"],
    queryFn: () => unwrap(api.GET("/api/v1/goalpilot/drafts", { params: { query: { limit: 10 } } })),
  });
}

export function useDraft(id: string | null | undefined) {
  return useQuery({
    queryKey: ["goal-draft", id],
    enabled: !!id,
    queryFn: () => unwrap(api.GET("/api/v1/goalpilot/drafts/{draft_id}", { params: { path: { draft_id: id! } } })),
  });
}

export function useDraftMutations() {
  const qc = useQueryClient();
  const path = (id: string) => ({ params: { path: { draft_id: id } } });
  const store = (d: Draft) => {
    qc.setQueryData(["goal-draft", d.id], d);
    return qc.invalidateQueries({ queryKey: ["goal-drafts"] });
  };
  return {
    decompose: useMutation({
      mutationFn: (body: S["DecomposeRequest"]) => unwrap(api.POST("/api/v1/goalpilot/drafts", { body })),
      onSuccess: store,
    }),
    save: useMutation({
      mutationFn: ({ id, plan }: { id: string; plan: Plan }) =>
        unwrap(api.PUT("/api/v1/goalpilot/drafts/{draft_id}/plan", { ...path(id), body: plan })),
      onSuccess: store,
    }),
    approve: useMutation({
      mutationFn: ({ id, ...body }: { id: string } & S["ApproveDraft"]) =>
        unwrap(api.POST("/api/v1/goalpilot/drafts/{draft_id}/approve", { ...path(id), body })),
      onSuccess: async (d) => {
        await store(d);
        await invalidatePlanning(qc);
      },
    }),
    discard: useMutation({
      mutationFn: (id: string) => unwrap(api.POST("/api/v1/goalpilot/drafts/{draft_id}/discard", path(id))),
      onSuccess: store,
    }),
  };
}
