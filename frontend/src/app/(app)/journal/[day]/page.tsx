import type { Metadata } from "next";

import { JournalDayView } from "@/features/journal/journal-day";

export const metadata: Metadata = { title: "Journal" };

export default async function JournalDayPage({ params }: { params: Promise<{ day: string }> }) {
  const { day } = await params;
  return <JournalDayView day={day} />;
}
