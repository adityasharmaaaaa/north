import type { Metadata } from "next";
import { Suspense } from "react";

import { PilotView } from "@/features/goalpilot/pilot-view";

export const metadata: Metadata = { title: "Plan a goal with AI" };

export default function GoalPilotPage() {
  return (
    <Suspense>
      <PilotView />
    </Suspense>
  );
}
