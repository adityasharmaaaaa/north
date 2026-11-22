import type { Metadata } from "next";
import { Suspense } from "react";

import { ReviewView } from "@/features/learning/review-view";

export const metadata: Metadata = { title: "Review" };

export default function ReviewPage() {
  // ReviewView reads ?mode=cards and ?topic= for a card session.
  return (
    <Suspense>
      <ReviewView />
    </Suspense>
  );
}
