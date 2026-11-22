"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api, unwrap, type S } from "@/lib/api/client";

export function useToday() {
  return useQuery({
    queryKey: ["dashboard", "today"],
    queryFn: () => unwrap(api.GET("/api/v1/dashboard/today")),
    refetchInterval: 5 * 60_000,
  });
}

export function useSaveLayout() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (layout: S["Layout-Input"]) => unwrap(api.PUT("/api/v1/dashboard/layout", { body: layout })),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["dashboard"] }),
  });
}
