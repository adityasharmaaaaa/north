"use client";

import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";

import type { Scope } from "./api";

export interface ScopeRequest {
  action: "move" | "edit" | "delete";
  recurring: boolean;
  fixed: boolean;
  resolve: (choice: { scope: Scope; confirmFixed: boolean } | null) => void;
}

/** Asks which occurrences an edit applies to (recurring events) and/or confirms moving a
 * fixed event (invariant 6). Resolves null when cancelled. */
export function ScopeDialog({ request }: { request: ScopeRequest | null }) {
  if (!request) return null;
  const verb = request.action === "delete" ? "Delete" : request.action === "move" ? "Move" : "Save";
  const choose = (scope: Scope) => request.resolve({ scope, confirmFixed: request.fixed });
  return (
    <Dialog
      open
      onOpenChange={(o) => !o && request.resolve(null)}
      title={request.recurring ? `${verb} recurring event` : "Move a fixed event?"}
      description={
        request.fixed && request.action === "move"
          ? "This event is marked fixed — nothing moves it without your say-so."
          : undefined
      }
      footer={
        <Button variant="secondary" onClick={() => request.resolve(null)}>
          Cancel
        </Button>
      }
    >
      <div className="flex flex-col gap-2">
        {request.recurring ? (
          <>
            <Button variant="secondary" className="justify-start" onClick={() => choose("this")}>
              This event only
            </Button>
            <Button variant="secondary" className="justify-start" onClick={() => choose("following")}>
              This and following events
            </Button>
            <Button variant="secondary" className="justify-start" onClick={() => choose("all")}>
              All events in the series
            </Button>
          </>
        ) : (
          <Button onClick={() => choose("all")}>Move it anyway</Button>
        )}
      </div>
    </Dialog>
  );
}

export function askScope(
  set: (r: ScopeRequest | null) => void,
  action: ScopeRequest["action"],
  recurring: boolean,
  fixed: boolean,
): Promise<{ scope: Scope; confirmFixed: boolean } | null> {
  if (!recurring && !(fixed && action === "move")) return Promise.resolve({ scope: "all", confirmFixed: false });
  return new Promise((resolve) =>
    set({
      action,
      recurring,
      fixed,
      resolve: (choice) => {
        set(null);
        resolve(choice);
      },
    }),
  );
}
