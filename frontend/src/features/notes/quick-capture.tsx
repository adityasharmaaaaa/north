"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/input";
import { errorMessage, type S } from "@/lib/api/client";
import { fmtRelative } from "@/lib/time";

import { useNoteMutations } from "./api";

/** The dashboard's quick capture: type, save, keep going. The first line becomes the
 * title; the note is a "quick" note you can file later. */
export function QuickCapture({ recent }: { recent: S["NoteOut"][] }) {
  const [text, setText] = useState("");
  const router = useRouter();
  const { create } = useNoteMutations();

  const submit = (e?: FormEvent) => {
    e?.preventDefault();
    if (!text.trim()) return;
    create.mutate(
      { body: text.trim(), kind: "quick" },
      {
        onSuccess: (n) => {
          setText("");
          toast.success(`Saved "${n.title}"`, {
            action: { label: "Open", onClick: () => router.push(`/notes/${n.id}`) },
          });
        },
        onError: (err) => toast.error(errorMessage(err)),
      },
    );
  };

  return (
    <div className="space-y-3">
      <form onSubmit={submit} className="space-y-2">
        <label htmlFor="quick-capture" className="sr-only">
          Quick note
        </label>
        <Textarea
          id="quick-capture"
          value={text}
          onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => {
            if ((e.metaKey || e.ctrlKey) && e.key === "Enter") submit();
          }}
          placeholder="Jot something down… (⌘↵ to save)"
          className="min-h-16"
        />
        <div className="flex justify-end">
          <Button type="submit" size="sm" loading={create.isPending} disabled={!text.trim()}>
            Save note
          </Button>
        </div>
      </form>
      {recent.length ? (
        <ul className="space-y-1 text-sm">
          {recent.map((n) => (
            <li key={n.id} className="flex items-center gap-2">
              <Link href={`/notes/${n.id}`} className="min-w-0 truncate hover:text-accent">
                {n.title}
              </Link>
              <span className="ml-auto shrink-0 text-[11px] text-muted">{fmtRelative(n.updated_at)}</span>
            </li>
          ))}
        </ul>
      ) : null}
    </div>
  );
}
