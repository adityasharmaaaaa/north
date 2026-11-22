import type { Metadata } from "next";
import { Suspense } from "react";

import { SubjectView } from "@/features/learning/subject-view";

export const metadata: Metadata = { title: "Subject" };

export default async function SubjectPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  // SubjectView reads ?topic= for the open topic sheet.
  return (
    <Suspense>
      <SubjectView id={id} />
    </Suspense>
  );
}
