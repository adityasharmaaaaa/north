"use client";

import { AlertTriangle, FileText, Loader2, MoreHorizontal, Paperclip, Upload } from "lucide-react";
import { useId, useRef, type ChangeEvent } from "react";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import { Menu, MenuContent, MenuItem, MenuTrigger } from "@/components/ui/menu";
import { ApiError, errorMessage } from "@/lib/api/client";
import { fmtRelative } from "@/lib/time";

import { documentFileUrl, fmtBytes, useDocumentMutations, useDocuments, type Doc, type DocLinks } from "./api";

export const ACCEPT = ".pdf,.md,.markdown,.txt,application/pdf,text/plain,text/markdown";

/** PDFs and text files attached to a note, topic or project. Uploads are indexed for search
 * as they arrive; a file without text (a scan) is kept and marked. */
export function DocumentsPanel({ links, title = "Attachments" }: { links: DocLinks; title?: string }) {
  const docs = useDocuments(links);
  const { upload } = useDocumentMutations();
  const input = useRef<HTMLInputElement>(null);
  const headingId = useId();

  const onFiles = async (e: ChangeEvent<HTMLInputElement>) => {
    const files = Array.from(e.target.files ?? []);
    e.target.value = "";
    for (const file of files) {
      try {
        const doc = await upload.mutateAsync({ file, links });
        if (doc.status === "failed") toast.warning(`${doc.title}: ${doc.error ?? "could not be indexed"}`);
        else toast.success(`${doc.title} uploaded and indexed`);
      } catch (err) {
        toast.error(err instanceof ApiError && err.code === "document_duplicate" ? err.message : errorMessage(err));
      }
    }
  };

  return (
    <section aria-labelledby={headingId} className="space-y-2">
      <div className="flex items-center justify-between gap-2">
        <h2 id={headingId} className="text-xs font-medium text-muted">
          {title}
        </h2>
        <Button size="sm" variant="ghost" onClick={() => input.current?.click()} loading={upload.isPending}>
          <Upload className="size-3.5" /> Upload
        </Button>
        <input
          ref={input}
          type="file"
          accept={ACCEPT}
          multiple
          className="sr-only"
          tabIndex={-1}
          aria-label="Upload PDF or text files"
          onChange={onFiles}
        />
      </div>
      {docs.data?.length ? (
        <ul className="space-y-1 text-sm">
          {docs.data.map((d) => (
            <DocumentRow key={d.id} doc={d} />
          ))}
        </ul>
      ) : (
        <p className="text-xs text-muted">
          {docs.isLoading ? "Loading…" : "PDFs and text files, up to 25 MB. Their text becomes searchable."}
        </p>
      )}
    </section>
  );
}

function DocumentRow({ doc }: { doc: Doc }) {
  const { rename, reindex, remove } = useDocumentMutations();
  const onError = (e: unknown) => toast.error(errorMessage(e));
  return (
    <li className="group flex items-center gap-2">
      {doc.status === "failed" ? (
        <AlertTriangle className="size-3.5 shrink-0 text-warning" aria-label="Not indexed" />
      ) : doc.status === "pending" ? (
        <Loader2 className="size-3.5 shrink-0 animate-spin text-muted" aria-label="Indexing" />
      ) : doc.kind === "pdf" ? (
        <FileText className="size-3.5 shrink-0 text-muted" aria-hidden />
      ) : (
        <Paperclip className="size-3.5 shrink-0 text-muted" aria-hidden />
      )}
      <a
        href={documentFileUrl(doc.id)}
        target="_blank"
        rel="noopener"
        className="min-w-0 truncate hover:text-accent"
        title={doc.status === "failed" ? (doc.error ?? undefined) : `Added ${fmtRelative(doc.created_at)}`}
      >
        {doc.title}
      </a>
      <span className="ml-auto shrink-0 text-[10px] text-muted tabular-nums">
        {doc.page_count ? `${doc.page_count} p · ` : ""}
        {fmtBytes(doc.byte_size)}
      </span>
      <Menu>
        <MenuTrigger
          aria-label={`${doc.title} actions`}
          className="rounded p-1 text-muted opacity-60 group-hover:opacity-100 hover:bg-surface-2 focus-visible:opacity-100"
        >
          <MoreHorizontal className="size-3.5" />
        </MenuTrigger>
        <MenuContent>
          <MenuItem
            onSelect={() => {
              const title = prompt("Rename document", doc.title)?.trim();
              if (title && title !== doc.title) rename.mutate({ id: doc.id, title }, { onError });
            }}
          >
            Rename
          </MenuItem>
          <MenuItem onSelect={() => reindex.mutate(doc.id, { onError })}>Re-index</MenuItem>
          <MenuItem
            danger
            onSelect={() => {
              if (confirm(`Delete "${doc.title}"? The file is removed from the server.`))
                remove.mutate(doc.id, { onError });
            }}
          >
            Delete
          </MenuItem>
        </MenuContent>
      </Menu>
    </li>
  );
}
