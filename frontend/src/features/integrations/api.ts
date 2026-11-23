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

export type GitHubRepo = S["GitHubRepoOut"];
export type GitHubItem = S["GitHubItemOut"];

export function useGitHubRepos(enabled: boolean) {
  return useQuery({
    queryKey: ["integrations", "github", "repos"],
    queryFn: () => unwrap(api.GET("/api/v1/integrations/github/repos")),
    enabled,
  });
}

export function useGitHubActivity(projectId: string | null, enabled = true) {
  return useQuery({
    queryKey: ["integrations", "github", "activity", projectId],
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/integrations/github/activity", {
          params: { query: { project_id: projectId ?? undefined, weeks: 12 } },
        }),
      ),
    enabled,
  });
}

export function useGitHubMutations() {
  const qc = useQueryClient();
  const done = () =>
    Promise.all(["integrations", "tasks", "projects"].map((k) => qc.invalidateQueries({ queryKey: [k] })));
  return {
    connect: useMutation({
      mutationFn: (token: string) => unwrap(api.POST("/api/v1/integrations/github", { body: { token } })),
      onSuccess: done,
    }),
    link: useMutation({
      mutationFn: (body: S["GitHubLinkIn"]) => unwrap(api.POST("/api/v1/integrations/github/repos", { body })),
      onSuccess: done,
    }),
    relink: useMutation({
      mutationFn: ({ id, project_id }: { id: string; project_id: string | null }) =>
        unwrap(
          api.PATCH("/api/v1/integrations/github/repos/{link_id}", {
            params: { path: { link_id: id } },
            body: { project_id },
          }),
        ),
      onSuccess: done,
    }),
    unlink: useMutation({
      mutationFn: (id: string) =>
        unwrap(api.DELETE("/api/v1/integrations/github/repos/{link_id}", { params: { path: { link_id: id } } })),
      onSuccess: done,
    }),
    sync: useMutation({ mutationFn: () => unwrap(api.POST("/api/v1/integrations/github/sync")), onSuccess: done }),
    makeTask: useMutation({
      mutationFn: (itemId: string) =>
        unwrap(api.POST("/api/v1/integrations/github/items/{item_id}/task", { params: { path: { item_id: itemId } } })),
      onSuccess: done,
    }),
  };
}
