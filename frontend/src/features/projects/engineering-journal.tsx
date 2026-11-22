"use client";

import { NotebookText, Plus } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import { EmptyState, Skeleton } from "@/components/ui/feedback";
import { useTimezone } from "@/features/me/api";
import { useNoteMutations, useNotes } from "@/features/notes/api";
import { errorMessage } from "@/lib/api/client";
import { fmtDate } from "@/lib/time";

import type { ProjectDetail } from "./api";

/** The project's engineering journal: its notes of kind `engineering`, newest first. */
export function EngineeringJournal({ project }: { project: ProjectDetail }) {
  const tz = useTimezone();
  const router = useRouter();
  const notes = useNotes({ project_id: project.id, kind: "engineering" });
  const { create } = useNoteMutations();

  const newEntry = () =>
    create.mutate(
      {
        title: `${project.name} · ${fmtDate(new Date().toISOString(), tz, "d MMM yyyy HH:mm")}`,
        kind: "engineering",
        project_id: project.id,
      },
      {
        onSuccess: (n) => router.push(`/notes/${n.id}?edit=1`),
        onError: (e) => toast.error(errorMessage(e)),
      },
    );

  return (
    <div className="space-y-3">
      <div className="flex items-center justify-between gap-2">
        <p className="text-xs text-muted">Decisions, debugging notes and what changed, as you go.</p>
        <Button size="sm" variant="secondary" onClick={newEntry} loading={create.isPending}>
          <Plus className="size-3.5" /> New entry
        </Button>
      </div>
      {notes.isLoading ? (
        <Skeleton className="h-24" />
      ) : notes.data?.length ? (
        <ul className="divide-y divide-border rounded-md border border-border">
          {notes.data.map((n) => (
            <li key={n.id}>
              <Link href={`/notes/${n.id}`} className="block px-3 py-2.5 hover:bg-surface-2/60">
                <span className="flex items-center gap-2 text-sm">
                  <span className="truncate font-medium">{n.title}</span>
                  <span className="ml-auto shrink-0 text-[11px] text-muted">{fmtDate(n.created_at, tz, "d MMM")}</span>
                </span>
                {n.snippet ? <span className="mt-0.5 line-clamp-2 block text-xs text-muted">{n.snippet}</span> : null}
              </Link>
            </li>
          ))}
        </ul>
      ) : (
        <EmptyState icon={<NotebookText className="size-5" />} title="No journal entries for this project yet" />
      )}
    </div>
  );
}
