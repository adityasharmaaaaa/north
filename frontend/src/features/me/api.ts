"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api, unwrap, type S } from "@/lib/api/client";
import { invalidatePlanning } from "@/lib/api/invalidate";

export function useMe(initialData?: S["UserOut"]) {
  return useQuery({
    queryKey: ["me"],
    queryFn: () => unwrap(api.GET("/api/v1/auth/me")),
    staleTime: 5 * 60_000,
    initialData,
  });
}

/** The user's IANA timezone; every date in the UI is shown in it. */
export function useTimezone(): string {
  return useMe().data?.timezone ?? "Asia/Kolkata";
}

export function useUpdateProfile() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: S["ProfilePatch"]) => unwrap(api.PATCH("/api/v1/me", { body })),
    onSuccess: (user) => {
      qc.setQueryData(["me"], user);
      return invalidatePlanning(qc);
    },
  });
}

export function useSettings() {
  return useQuery({ queryKey: ["settings"], queryFn: () => unwrap(api.GET("/api/v1/me/settings")) });
}

export function useUpdateSettings() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: S["SettingsPatch"]) => unwrap(api.PATCH("/api/v1/me/settings", { body })),
    onSuccess: (s) => qc.setQueryData(["settings"], s),
  });
}

export function useAvailability() {
  return useQuery({ queryKey: ["availability"], queryFn: () => unwrap(api.GET("/api/v1/me/availability")) });
}

export function useSaveAvailability() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (windows: S["AvailabilityWindowIn"][]) =>
      unwrap(api.PUT("/api/v1/me/availability", { body: { windows } })),
    onSuccess: (rows) => {
      qc.setQueryData(["availability"], rows);
      return invalidatePlanning(qc);
    },
  });
}

export function useAreas() {
  return useQuery({ queryKey: ["areas"], queryFn: () => unwrap(api.GET("/api/v1/areas")) });
}

export function useAreaMutations() {
  const qc = useQueryClient();
  const done = () => qc.invalidateQueries({ queryKey: ["areas"] });
  return {
    create: useMutation({
      mutationFn: (body: S["AreaIn"]) => unwrap(api.POST("/api/v1/areas", { body })),
      onSuccess: done,
    }),
    update: useMutation({
      mutationFn: ({ id, ...body }: S["AreaPatch"] & { id: string }) =>
        unwrap(api.PATCH("/api/v1/areas/{area_id}", { params: { path: { area_id: id } }, body })),
      onSuccess: done,
    }),
    remove: useMutation({
      mutationFn: (id: string) => unwrap(api.DELETE("/api/v1/areas/{area_id}", { params: { path: { area_id: id } } })),
      onSuccess: done,
    }),
  };
}

export function useTags() {
  return useQuery({ queryKey: ["tags"], queryFn: () => unwrap(api.GET("/api/v1/tags")) });
}

export function useTagMutations() {
  const qc = useQueryClient();
  const done = () => qc.invalidateQueries({ queryKey: ["tags"] });
  return {
    create: useMutation({
      mutationFn: (body: S["TagIn"]) => unwrap(api.POST("/api/v1/tags", { body })),
      onSuccess: done,
    }),
    remove: useMutation({
      mutationFn: (id: string) => unwrap(api.DELETE("/api/v1/tags/{tag_id}", { params: { path: { tag_id: id } } })),
      onSuccess: done,
    }),
  };
}

export async function logout() {
  await api.POST("/api/v1/auth/logout");
  // Full navigation on purpose: it drops every cached query of the old session.
  // eslint-disable-next-line @next/next/no-location-assign-relative-destination
  window.location.href = "/login";
}
