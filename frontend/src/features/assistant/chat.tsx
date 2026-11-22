"use client";

import { useQueryClient } from "@tanstack/react-query";
import { ArrowRight, ArrowUp, Bot, Check, FileText, Search, Square, X } from "lucide-react";
import Link from "next/link";
import { useEffect, useRef, useState, type FormEvent, type KeyboardEvent, type ReactNode } from "react";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import { ErrorNote, Skeleton } from "@/components/ui/feedback";
import { Textarea } from "@/components/ui/input";
import { Markdown } from "@/components/ui/markdown";
import { Badge } from "@/components/ui/badge";
import { errorMessage } from "@/lib/api/client";
import { cn } from "@/lib/utils";

import {
  linkHref,
  sendMessage,
  useAssistantStatus,
  useConversation,
  useActionMutations,
  useConversationMutations,
  withCitations,
  type ChatMessage,
  type LinkRef,
  type ProposedAction,
  type ToolCall,
} from "./api";

export const SUGGESTIONS = [
  "What should I focus on today?",
  "Which goals are slipping, and why?",
  "How did my deep work go this week?",
  "What do my notes say about ",
];

interface Pending {
  question: string;
  text: string;
  tools: ToolCall[];
  actions: ProposedAction[];
  error?: string;
}

/** One conversation: the messages, a streaming reply, and the composer. Without an id the
 * first question creates the conversation (`onConversation` reports it). */
export function Chat({
  conversationId,
  onConversation,
  initialQuestion,
  compact = false,
}: {
  conversationId: string | null;
  onConversation: (id: string) => void;
  /** Asked once, as soon as the chat mounts. */
  initialQuestion?: string;
  compact?: boolean;
}) {
  const qc = useQueryClient();
  const status = useAssistantStatus();
  const detail = useConversation(conversationId);
  const { create } = useConversationMutations();
  const [draft, setDraft] = useState("");
  const [pending, setPending] = useState<Pending | null>(null);
  const [links, setLinks] = useState<Record<string, LinkRef>>({});
  const abort = useRef<AbortController | null>(null);
  const bottom = useRef<HTMLDivElement>(null);
  const input = useRef<HTMLTextAreaElement>(null);

  useEffect(() => () => abort.current?.abort(), []);
  const asked = useRef(false);
  useEffect(() => {
    setLinks(detail.data?.links ?? {});
  }, [detail.data?.links]);
  useEffect(() => {
    bottom.current?.scrollIntoView?.({ block: "end" });
  }, [detail.data?.messages.length, pending?.text, pending?.tools.length]);

  const busy = !!pending && !pending.error;
  const notConfigured = status.data && !status.data.configured;

  const ask = async (text: string) => {
    const question = text.trim();
    if (!question || busy) return;
    setDraft("");
    setPending({ question, text: "", tools: [], actions: [] });
    let id = conversationId;
    try {
      if (!id) {
        id = (await create.mutateAsync(undefined)).id;
        onConversation(id);
      }
      const controller = new AbortController();
      abort.current = controller;
      await sendMessage(
        id,
        question,
        (e) => {
          if (e.type === "text") setPending((p) => p && { ...p, text: p.text + e.text });
          else if (e.type === "step") setPending((p) => p && { ...p, text: p.text ? p.text + "\n\n" : "" });
          else if (e.type === "tool")
            setPending((p) => p && { ...p, tools: [...p.tools, { name: e.name, label: e.label, error: e.error }] });
          else if (e.type === "action") setPending((p) => p && { ...p, actions: [...p.actions, e.action] });
          else if (e.type === "done") setLinks(e.links);
          else if (e.type === "error") setPending((p) => p && { ...p, error: e.message });
        },
        controller.signal,
      );
      await qc.invalidateQueries({ queryKey: ["assistant"] });
      setPending((p) => (p?.error ? p : null));
    } catch (err) {
      if ((err as Error).name === "AbortError") return;
      setPending((p) => p && { ...p, error: errorMessage(err) });
      setDraft(question);
    } finally {
      abort.current = null;
    }
  };

  useEffect(() => {
    if (initialQuestion && !asked.current && status.data?.configured) {
      asked.current = true;
      void ask(initialQuestion);
    }
    // ask is recreated every render; this runs once per mount when the status is known.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [initialQuestion, status.data?.configured]);

  const stop = () => {
    abort.current?.abort();
    setPending(null);
  };

  const submit = (e: FormEvent) => {
    e.preventDefault();
    void ask(draft);
  };
  const onKey = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
      e.preventDefault();
      void ask(draft);
    }
  };

  const messages = detail.data?.messages ?? [];
  const empty = !messages.length && !pending;

  return (
    <div className="flex h-full min-h-0 flex-col">
      <div
        role="log"
        aria-label="Conversation"
        aria-busy={busy}
        className={cn("min-h-0 flex-1 space-y-5 overflow-y-auto", compact ? "px-4 py-4" : "px-1 py-2")}
      >
        {detail.isLoading ? (
          <div className="space-y-3">
            <Skeleton className="ml-auto h-10 w-2/3" />
            <Skeleton className="h-24" />
          </div>
        ) : detail.error ? (
          <ErrorNote message={errorMessage(detail.error)} />
        ) : empty ? (
          <Welcome
            notConfigured={!!notConfigured}
            onPick={(s) => {
              setDraft(s);
              input.current?.focus();
            }}
          />
        ) : (
          messages.map((m) =>
            m.role === "user" ? <Question key={m.id} text={m.text} /> : <Reply key={m.id} message={m} links={links} />,
          )
        )}
        {pending ? (
          <>
            {messages.at(-1)?.role === "user" && messages.at(-1)?.text === pending.question ? null : (
              <Question text={pending.question} />
            )}
            <div className="space-y-2">
              <ToolChips tools={pending.tools} working={busy} />
              {pending.text ? (
                <Markdown source={withCitations(pending.text, links)} wikiLink={citation(links)} />
              ) : busy && !pending.tools.length ? (
                <p className="animate-pulse text-sm text-muted">Thinking…</p>
              ) : null}
              <ActionCards actions={pending.actions} />
              {pending.error ? <ErrorNote message={pending.error} /> : null}
            </div>
          </>
        ) : null}
        <div ref={bottom} />
      </div>

      <form onSubmit={submit} className={cn("border-t border-border pt-3", compact && "px-4 pb-4")}>
        <div className="flex items-end gap-2 rounded-lg border border-border bg-surface px-3 py-2 focus-within:ring-2 focus-within:ring-ring">
          <label htmlFor={compact ? "assistant-input-panel" : "assistant-input"} className="sr-only">
            Ask the assistant
          </label>
          <Textarea
            ref={input}
            id={compact ? "assistant-input-panel" : "assistant-input"}
            rows={1}
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
            onKeyDown={onKey}
            placeholder={
              notConfigured ? "Add an API key to use the assistant" : "Ask about your goals, plans or notes…"
            }
            disabled={!!notConfigured}
            maxLength={4000}
            className="max-h-40 min-h-9 flex-1 resize-none border-0 bg-transparent p-1 shadow-none focus-visible:ring-0"
          />
          {busy ? (
            <Button type="button" size="icon" variant="secondary" onClick={stop} aria-label="Stop">
              <Square className="size-3.5" />
            </Button>
          ) : (
            <Button type="submit" size="icon" disabled={!draft.trim() || !!notConfigured} aria-label="Send">
              <ArrowUp className="size-4" />
            </Button>
          )}
        </div>
        <p className="mt-1.5 text-[11px] text-muted">
          It reads your data to answer. Changes come as cards that you approve. Enter to send, Shift+Enter for a new
          line.
        </p>
      </form>
    </div>
  );
}

