"use client";

import { format, parseISO } from "date-fns";
import { Layers, Pencil, Plus, Sparkles, Trash2 } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { toast } from "sonner";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { Label, Select, Textarea } from "@/components/ui/input";
import { useAiStatus } from "@/features/goalpilot/api";
import { errorMessage } from "@/lib/api/client";
import { useTimezone } from "@/features/me/api";
import { fmtDate, fmtRelative } from "@/lib/time";

import { useReviewMutations, type DraftCard, type ReviewCard, type TopicDetail } from "./api";
import { RECALL } from "./review-session";

const STATE_LABEL: Record<ReviewCard["state"], string> = {
  learning: "New",
  review: "Review",
  relearning: "Relearning",
};

export function TopicCards({ topic: t }: { topic: TopicDetail }) {
  const [adding, setAdding] = useState(false);
  const [drafting, setDrafting] = useState(false);
  const ai = useAiStatus();
  const due = t.cards.filter((c) => new Date(c.due) <= new Date()).length;

  return (
    <section className="space-y-2">
      <div className="flex items-center justify-between gap-2">
        <h3 className="text-xs font-medium text-muted">
          Cards{t.cards.length ? ` · ${t.cards.length}` : ""}
          {due ? ` · ${due} due` : ""}
        </h3>
        <div className="flex gap-1">
          {t.cards.length ? (
            <Link
              href={`/learning/review?mode=cards&topic=${t.id}`}
              className="inline-flex h-8 items-center gap-1.5 rounded-md px-2.5 text-xs text-muted hover:bg-surface-2 hover:text-text"
            >
              <Layers className="size-3.5" aria-hidden /> Review
            </Link>
          ) : null}
          {ai.data?.configured ? (
            <Button
              size="sm"
              variant="ghost"
              disabled={!t.notes}
              title={t.notes ? "Claude drafts cards from this topic's notes" : "Write notes first"}
              onClick={() => setDrafting(true)}
            >
              <Sparkles className="size-3.5" aria-hidden /> Draft from notes
            </Button>
          ) : null}
          {!adding ? (
            <Button size="sm" variant="ghost" aria-label="Add card" onClick={() => setAdding(true)}>
              <Plus className="size-3.5" aria-hidden /> Add
            </Button>
          ) : null}
        </div>
      </div>
      {adding ? <CardForm topicId={t.id} onDone={() => setAdding(false)} /> : null}
      {t.cards.length ? (
        <ul className="divide-y divide-border rounded-md border border-border">
          {t.cards.map((c) => (
            <CardRow key={c.id} card={c} />
          ))}
        </ul>
      ) : !adding ? (
        <p className="text-sm text-muted">
          No cards yet. A card is a question you answer from memory; it comes back just before you would forget it.
        </p>
      ) : null}
      {drafting ? <DraftDialog topic={t} onClose={() => setDrafting(false)} /> : null}
    </section>
  );
}

function CardForm({ topicId, card, onDone }: { topicId: string; card?: ReviewCard; onDone: () => void }) {
  const { createCard, updateCard } = useReviewMutations();
  const [prompt, setPrompt] = useState(card?.prompt ?? "");
  const [answer, setAnswer] = useState(card?.answer ?? "");
  const busy = createCard.isPending || updateCard.isPending;
  const id = card?.id ?? "new";

  return (
    <form
      className="space-y-2 rounded-md border border-border p-3"
      onSubmit={(e) => {
        e.preventDefault();
        if (!prompt.trim() || !answer.trim()) return;
        const opts = {
          onSuccess: () => {
            if (card) onDone();
            else {
              setPrompt("");
              setAnswer("");
              toast.success("Card added");
            }
          },
          onError: (err: unknown) => toast.error(errorMessage(err)),
        };
        if (card) updateCard.mutate({ id: card.id, prompt: prompt.trim(), answer: answer.trim() }, opts);
        else createCard.mutate({ topicId, prompt: prompt.trim(), answer: answer.trim() }, opts);
      }}
    >
      <div className="flex flex-col gap-1">
        <Label htmlFor={`card-p-${id}`}>Prompt</Label>
        <Textarea
          id={`card-p-${id}`}
          autoFocus
          value={prompt}
          maxLength={2000}
          onChange={(e) => setPrompt(e.target.value)}
          className="min-h-16"
          placeholder="Why does …? What happens when …?"
        />
      </div>
      <div className="flex flex-col gap-1">
        <Label htmlFor={`card-a-${id}`}>Answer</Label>
        <Textarea
          id={`card-a-${id}`}
          value={answer}
          maxLength={4000}
          onChange={(e) => setAnswer(e.target.value)}
          className="min-h-16"
        />
      </div>
      <div className="flex justify-end gap-2">
        <Button size="sm" variant="secondary" onClick={onDone}>
          {card ? "Cancel" : "Done"}
        </Button>
        <Button size="sm" type="submit" loading={busy} disabled={!prompt.trim() || !answer.trim()}>
          {card ? "Save card" : "Add card"}
        </Button>
      </div>
    </form>
  );
}

