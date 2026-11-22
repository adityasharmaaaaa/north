"use client";

import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api, unwrap, type S } from "@/lib/api/client";
import type { operations } from "@/lib/api/schema";
import { invalidatePlanning } from "@/lib/api/invalidate";

export type TaskQuery = NonNullable<operations["list_tasks_api_v1_tasks_get"]["parameters"]["query"]>;

export function useTasks(query: TaskQuery, enabled = true) {
  return useQuery({
    queryKey: ["tasks", query],
    queryFn: () => unwrap(api.GET("/api/v1/tasks", { params: { query } })),
    placeholderData: keepPreviousData,
    enabled,
  });
}

export function useTask(id: string | null) {
  return useQuery({
    queryKey: ["task", id],
    queryFn: () => unwrap(api.GET("/api/v1/tasks/{task_id}", { params: { path: { task_id: id! } } })),
    enabled: !!id,
  });
}

export function useTaskHistory(from: string, to: string) {
  return useQuery({
    queryKey: ["tasks", "history", from, to],
    queryFn: () => unwrap(api.GET("/api/v1/tasks/history", { params: { query: { from, to } } })),
  });
}

export function useTaskMutations() {
  const qc = useQueryClient();
  const done = () => invalidatePlanning(qc);
  const path = (id: string) => ({ params: { path: { task_id: id } } });
  return {
    create: useMutation({
      mutationFn: (body: S["TaskCreate"]) => unwrap(api.POST("/api/v1/tasks", { body })),
      onSuccess: done,
    }),
    update: useMutation({
      mutationFn: ({ id, ...body }: S["TaskPatch"] & { id: string }) =>
        unwrap(api.PATCH("/api/v1/tasks/{task_id}", { ...path(id), body })),
      onSuccess: done,
    }),
    remove: useMutation({
      mutationFn: (id: string) => unwrap(api.DELETE("/api/v1/tasks/{task_id}", path(id))),
      onSuccess: done,
    }),
    move: useMutation({
      mutationFn: ({ id, ...body }: S["TaskMove"] & { id: string }) =>
        unwrap(api.POST("/api/v1/tasks/{task_id}/move", { ...path(id), body })),
      onSettled: done,
    }),
    addDependency: useMutation({
      mutationFn: ({ id, dependsOn }: { id: string; dependsOn: string }) =>
        unwrap(
          api.POST("/api/v1/tasks/{task_id}/dependencies", { ...path(id), body: { depends_on_task_id: dependsOn } }),
        ),
      onSuccess: done,
    }),
    removeDependency: useMutation({
      mutationFn: ({ id, dependsOn }: { id: string; dependsOn: string }) =>
        unwrap(
          api.DELETE("/api/v1/tasks/{task_id}/dependencies/{dep_id}", {
            params: { path: { task_id: id, dep_id: dependsOn } },
          }),
        ),
      onSuccess: done,
    }),
    schedule: useMutation({
      mutationFn: ({ id, ...body }: S["ScheduleIn"] & { id: string }) =>
        unwrap(api.POST("/api/v1/tasks/{task_id}/sessions", { ...path(id), body })),
      onSuccess: done,
    }),
    logTime: useMutation({
      mutationFn: ({ id, ...body }: S["LogIn"] & { id: string }) =>
        unwrap(api.POST("/api/v1/tasks/{task_id}/sessions/log", { ...path(id), body })),
      onSuccess: done,
    }),
  };
}

export function useSessionMutations() {
  const qc = useQueryClient();
  const done = () => invalidatePlanning(qc);
  return {
    update: useMutation({
      mutationFn: ({ id, ...body }: S["SessionPatch"] & { id: string }) =>
        unwrap(api.PATCH("/api/v1/sessions/{session_id}", { params: { path: { session_id: id } }, body })),
      onSuccess: done,
    }),
    remove: useMutation({
      mutationFn: (id: string) =>
        unwrap(api.DELETE("/api/v1/sessions/{session_id}", { params: { path: { session_id: id } } })),
      onSuccess: done,
    }),
  };
}

export function useReviewSessions() {
  return useQuery({
    queryKey: ["sessions", "review"],
    queryFn: () => unwrap(api.GET("/api/v1/sessions", { params: { query: { needs_review: true } } })),
  });
}
