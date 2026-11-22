import type { Metadata } from "next";

import { NoteEditorView } from "@/features/notes/note-editor";

export const metadata: Metadata = { title: "Note" };

export default async function NotePage({
  params,
  searchParams,
}: {
  params: Promise<{ id: string }>;
  searchParams: Promise<{ edit?: string }>;
}) {
  const { id } = await params;
  const { edit } = await searchParams;
  return <NoteEditorView id={id} startEditing={edit === "1"} />;
}
