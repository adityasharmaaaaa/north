"use client";

import { useState } from "react";

import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { api, unwrap } from "@/lib/api/client";

import { useTaskMutations } from "./api";

/** Completing a task offers to cancel its future planned sessions (invariant 8). The API is
 * asked first whether there are any; the user only sees a prompt when it matters. */
export function useCompleteTask() {
  const { update, move } = useTaskMutations();
  const [pending, setPending] = useState<{
    id: string;
    count: number;
    viaMove?: { afterId?: string | null; beforeId?: string | null };
  } | null>(null);

  async function complete(id: string, viaMove?: { afterId?: string | null; beforeId?: string | null }) {
    const detail = await unwrap(api.GET("/api/v1/tasks/{task_id}", { params: { path: { task_id: id } } }));
    if (detail.future_planned_sessions > 0) {
      setPending({ id, count: detail.future_planned_sessions, viaMove });
      return;
    }
    await run(id, false, viaMove);
  }

  async function run(id: string, cancel: boolean, viaMove?: { afterId?: string | null; beforeId?: string | null }) {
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

  const dialog = (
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
  );

  return { complete, dialog, busy: update.isPending || move.isPending };
}
