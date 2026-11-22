"use client";

import { BookOpen, FileText, NotebookText, Sparkles } from "lucide-react";
import Link from "next/link";

import { Badge } from "@/components/ui/badge";
import { EmptyState, ErrorNote, Skeleton } from "@/components/ui/feedback";
import { splitMarks } from "@/features/notes/text";
import { errorMessage } from "@/lib/api/client";

import { hitHref, useKnowledgeSearch, type SearchHit, type SourceKind } from "./api";

const KIND: Record<SourceKind, { label: string; icon: typeof FileText }> = {
  note: { label: "Note", icon: NotebookText },
  document: { label: "Document", icon: FileText },
  journal: { label: "Journal", icon: BookOpen },
};

/** Hybrid search results across notes, documents and the journal: one row per source,
 * showing its best-matching passage. */
export function KnowledgeResults({ q, kinds }: { q: string; kinds?: SourceKind[] }) {
  const search = useKnowledgeSearch(q, { kinds });
  if (search.error) return <ErrorNote message={errorMessage(search.error)} />;
  if (search.isLoading)
    return (
      <div className="space-y-2">
        {[0, 1, 2].map((i) => (
          <Skeleton key={i} className="h-16" />
        ))}
      </div>
    );
  const hits = search.data?.hits ?? [];
  if (!hits.length)
    return (
      <EmptyState
        icon={<Sparkles className="size-6" />}
        title="Nothing close in meaning"
        description="Try describing the idea in other words. Uploaded PDFs and journal entries are searched too."
      />
    );
  return (
    <ul className="divide-y divide-border rounded-lg border border-border bg-surface" aria-label="Search results">
      {hits.map((h) => (
        <HitRow key={`${h.source_kind}-${h.source_id}`} hit={h} />
      ))}
    </ul>
  );
}

export function HitRow({ hit }: { hit: SearchHit }) {
  const { label, icon: Icon } = KIND[hit.source_kind];
  const external = hit.source_kind === "document";
  const body = (
    <>
      <div className="flex items-center gap-2">
        <Icon className="size-4 shrink-0 text-muted" aria-hidden />
        <span className="truncate text-sm font-medium">{hit.title}</span>
        <Badge className="ml-auto shrink-0">
          {label}
          {hit.page ? ` · p. ${hit.page}` : ""}
        </Badge>
      </div>
      {hit.heading ? <p className="mt-0.5 truncate text-[11px] text-muted">{hit.heading}</p> : null}
      <p className="mt-1 line-clamp-2 text-xs text-muted">
        {splitMarks(hit.snippet).map((p, i) =>
          p.mark ? (
            <mark key={i} className="rounded-sm bg-accent-soft px-0.5 text-text">
              {p.text}
            </mark>
          ) : (
            <span key={i}>{p.text}</span>
          ),
        )}
      </p>
    </>
  );
  const cls = "block px-4 py-3 hover:bg-surface-2/60";
  return (
    <li>
      {external ? (
        <a href={hitHref(hit)} target="_blank" rel="noopener" className={cls}>
          {body}
        </a>
      ) : (
        <Link href={hitHref(hit)} className={cls}>
          {body}
        </Link>
      )}
    </li>
  );
}
