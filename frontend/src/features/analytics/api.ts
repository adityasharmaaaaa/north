"use client";

import { keepPreviousData, useQuery } from "@tanstack/react-query";

import { api, unwrap, type S } from "@/lib/api/client";

export type Analytics = S["AnalyticsOut"];
export type Relationship = S["Relationship"];

export function useAnalytics(weeks: number) {
  return useQuery({
    queryKey: ["analytics", weeks],
    queryFn: () => unwrap(api.GET("/api/v1/analytics", { params: { query: { weeks } } })),
    placeholderData: keepPreviousData,
  });
}
