"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api, unwrap, type S } from "@/lib/api/client";
import { invalidatePlanning } from "@/lib/api/invalidate";

export function useGoals(query: { status?: S["GoalStatus"][]; top_level?: boolean } = {}) {
  return useQuery({
    queryKey: ["goals", query],
    queryFn: () => unwrap(api.GET("/api/v1/goals", { params: { query } })),
  });
}

export function useGoal(id: string) {
  return useQuery({
    queryKey: ["goal", id],
    enabled: !!id,
    queryFn: () => unwrap(api.GET("/api/v1/goals/{goal_id}", { params: { path: { goal_id: id } } })),
  });
}

export function useGoalMutations() {
  const qc = useQueryClient();
  const done = () => invalidatePlanning(qc);
  const path = (id: string) => ({ params: { path: { goal_id: id } } });
  return {
    create: useMutation({
      mutationFn: (body: S["GoalCreate"]) => unwrap(api.POST("/api/v1/goals", { body })),
      onSuccess: done,
    }),
    update: useMutation({
      mutationFn: ({ id, ...body }: S["GoalPatch"] & { id: string }) =>
        unwrap(api.PATCH("/api/v1/goals/{goal_id}", { ...path(id), body })),
      onSuccess: done,
    }),
    remove: useMutation({
      mutationFn: (id: string) => unwrap(api.DELETE("/api/v1/goals/{goal_id}", path(id))),
      onSuccess: done,
    }),
    addDependency: useMutation({
      mutationFn: ({ id, dependsOn }: { id: string; dependsOn: string }) =>
        unwrap(
          api.POST("/api/v1/goals/{goal_id}/dependencies", { ...path(id), body: { depends_on_goal_id: dependsOn } }),
        ),
      onSuccess: done,
    }),
    removeDependency: useMutation({
      mutationFn: ({ id, dependsOn }: { id: string; dependsOn: string }) =>
        unwrap(
          api.DELETE("/api/v1/goals/{goal_id}/dependencies/{dep_id}", {
            params: { path: { goal_id: id, dep_id: dependsOn } },
          }),
        ),
      onSuccess: done,
    }),
    createMilestone: useMutation({
      mutationFn: ({ goalId, ...body }: S["MilestoneCreate"] & { goalId: string }) =>
        unwrap(api.POST("/api/v1/goals/{goal_id}/milestones", { ...path(goalId), body })),
      onSuccess: done,
    }),
    updateMilestone: useMutation({
      mutationFn: ({ id, ...body }: S["MilestonePatch"] & { id: string }) =>
        unwrap(api.PATCH("/api/v1/milestones/{milestone_id}", { params: { path: { milestone_id: id } }, body })),
      onSuccess: done,
    }),
    removeMilestone: useMutation({
      mutationFn: (id: string) =>
        unwrap(api.DELETE("/api/v1/milestones/{milestone_id}", { params: { path: { milestone_id: id } } })),
      onSuccess: done,
    }),
    reorderMilestones: useMutation({
      mutationFn: ({ goalId, ids }: { goalId: string; ids: string[] }) =>
        unwrap(api.PUT("/api/v1/goals/{goal_id}/milestones/order", { ...path(goalId), body: { ids } })),
      onSettled: done,
    }),
  };
}
