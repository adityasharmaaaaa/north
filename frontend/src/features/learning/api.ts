"use client";

import { useMutation, useQuery, useQueryClient, type QueryClient } from "@tanstack/react-query";

import { api, unwrap, type S } from "@/lib/api/client";
import { invalidatePlanning } from "@/lib/api/invalidate";

export type Subject = S["SubjectOut"];
export type SubjectDetail = S["SubjectDetail"];
export type Topic = S["TopicOut"];
export type TopicDetail = S["TopicDetail"];
export type Resource = S["ResourceOut"];
export type SubjectColor = S["SubjectColor"];
export type TopicStatus = S["TopicStatus"];

/** Subject, topic and study numbers are all computed together, so any learning write
 * refreshes every learning query (and tasks/sessions, which show topic links). */
export function invalidateLearning(qc: QueryClient) {
  return Promise.all([
    ...["subjects", "subject", "topic", "topics", "learning-next"].map((k) => qc.invalidateQueries({ queryKey: [k] })),
    invalidatePlanning(qc),
  ]);
}

export function useSubjects(includeArchived = false) {
  return useQuery({
    queryKey: ["subjects", { includeArchived }],
    queryFn: () => unwrap(api.GET("/api/v1/subjects", { params: { query: { include_archived: includeArchived } } })),
  });
}

export function useSubject(id: string) {
  return useQuery({
    queryKey: ["subject", id],
    enabled: !!id,
    queryFn: () => unwrap(api.GET("/api/v1/subjects/{subject_id}", { params: { path: { subject_id: id } } })),
  });
}

export function useTopic(id: string | null) {
  return useQuery({
    queryKey: ["topic", id],
    enabled: !!id,
    queryFn: () => unwrap(api.GET("/api/v1/topics/{topic_id}", { params: { path: { topic_id: id! } } })),
  });
}

/** Every topic, for pickers (task form, focus timer, prerequisites). */
export function useAllTopics(enabled = true) {
  return useQuery({
    queryKey: ["topics", "all"],
    enabled,
    queryFn: () => unwrap(api.GET("/api/v1/topics", { params: { query: { limit: 200 } } })),
  });
}

export function useNextUp(limit = 6) {
  return useQuery({
    queryKey: ["learning-next", limit],
    queryFn: () => unwrap(api.GET("/api/v1/learning/next", { params: { query: { limit } } })),
  });
}

export function useLearningMutations() {
  const qc = useQueryClient();
  const done = () => invalidateLearning(qc);
  const subject = (id: string) => ({ params: { path: { subject_id: id } } });
  const topic = (id: string) => ({ params: { path: { topic_id: id } } });
  const resource = (id: string) => ({ params: { path: { resource_id: id } } });
  return {
    createSubject: useMutation({
      mutationFn: (body: S["SubjectCreate"]) => unwrap(api.POST("/api/v1/subjects", { body })),
      onSuccess: done,
    }),
    updateSubject: useMutation({
      mutationFn: ({ id, ...body }: S["SubjectPatch"] & { id: string }) =>
        unwrap(api.PATCH("/api/v1/subjects/{subject_id}", { ...subject(id), body })),
      onSuccess: done,
    }),
    moveSubject: useMutation({
      mutationFn: ({ id, ...body }: S["Move"] & { id: string }) =>
        unwrap(api.POST("/api/v1/subjects/{subject_id}/move", { ...subject(id), body })),
      onSuccess: done,
    }),
    deleteSubject: useMutation({
      mutationFn: (id: string) => unwrap(api.DELETE("/api/v1/subjects/{subject_id}", subject(id))),
      onSuccess: done,
    }),
    createTopic: useMutation({
      mutationFn: ({ subjectId, ...body }: S["TopicCreate"] & { subjectId: string }) =>
        unwrap(api.POST("/api/v1/subjects/{subject_id}/topics", { ...subject(subjectId), body })),
      onSuccess: done,
    }),
    updateTopic: useMutation({
      mutationFn: ({ id, ...body }: S["TopicPatch"] & { id: string }) =>
        unwrap(api.PATCH("/api/v1/topics/{topic_id}", { ...topic(id), body })),
      onSuccess: done,
    }),
    moveTopic: useMutation({
      mutationFn: ({ id, ...body }: S["TopicMove"] & { id: string }) =>
        unwrap(api.POST("/api/v1/topics/{topic_id}/move", { ...topic(id), body })),
      onSuccess: done,
    }),
    deleteTopic: useMutation({
      mutationFn: (id: string) => unwrap(api.DELETE("/api/v1/topics/{topic_id}", topic(id))),
      onSuccess: done,
    }),
    addPrerequisite: useMutation({
      mutationFn: ({ id, prerequisiteId }: { id: string; prerequisiteId: string }) =>
        unwrap(
          api.POST("/api/v1/topics/{topic_id}/prerequisites", {
            ...topic(id),
            body: { prerequisite_id: prerequisiteId },
          }),
        ),
      onSuccess: done,
    }),
    removePrerequisite: useMutation({
      mutationFn: ({ id, prerequisiteId }: { id: string; prerequisiteId: string }) =>
        unwrap(
          api.DELETE("/api/v1/topics/{topic_id}/prerequisites/{prerequisite_id}", {
            params: { path: { topic_id: id, prerequisite_id: prerequisiteId } },
          }),
        ),
      onSuccess: done,
    }),
    createResource: useMutation({
      mutationFn: ({ subjectId, ...body }: S["ResourceCreate"] & { subjectId: string }) =>
        unwrap(api.POST("/api/v1/subjects/{subject_id}/resources", { ...subject(subjectId), body })),
      onSuccess: done,
    }),
    updateResource: useMutation({
      mutationFn: ({ id, ...body }: S["ResourcePatch"] & { id: string }) =>
        unwrap(api.PATCH("/api/v1/resources/{resource_id}", { ...resource(id), body })),
      onSuccess: done,
    }),
    deleteResource: useMutation({
      mutationFn: (id: string) => unwrap(api.DELETE("/api/v1/resources/{resource_id}", resource(id))),
      onSuccess: done,
    }),
  };
}