function CardRow({ card: c }: { card: ReviewCard }) {
  const [editing, setEditing] = useState(false);
  const { deleteCard } = useReviewMutations();
  if (editing) {
    return (
      <li className="p-2">
        <CardForm topicId={c.topic_id} card={c} onDone={() => setEditing(false)} />
      </li>
    );
  }
  return (
    <li className="flex items-start gap-2 px-3 py-2 text-sm">
      <div className="min-w-0 flex-1">
        <p className="line-clamp-2">{c.prompt}</p>
        <p className="mt-0.5 text-xs text-muted">
          <Badge className="mr-1.5">{STATE_LABEL[c.state]}</Badge>
          {c.source === "ai" ? "AI draft · " : ""}
          {c.reps ? `${c.reps} review${c.reps === 1 ? "" : "s"} · ` : ""}
          due {fmtRelative(c.due)}
        </p>
      </div>
      <Button size="icon" variant="ghost" aria-label={`Edit card ${c.prompt}`} onClick={() => setEditing(true)}>
        <Pencil className="size-3.5" />
      </Button>
      <Button
        size="icon"
        variant="ghost"
        aria-label={`Delete card ${c.prompt}`}
        onClick={() => {
          if (window.confirm("Delete this card and its review history?"))
            deleteCard.mutate(c.id, { onError: (e) => toast.error(errorMessage(e)) });
        }}
      >
        <Trash2 className="size-3.5" />
      </Button>
    </li>
  );
}

type Draft = DraftCard & { keep: boolean };

/** Claude drafts cards from the notes; the user edits and picks, and only then are they saved. */
function DraftDialog({ topic, onClose }: { topic: TopicDetail; onClose: () => void }) {
  const { draftCards, saveCards } = useReviewMutations();
  const [count, setCount] = useState(8);
  const [run, setRun] = useState<{ id: string; cards: Draft[] } | null>(null);
  const kept = run?.cards.filter((c) => c.keep && c.prompt.trim() && c.answer.trim()) ?? [];
  const edit = (i: number, patch: Partial<Draft>) =>
    setRun((r) => (r ? { ...r, cards: r.cards.map((c, j) => (j === i ? { ...c, ...patch } : c)) } : r));

  return (
    <Dialog
      open
      onOpenChange={(o) => !o && onClose()}
      title="Draft cards from notes"
      description={`Claude reads only the notes on “${topic.title}”. Nothing is saved until you choose.`}
      className="max-w-2xl"
      footer={
        run ? (
          <>
            <Button variant="secondary" onClick={onClose}>
              Discard
            </Button>
            <Button
              disabled={!kept.length}
              loading={saveCards.isPending}
              onClick={() =>
                saveCards.mutate(
                  {
                    topicId: topic.id,
                    source: "ai",
                    ai_run_id: run.id,
                    cards: kept.map((c) => ({ prompt: c.prompt.trim(), answer: c.answer.trim() })),
                  },
                  {
                    onSuccess: (saved) => {
                      toast.success(`${saved.length} card${saved.length === 1 ? "" : "s"} added`);
                      onClose();
                    },
                    onError: (e) => toast.error(errorMessage(e)),
                  },
                )
              }
            >
              Save {kept.length} card{kept.length === 1 ? "" : "s"}
            </Button>
          </>
        ) : (
          <Button
            loading={draftCards.isPending}
            onClick={() =>
              draftCards.mutate(
                { topic_id: topic.id, count },
                {
                  onSuccess: (out) =>
                    setRun({ id: out.ai_run_id, cards: out.cards.map((c) => ({ ...c, keep: true })) }),
                  onError: (e) => toast.error(errorMessage(e)),
                },
              )
            }
          >
            <Sparkles className="size-4" aria-hidden /> Draft cards
          </Button>
        )
      }
    >
      {!run ? (
        <div className="flex items-center gap-2">
          <Label htmlFor="draft-count">How many, at most</Label>
          <Select id="draft-count" value={count} onChange={(e) => setCount(Number(e.target.value))} className="w-24">
            {[5, 8, 12, 20].map((n) => (
              <option key={n} value={n}>
                {n}
              </option>
            ))}
          </Select>
        </div>
      ) : (
        <ol className="space-y-3">
          {run.cards.map((c, i) => (
            <li key={i} className="space-y-1.5 rounded-md border border-border p-3">
              <label className="flex items-center gap-2 text-xs font-medium text-muted">
                <input type="checkbox" checked={c.keep} onChange={(e) => edit(i, { keep: e.target.checked })} />
                Keep card {i + 1}
              </label>
              <Textarea
                aria-label={`Card ${i + 1} prompt`}
                value={c.prompt}
                maxLength={2000}
                onChange={(e) => edit(i, { prompt: e.target.value })}
                className="min-h-14"
              />
              <Textarea
                aria-label={`Card ${i + 1} answer`}
                value={c.answer}
                maxLength={4000}
                onChange={(e) => edit(i, { answer: e.target.value })}
                className="min-h-14"
              />
            </li>
          ))}
        </ol>
      )}
    </Dialog>
  );
}

/** The topic's revision ladder: the next revision and past recall ratings. */
export function TopicRevisions({ topic: t }: { topic: TopicDetail }) {
  const tz = useTimezone();
  if (t.status !== "completed" && !t.revisions.length) return null;
  const next = t.revisions.find((r) => !r.done_at);
  const past = t.revisions.filter((r) => r.done_at);
  return (
    <section className="space-y-2">
      <h3 className="text-xs font-medium text-muted">Revisions</h3>
      {next ? (
        <p className="text-sm">
          Revision {next.step + 1} on <strong>{format(parseISO(next.due_on), "EEE d MMM")}</strong>
          <span className="text-muted"> · {next.interval_days}-day interval</span>
        </p>
      ) : (
        <p className="text-sm text-muted">Mark the topic completed to start revising it.</p>
      )}
      {past.length ? (
        <ul className="flex flex-wrap gap-1.5" aria-label="Past revisions">
          {past.map((r) => (
            <li key={r.id}>
              <Badge
                tone={r.recall! >= 4 ? "success" : r.recall! <= 2 ? "warning" : "neutral"}
                title={r.done_at ? `Done ${fmtRelative(r.done_at)}` : undefined}
              >
                {fmtDate(r.done_at!, tz, "d MMM")}: {RECALL[r.recall! - 1]?.label}
              </Badge>
            </li>
          ))}
        </ul>
      ) : null}
    </section>
  );
}
