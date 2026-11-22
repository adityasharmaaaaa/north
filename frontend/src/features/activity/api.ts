"use client";

import { useQuery } from "@tanstack/react-query";

import { api, unwrap } from "@/lib/api/client";

export function useActivity(entityType: string, entityId: string) {
  return useQuery({
    queryKey: ["activity", entityType, entityId],
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/activity", { params: { query: { entity_type: entityType, entity_id: entityId, limit: 50 } } }),
      ),
  });
}
