"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api, unwrap, type S } from "@/lib/api/client";

export type JournalDay = S["JournalDay"];
export type JournalIn = S["JournalIn"];

export function useJournalDay(day: string) {
  return useQuery({
    queryKey: ["journal", "day", day],
    queryFn: () => unwrap(api.GET("/api/v1/journal/{day}", { params: { path: { day } } })),
  });
}

export function useJournalList(limit = 60) {
  return useQuery({
    queryKey: ["journal", "list", limit],
    queryFn: () => unwrap(api.GET("/api/v1/journal", { params: { query: { limit } } })),
  });
}

export function useJournalInsights(days = 30) {
  return useQuery({
    queryKey: ["journal", "insights", days],
    queryFn: () => unwrap(api.GET("/api/v1/journal/insights", { params: { query: { days } } })),
  });
}

/** Saves the whole entry for a day (an absolute PUT). */
export function useSaveJournal() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ day, ...body }: JournalIn & { day: string }) =>
      unwrap(api.PUT("/api/v1/journal/{day}", { params: { path: { day } }, body })),
    onSuccess: (data) => {
      qc.setQueryData(["journal", "day", data.entry.day], data);
      return Promise.all(["journal", "dashboard"].map((k) => qc.invalidateQueries({ queryKey: [k] })));
    },
  });
}
