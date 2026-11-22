"use client";

import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api, unwrap, type S } from "@/lib/api/client";
import { invalidatePlanning } from "@/lib/api/invalidate";

export type Scope = "this" | "following" | "all";

export function useFeed(start: string | null, end: string | null) {
  return useQuery({
    queryKey: ["calendar", "feed", start, end],
    queryFn: () => unwrap(api.GET("/api/v1/calendar/feed", { params: { query: { start: start!, end: end! } } })),
    enabled: !!start && !!end,
    placeholderData: keepPreviousData,
  });
}

export function useFreeTime(start: string | null, end: string | null) {
  return useQuery({
    queryKey: ["calendar", "free", start, end],
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/calendar/free-time", { params: { query: { start: start!, end: end!, min_minutes: 15 } } }),
      ),
    enabled: !!start && !!end,
    placeholderData: keepPreviousData,
  });
}

export function useEvent(id: string | null) {
  return useQuery({
    queryKey: ["calendar", "event", id],
    queryFn: () => unwrap(api.GET("/api/v1/calendar/events/{event_id}", { params: { path: { event_id: id! } } })),
    enabled: !!id,
  });
}

export function useEventMutations() {
  const qc = useQueryClient();
  const done = () => invalidatePlanning(qc);
  return {
    create: useMutation({
      mutationFn: (body: S["EventCreate"]) => unwrap(api.POST("/api/v1/calendar/events", { body })),
      onSuccess: done,
    }),
    update: useMutation({
      meta: { silent: true },
      mutationFn: ({
        id,
        scope,
        occurrenceStart,
        ...body
      }: S["EventPatch"] & { id: string; scope?: Scope; occurrenceStart?: string | null }) =>
        unwrap(
          api.PATCH("/api/v1/calendar/events/{event_id}", {
            params: {
              path: { event_id: id },
              query: { scope: scope ?? "all", occurrence_start: occurrenceStart ?? undefined },
            },
            body,
          }),
        ),
      onSettled: done,
    }),
    remove: useMutation({
      mutationFn: ({ id, scope, occurrenceStart }: { id: string; scope?: Scope; occurrenceStart?: string | null }) =>
        unwrap(
          api.DELETE("/api/v1/calendar/events/{event_id}", {
            params: {
              path: { event_id: id },
              query: { scope: scope ?? "all", occurrence_start: occurrenceStart ?? undefined },
            },
          }),
        ),
      onSuccess: done,
    }),
  };
}