function Welcome({ notConfigured, onPick }: { notConfigured: boolean; onPick: (s: string) => void }) {
  return (
    <div className="mx-auto max-w-md space-y-4 py-8 text-center">
      <Bot className="mx-auto size-8 text-accent" aria-hidden />
      <div>
        <h2 className="font-display text-lg font-medium">Ask about your plans</h2>
        <p className="mt-1 text-sm text-muted">
          It looks things up in your tasks, calendar, goals, notes, journal, habits, fitness and money, and cites where
          an answer came from.
        </p>
      </div>
      {notConfigured ? (
        <ErrorNote message="The assistant needs ANTHROPIC_API_KEY in backend/.env." />
      ) : (
        <ul className="flex flex-wrap justify-center gap-2">
          {SUGGESTIONS.map((s) => (
            <li key={s}>
              <button
                type="button"
                onClick={() => onPick(s)}
                className="rounded-full border border-border px-3 py-1 text-xs text-muted hover:bg-surface-2 hover:text-text"
              >
                {s.trim()}
                {s.endsWith(" ") ? "…" : ""}
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

function Question({ text }: { text: string }) {
  return (
    <div className="flex justify-end">
      <p className="max-w-[85%] rounded-lg bg-accent-soft px-3 py-2 text-sm whitespace-pre-wrap">{text}</p>
    </div>
  );
}

function Reply({ message, links }: { message: ChatMessage; links: Record<string, LinkRef> }) {
  return (
    <div className="space-y-2">
      <ToolChips tools={message.tool_calls ?? []} />
      {message.text ? <Markdown source={withCitations(message.text, links)} wikiLink={citation(links)} /> : null}
      <ActionCards actions={message.actions ?? []} />
      {message.status === "limited" ? (
        <p className="text-[11px] text-muted">Stopped early after the lookup limit; ask a narrower follow-up.</p>
      ) : null}
      {message.status === "error" ? <ErrorNote message={message.error ?? "This answer failed."} /> : null}
    </div>
  );
}

function ToolChips({ tools, working = false }: { tools: ToolCall[]; working?: boolean }) {
  if (!tools.length) return null;
  return (
    <ul className="flex flex-wrap gap-1.5" aria-label="Lookups">
      {tools.map((t, i) => (
        <li
          key={i}
          className={cn(
            "inline-flex items-center gap-1 rounded-full bg-surface-2 px-2 py-0.5 text-[11px] text-muted",
            t.error && "text-warning",
            working && i === tools.length - 1 && "animate-pulse",
          )}
        >
          <Search className="size-3" aria-hidden />
          {t.label}
        </li>
      ))}
    </ul>
  );
}

/** `[[N2]]` from `withCitations` becomes a small link to the source. */
function citation(links: Record<string, LinkRef>) {
  return function Cite(key: string): ReactNode {
    const ref = links[key];
    if (!ref) return `[${key}]`;
    const label = ref.title ?? key;
    const cls =
      "mx-0.5 inline-flex max-w-48 items-center gap-1 rounded bg-surface-2 px-1.5 align-baseline text-[11px] text-accent hover:underline";
    return ref.kind === "document" ? (
      <a href={linkHref(ref)} target="_blank" rel="noopener" className={cls} title={label}>
        <FileText className="size-3 shrink-0" aria-hidden />
        <span className="truncate">{label}</span>
      </a>
    ) : (
      <Link href={linkHref(ref)} className={cls} title={label}>
        <span className="truncate">{label}</span>
      </Link>
    );
  };
}

const STATUS: Record<
  ProposedAction["status"],
  { label: string; tone: "neutral" | "success" | "warning" | "danger" | "accent" }
> = {
  proposed: { label: "Needs approval", tone: "accent" },
  approved: { label: "Done", tone: "success" },
  rejected: { label: "Dismissed", tone: "neutral" },
  failed: { label: "Couldn't apply", tone: "danger" },
  stale: { label: "Out of date", tone: "warning" },
};

function ActionCards({ actions }: { actions: ProposedAction[] }) {
  if (!actions.length) return null;
  return (
    <ul className="space-y-2" aria-label="Proposed changes">
      {actions.map((a) => (
        <li key={a.id}>
          <ActionCard action={a} />
        </li>
      ))}
    </ul>
  );
}

/** A change the assistant proposed. Nothing happens until you approve it; approval runs the
 * same code as doing it yourself, and links to the result. */
export function ActionCard({ action }: { action: ProposedAction }) {
  const { approve, reject } = useActionMutations();
  // Show the decision right away; the conversation refetch brings the same state.
  const [decided, setDecided] = useState<ProposedAction | null>(null);
  const a = decided?.id === action.id ? decided : action;
  const status = STATUS[a.status];
  const busy = approve.isPending || reject.isPending;
  const onError = (e: unknown) => toast.error(errorMessage(e));

  return (
    <section
      aria-label={a.summary}
      className={cn("rounded-lg border bg-surface p-3", a.status === "proposed" ? "border-accent/40" : "border-border")}
    >
      <div className="flex items-start justify-between gap-2">
        <h3 className="text-sm font-medium">{a.summary}</h3>
        <Badge tone={status.tone} className="shrink-0">
          {status.label}
        </Badge>
      </div>
      <dl className="mt-2 grid grid-cols-[auto_minmax(0,1fr)] gap-x-3 gap-y-1 text-xs">
        {a.preview.map((row, i) => (
          <div key={i} className="contents">
            <dt className="text-muted">{row.label}</dt>
            <dd className="min-w-0 break-words">
              {row.value != null ? (
                row.value
              ) : (
                <span className="inline-flex flex-wrap items-center gap-1">
                  <span className="text-muted line-through">{row.before ?? "none"}</span>
                  <ArrowRight className="size-3 text-muted" aria-label="becomes" />
                  <span className="font-medium">{row.after ?? "none"}</span>
                </span>
              )}
            </dd>
          </div>
        ))}
      </dl>
      {a.error ? <p className="mt-2 text-xs text-warning">{a.error}</p> : null}
      {a.status === "proposed" ? (
        <div className="mt-3 flex gap-2">
          <Button
            size="sm"
            loading={approve.isPending}
            disabled={busy}
            onClick={() => approve.mutate(a.id, { onSuccess: setDecided, onError })}
          >
            <Check className="size-3.5" /> Approve
          </Button>
          <Button
            size="sm"
            variant="ghost"
            disabled={busy}
            onClick={() => reject.mutate(a.id, { onSuccess: setDecided, onError })}
          >
            <X className="size-3.5" /> Dismiss
          </Button>
        </div>
      ) : a.result ? (
        <Link href={a.result.href} className="mt-2 inline-flex items-center gap-1 text-xs text-accent hover:underline">
          {a.result.label} <ArrowRight className="size-3" aria-hidden />
        </Link>
      ) : null}
    </section>
  );
}
