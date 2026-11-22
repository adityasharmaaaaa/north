import type { Metadata } from "next";

import { PilotView } from "@/features/goalpilot/pilot-view";

export const metadata: Metadata = { title: "Plan a goal with AI" };

export default function GoalPilotPage() {
  return <PilotView />;
}
