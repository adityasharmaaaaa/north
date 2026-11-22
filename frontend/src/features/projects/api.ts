"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api, unwrap, type S } from "@/lib/api/client";
import { invalidatePlanning } from "@/lib/api/invalidate";

export type Project = S["ProjectOut"];
export type ProjectDetail = S["ProjectDetail"];
export type ProjectStatus = S["ProjectStatus"];

export function useProjects(status?: ProjectStatus[]) {
  return useQuery({
    queryKey: ["projects", status ?? null],
    queryFn: () => unwrap(api.GET("/api/v1/projects", { params: { query: { status } } })),
  });
}

export function useProject(id: string | null) {
  return useQuery({
    queryKey: ["project", id],
    queryFn: () => unwrap(api.GET("/api/v1/projects/{project_id}", { params: { path: { project_id: id! } } })),
    enabled: !!id,
  });
}

export function useProjectMutations() {
  const qc = useQueryClient();
  // Projects label tasks and goals, so a project write refreshes them too.
  const done = () => invalidatePlanning(qc);
  const path = (id: string) => ({ params: { path: { project_id: id } } });
  return {
    create: useMutation({
      mutationFn: (body: S["ProjectCreate"]) => unwrap(api.POST("/api/v1/projects", { body })),
      onSuccess: done,
    }),
    update: useMutation({
      mutationFn: ({ id, ...body }: S["ProjectPatch"] & { id: string }) =>
        unwrap(api.PATCH("/api/v1/projects/{project_id}", { ...path(id), body })),
      onSuccess: done,
    }),
    move: useMutation({
      mutationFn: ({ id, ...body }: S["ProjectMove"] & { id: string }) =>
        unwrap(api.POST("/api/v1/projects/{project_id}/move", { ...path(id), body })),
      onSuccess: done,
    }),
    remove: useMutation({
      mutationFn: (id: string) => unwrap(api.DELETE("/api/v1/projects/{project_id}", path(id))),
      onSuccess: done,
    }),
  };
}
