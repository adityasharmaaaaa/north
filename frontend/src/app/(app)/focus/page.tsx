import type { Metadata } from "next";
import { Suspense } from "react";

import { FocusView } from "@/features/focus/focus-view";

export const metadata: Metadata = { title: "Deep Work" };

export default function FocusPage() {
  return (
    <Suspense>
      <FocusView />
    </Suspense>
  );
}
