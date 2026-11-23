"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api, unwrap, type S } from "@/lib/api/client";

export type IntegrationInfo = S["IntegrationOut"];
export type GoogleSettings = S["GoogleSettingsOut"];

export function useIntegrations() {
  return useQuery({ queryKey: ["integrations"], queryFn: () => unwrap(api.GET("/api/v1/integrations")) });
}

export function useGoogleSettings(enabled: boolean) {
  return useQuery({
    queryKey: ["integrations", "google", "settings"],
    queryFn: () => unwrap(api.GET("/api/v1/integrations/google/settings")),
    enabled,
  });
}

export function useIntegrationMutations() {
  const qc = useQueryClient();
  const done = () => Promise.all(["integrations", "calendar"].map((k) => qc.invalidateQueries({ queryKey: [k] })));
  return {
    connectGoogle: useMutation({
      mutationFn: () => unwrap(api.POST("/api/v1/integrations/google/connect")),
      // Google's consent screen, then back to Settings.
      onSuccess: ({ url }) => window.location.assign(url),
    }),
    saveGoogle: useMutation({
      mutationFn: (body: S["GoogleSettingsIn"]) => unwrap(api.PATCH("/api/v1/integrations/google/settings", { body })),
      onSuccess: (data) => {
        qc.setQueryData(["integrations", "google", "settings"], data);
        return done();
      },
    }),
    syncGoogle: useMutation({
      mutationFn: () => unwrap(api.POST("/api/v1/integrations/google/sync")),
      onSuccess: done,
    }),
    disconnect: useMutation({
      mutationFn: (provider: S["Provider"]) =>
        unwrap(api.DELETE("/api/v1/integrations/{provider}", { params: { path: { provider } } })),
      onSuccess: done,
    }),
  };
}
