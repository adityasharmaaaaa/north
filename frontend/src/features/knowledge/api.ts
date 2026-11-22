"use client";

import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api, ApiError, unwrap, type S } from "@/lib/api/client";

export type SearchHit = S["SearchHit"];
export type SearchMode = S["SearchMode"];
export type SourceKind = S["SourceKind"];
export type Doc = S["DocumentOut"];
export type DocLinks = { note_id?: string; topic_id?: string; project_id?: string };

export function useKnowledgeSearch(q: string, opts: { mode?: SearchMode; kinds?: SourceKind[]; enabled?: boolean }) {
  const { mode = "hybrid", kinds, enabled = true } = opts;
  return useQuery({
    queryKey: ["knowledge", "search", q, mode, kinds],
    queryFn: () =>
      unwrap(api.GET("/api/v1/knowledge/search", { params: { query: { q, mode, kind: kinds, limit: 20 } } })),
    enabled: enabled && q.trim().length > 0,
    placeholderData: keepPreviousData,
  });
}

/** Where a hit opens: the note, the journal day, or the file at its page. */
export function hitHref(h: SearchHit): string {
  if (h.source_kind === "note") return `/notes/${h.source_id}`;
  if (h.source_kind === "journal") return h.day ? `/journal/${h.day}` : "/journal";
  return `${documentFileUrl(h.source_id)}${h.page ? `#page=${h.page}` : ""}`;
}

export function documentFileUrl(id: string) {
  return `/api/v1/documents/${id}/file`;
}

export function useDocuments(links: DocLinks) {
  return useQuery({
    queryKey: ["documents", links],
    queryFn: () => unwrap(api.GET("/api/v1/documents", { params: { query: links } })),
  });
}

/** Multipart upload. openapi-fetch serialises JSON, so this one call uses fetch directly. */
export async function uploadDocument(file: File, links: DocLinks): Promise<Doc> {
  const form = new FormData();
  form.append("file", file);
  for (const [k, v] of Object.entries(links)) if (v) form.append(k, v);
  const res = await fetch("/api/v1/documents", {
    method: "POST",
    body: form,
    credentials: "same-origin",
    headers: { "X-Requested-With": "fetch" },
  });
  const body: unknown = await res.json().catch(() => null);
  if (!res.ok) throw new ApiError(res.status, body);
  return body as Doc;
}

export function useDocumentMutations() {
  const qc = useQueryClient();
  const done = () => Promise.all(["documents", "knowledge"].map((k) => qc.invalidateQueries({ queryKey: [k] })));
  const path = (id: string) => ({ params: { path: { document_id: id } } });
  return {
    upload: useMutation({
      mutationFn: ({ file, links }: { file: File; links: DocLinks }) => uploadDocument(file, links),
      onSuccess: done,
    }),
    rename: useMutation({
      mutationFn: ({ id, title }: { id: string; title: string }) =>
        unwrap(api.PATCH("/api/v1/documents/{document_id}", { ...path(id), body: { title } })),
      onSuccess: done,
    }),
    reindex: useMutation({
      mutationFn: (id: string) => unwrap(api.POST("/api/v1/documents/{document_id}/reindex", path(id))),
      onSuccess: done,
    }),
    remove: useMutation({
      mutationFn: (id: string) => unwrap(api.DELETE("/api/v1/documents/{document_id}", path(id))),
      onSuccess: done,
    }),
  };
}

export function fmtBytes(n: number): string {
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${Math.round(n / 1024)} KB`;
  return `${(n / (1024 * 1024)).toFixed(1)} MB`;
}
