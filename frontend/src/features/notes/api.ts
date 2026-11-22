"use client";

import { keepPreviousData, useMutation, useQuery, useQueryClient, type QueryClient } from "@tanstack/react-query";

import { api, unwrap, type S } from "@/lib/api/client";
import type { operations } from "@/lib/api/schema";

export type Note = S["NoteOut"];
export type NoteDetail = S["NoteDetail"];
export type NoteKind = S["NoteKind"];
export type Folder = S["FolderOut"];
export type NoteQuery = NonNullable<operations["list_notes_api_v1_notes_get"]["parameters"]["query"]>;

/** Notes show on the dashboard (recent notes) and in each other's links and backlinks. */
export function invalidateNotes(qc: QueryClient) {
  return Promise.all(
    ["notes", "note", "note-folders", "dashboard"].map((k) => qc.invalidateQueries({ queryKey: [k] })),
  );
}

export function useNotes(query: NoteQuery) {
  return useQuery({
    queryKey: ["notes", query],
    queryFn: () => unwrap(api.GET("/api/v1/notes", { params: { query } })),
    placeholderData: keepPreviousData,
  });
}

export function useNote(id: string | null) {
  return useQuery({
    queryKey: ["note", id],
    queryFn: () => unwrap(api.GET("/api/v1/notes/{note_id}", { params: { path: { note_id: id! } } })),
    enabled: !!id,
  });
}

export function useNoteTitles(q: string | null) {
  return useQuery({
    queryKey: ["notes", "titles", q],
    queryFn: () => unwrap(api.GET("/api/v1/notes/titles", { params: { query: { q: q ?? "" } } })),
    enabled: q !== null,
    placeholderData: keepPreviousData,
    staleTime: 10_000,
  });
}

export function useFolders() {
  return useQuery({ queryKey: ["note-folders"], queryFn: () => unwrap(api.GET("/api/v1/note-folders")) });
}

export function useNoteMutations() {
  const qc = useQueryClient();
  const path = (id: string) => ({ params: { path: { note_id: id } } });
  const done = () => invalidateNotes(qc);
  return {
    create: useMutation({
      mutationFn: (body: S["NoteCreate"]) => unwrap(api.POST("/api/v1/notes", { body })),
      onSuccess: done,
    }),
    update: useMutation({
      mutationFn: ({ id, ...body }: S["NotePatch"] & { id: string }) =>
        unwrap(api.PATCH("/api/v1/notes/{note_id}", { ...path(id), body })),
      onSuccess: (note) => {
        qc.setQueryData(["note", note.id], note);
        return done();
      },
    }),
    remove: useMutation({
      mutationFn: (id: string) => unwrap(api.DELETE("/api/v1/notes/{note_id}", path(id))),
      onSuccess: done,
    }),
  };
}

export function useFolderMutations() {
  const qc = useQueryClient();
  const path = (id: string) => ({ params: { path: { folder_id: id } } });
  const done = () => invalidateNotes(qc);
  return {
    create: useMutation({
      mutationFn: (body: S["FolderIn"]) => unwrap(api.POST("/api/v1/note-folders", { body })),
      onSuccess: done,
    }),
    update: useMutation({
      mutationFn: ({ id, ...body }: S["FolderPatch"] & { id: string }) =>
        unwrap(api.PATCH("/api/v1/note-folders/{folder_id}", { ...path(id), body })),
      onSuccess: done,
    }),
    remove: useMutation({
      mutationFn: (id: string) => unwrap(api.DELETE("/api/v1/note-folders/{folder_id}", path(id))),
      onSuccess: done,
    }),
  };
}
