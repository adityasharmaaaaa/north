"use client";

import { useState } from "react";

import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { useReviewMutations } from "@/features/learning/api";
import { RecallDialog } from "@/features/learning/recall";
import { api, errorMessage, unwrap } from "@/lib/api/client";

import { useTaskMutations } from "./api";

type ViaMove = { afterId?: string | null; beforeId?: string | null };

/** Completing a task offers to cancel its future planned sessions (invariant 8). The API is
 * asked first whether there are any; the user only sees a prompt when it matters.
 * A "Revise: <topic>" task asks for a recall rating first, which sets the next revision;
 * skipping it completes the task as usual (counted as recall 3). */
export function useCompleteTask() {
  const { update, move } = useTaskMutations();
  const { completeRevision } = useReviewMutations();
  const [recall, setRecall] = useState<{
    id: string;
    revisionId: string;
    topic: string;
    count: number;
    viaMove?: ViaMove;
  } | null>(null);
  const [pending, setPending] = useState<{
    id: string;
    count: number;
    viaMove?: { afterId?: string | null; beforeId?: string | null };
  } | null>(null);

  async function complete(id: string, viaMove?: ViaMove) {
    const detail = await unwrap(api.GET("/api/v1/tasks/{task_id}", { params: { path: { task_id: id } } }));
    if (detail.revision_id) {
      setRecall({
        id,
        revisionId: detail.revision_id,
        topic: detail.topic?.title ?? detail.title,
        count: detail.future_planned_sessions,
        viaMove,
      });
      return;
    }
    await afterRecall(id, detail.future_planned_sessions, viaMove);
  }

  async function afterRecall(id: string, count: number, viaMove?: ViaMove) {
    if (count > 0) {
      setPending({ id, count, viaMove });
      return;
    }
    await run(id, false, viaMove);
  }

  async function run(id: string, cancel: boolean, viaMove?: ViaMove) {
    if (viaMove) {
      await move.mutateAsync({
        id,
        status: "completed",
        after_id: viaMove.afterId ?? null,
        before_id: viaMove.beforeId ?? null,
        cancel_future_sessions: cancel,
      });
    } else {
      await update.mutateAsync({ id, status: "completed", cancel_future_sessions: cancel });
    }
  }

  async function rate(value: number) {
    const r = recall!;
    try {
      // Rating completes the task server-side (future sessions are kept).
      await completeRevision.mutateAsync({ id: r.revisionId, recall: value });
      setRecall(null);
      toast.success("Revision done. The next one is scheduled.");
    } catch (e) {
      toast.error(errorMessage(e));
    }
  }

  const recallDialog = (
    <RecallDialog
      open={!!recall}
      topic={recall?.topic ?? ""}
      busy={completeRevision.isPending}
      onPick={(v) => void rate(v)}
      onSkip={() => {
        const r = recall!;
        setRecall(null);
        void afterRecall(r.id, r.count, r.viaMove);
      }}
      onCancel={() => setRecall(null)}
    />
  );

  const dialog = (
    <>
      {recallDialog}
      <Dialog
        open={!!pending}
        onOpenChange={(o) => !o && setPending(null)}
        title="Cancel upcoming sessions?"
        description={
          pending
            ? `This task has ${pending.count} planned session${pending.count === 1 ? "" : "s"} still ahead on your calendar.`
            : undefined
        }
        footer={
          <>
            <Button
              variant="secondary"
              onClick={async () => {
                const p = pending!;
                setPending(null);
                await run(p.id, false, p.viaMove);
              }}
            >
              Keep them
            </Button>
            <Button
              onClick={async () => {
                const p = pending!;
                setPending(null);
                await run(p.id, true, p.viaMove);
              }}
            >
              Cancel sessions
            </Button>
          </>
        }
      >
        <p className="text-sm text-muted">Past sessions stay in your history either way.</p>
      </Dialog>
    </>
  );

  return { complete, dialog, busy: update.isPending || move.isPending || completeRevision.isPending };
}
