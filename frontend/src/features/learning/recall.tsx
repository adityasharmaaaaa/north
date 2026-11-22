"use client";

import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { cn } from "@/lib/utils";

import { RECALL } from "./review-session";

/** Five recall ratings for a topic revision (1 forgot … 5 perfect). */
export function RecallButtons({
  onPick,
  disabled,
  topic,
  className,
}: {
  onPick: (recall: number) => void;
  disabled?: boolean;
  topic: string;
  className?: string;
}) {
  return (
    <div
      role="group"
      aria-label={`How well did you recall ${topic}?`}
      className={cn("flex flex-wrap gap-1.5", className)}
    >
      {RECALL.map((r) => (
        <Button
          key={r.value}
          size="sm"
          variant="secondary"
          disabled={disabled}
          title={r.hint}
          onClick={() => onPick(r.value)}
        >
          <span className="text-muted tabular-nums">{r.value}</span> {r.label}
          <span className="sr-only">: {r.hint.toLowerCase()}</span>
        </Button>
      ))}
    </div>
  );
}

/** Asked when completing a "Revise: …" task. Skipping still completes it (as recall 3). */
export function RecallDialog({
  topic,
  open,
  busy,
  onPick,
  onSkip,
  onCancel,
}: {
  topic: string;
  open: boolean;
  busy: boolean;
  onPick: (recall: number) => void;
  onSkip: () => void;
  onCancel: () => void;
}) {
  return (
    <Dialog
      open={open}
      onOpenChange={(o) => !o && onCancel()}
      title="How well did you recall it?"
      description={`Your answer sets when you revise “${topic}” next.`}
      footer={
        <Button variant="ghost" onClick={onSkip} disabled={busy}>
          Skip rating
        </Button>
      }
    >
      <RecallButtons topic={topic} onPick={onPick} disabled={busy} />
      <p className="mt-3 text-xs text-muted">Skipping keeps the same interval.</p>
    </Dialog>
  );
}
