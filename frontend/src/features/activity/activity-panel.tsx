"use client";

import { Skeleton } from "@/components/ui/feedback";
import type { S } from "@/lib/api/client";
import { fmtRelative } from "@/lib/time";
import { titleCase } from "@/lib/utils";

import { useActivity } from "./api";

const HIDDEN = new Set(["sort_key"]);

export function describe(item: S["ActivityOut"]): string {
  const who = item.actor === "user" ? "" : ` by ${item.actor === "ai" ? "AI" : "the system"}`;
  if (item.action === "created") return `Created${who}`;
  if (item.action === "deleted") return `Deleted${who}`;
  const changes = Object.entries(item.changes ?? {}).filter(([k]) => !HIDDEN.has(k));
  if (item.action === "status_changed" && changes.length === 1) {
    const [, [from, to]] = changes[0] as [string, [unknown, unknown]];
    return `Status ${titleCase(String(from))} → ${titleCase(String(to))}${who}`;
  }
  if (!changes.length) return `Updated${who}`;
  return `Changed ${changes.map(([k]) => titleCase(k).toLowerCase()).join(", ")}${who}`;
}

export function ActivityPanel({ entityType, entityId }: { entityType: string; entityId: string }) {
  const { data, isLoading } = useActivity(entityType, entityId);
  if (isLoading) return <Skeleton className="h-16" />;
  if (!data?.items.length) return <p className="text-xs text-muted">No history yet.</p>;
  return (
    <ol className="relative ml-1.5 border-l border-border">
      {data.items.map((item) => (
        <li key={item.id} className="mb-3 ml-4">
          <span
            className="absolute -left-[5px] mt-1.5 size-2.5 rounded-full border-2 border-surface bg-border"
            aria-hidden
          />
          <p className="text-xs">{describe(item)}</p>
          <time
            className="text-[11px] text-muted"
            dateTime={item.created_at}
            title={new Date(item.created_at).toLocaleString()}
          >
            {fmtRelative(item.created_at)}
          </time>
        </li>
      ))}
    </ol>
  );
}
