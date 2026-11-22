"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api, ApiError, unwrap, type S } from "@/lib/api/client";

export type Conversation = S["ConversationOut"];
export type ConversationDetail = S["ConversationDetail"];
export type ChatMessage = S["MessageOut"];
export type LinkRef = S["LinkRef"];
export type ToolCall = S["ToolCall"];
export type ProposedAction = S["ActionOut"];

export function useAssistantStatus() {
  return useQuery({
    queryKey: ["assistant", "status"],
    queryFn: () => unwrap(api.GET("/api/v1/assistant/status")),
    staleTime: 60_000,
  });
}

export function useConversations(archived = false) {
  return useQuery({
    queryKey: ["assistant", "conversations", archived],
    queryFn: () => unwrap(api.GET("/api/v1/assistant/conversations", { params: { query: { archived } } })),
  });
}

export function useConversation(id: string | null) {
  return useQuery({
    queryKey: ["assistant", "conversation", id],
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/assistant/conversations/{conversation_id}", { params: { path: { conversation_id: id! } } }),
      ),
    enabled: !!id,
  });
}

export function useConversationMutations() {
  const qc = useQueryClient();
  const done = () => qc.invalidateQueries({ queryKey: ["assistant"] });
  const path = (id: string) => ({ params: { path: { conversation_id: id } } });
  return {
    create: useMutation({
      mutationFn: (title?: string) =>
        unwrap(api.POST("/api/v1/assistant/conversations", { body: title ? { title } : {} })),
      onSuccess: done,
    }),
    update: useMutation({
      mutationFn: ({ id, ...body }: S["ConversationPatch"] & { id: string }) =>
        unwrap(api.PATCH("/api/v1/assistant/conversations/{conversation_id}", { ...path(id), body })),
      onSuccess: done,
    }),
    remove: useMutation({
      mutationFn: (id: string) => unwrap(api.DELETE("/api/v1/assistant/conversations/{conversation_id}", path(id))),
      onSuccess: done,
    }),
  };
}

/** Approve or dismiss a proposed action. Approval writes through the owning module, so every
 * cached view may change: refresh them all. */
export function useActionMutations() {
  const qc = useQueryClient();
  const path = (id: string) => ({ params: { path: { action_id: id } } });
  const done = () => qc.invalidateQueries();
  return {
    approve: useMutation({
      mutationFn: (id: string) => unwrap(api.POST("/api/v1/assistant/actions/{action_id}/approve", path(id))),
      onSuccess: done,
    }),
    reject: useMutation({
      mutationFn: (id: string) => unwrap(api.POST("/api/v1/assistant/actions/{action_id}/reject", path(id))),
      onSuccess: () => qc.invalidateQueries({ queryKey: ["assistant"] }),
    }),
  };
}

export type TurnEvent =
  | { type: "start"; question_id: string }
  | { type: "text"; text: string }
  | { type: "tool"; name: string; label: string; error: boolean }
  | { type: "action"; action: ProposedAction }
  | { type: "step" }
  | { type: "done"; reply: ChatMessage; links: Record<string, LinkRef> }
  | { type: "error"; message: string; reply?: ChatMessage };

/** Split a server-sent-event buffer into complete events and the unfinished rest. */
export function parseSse(buffer: string): { events: TurnEvent[]; rest: string } {
  const events: TurnEvent[] = [];
  const parts = buffer.split("\n\n");
  const rest = parts.pop() ?? "";
  for (const part of parts) {
    const data = part
      .split("\n")
      .filter((l) => l.startsWith("data: "))
      .map((l) => l.slice(6))
      .join("\n");
    if (data) events.push(JSON.parse(data) as TurnEvent);
  }
  return { events, rest };
}

/** Ask a question and stream the reply. EventSource can't POST, so this reads the body. */
export async function sendMessage(
  conversationId: string,
  text: string,
  onEvent: (e: TurnEvent) => void,
  signal?: AbortSignal,
): Promise<void> {
  const res = await fetch(`/api/v1/assistant/conversations/${conversationId}/messages`, {
    method: "POST",
    credentials: "same-origin",
    headers: { "Content-Type": "application/json", "X-Requested-With": "fetch", Accept: "text/event-stream" },
    body: JSON.stringify({ text }),
    signal,
  });
  if (!res.ok || !res.body) {
    const body: unknown = await res.json().catch(() => null);
    throw new ApiError(res.status, body);
  }
  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    const { events, rest } = parseSse(buffer);
    buffer = rest;
    events.forEach(onEvent);
  }
  if (buffer.trim()) parseSse(buffer + "\n\n").events.forEach(onEvent);
}

const CITE = /\[([NDJGPT]\d{1,4})\]/g;

/** Turn the model's `[N2]` citations into `[[N2]]` wiki links for the markdown renderer,
 * leaving unknown keys as they are. */
export function withCitations(text: string, links: Record<string, LinkRef>): string {
  return text.replace(CITE, (whole, key: string) => (links[key] ? `[[${key}]]` : whole));
}

/** Where a linked record opens. Documents open their file; tasks open on the task list. */
export function linkHref(ref: LinkRef): string {
  switch (ref.kind) {
    case "note":
      return `/notes/${ref.id}`;
    case "document":
      return `/api/v1/documents/${ref.id}/file`;
    case "journal":
      return ref.day ? `/journal/${ref.day}` : "/journal";
    case "goal":
      return `/goals/${ref.id}`;
    case "project":
      return `/projects/${ref.id}`;
    case "task":
      return `/tasks?task=${ref.id}`;
  }
}
