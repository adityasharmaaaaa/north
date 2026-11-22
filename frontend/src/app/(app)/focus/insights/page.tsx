import type { Metadata } from "next";

import { FocusInsights } from "@/features/focus/insights-view";

export const metadata: Metadata = { title: "Focus insights" };

export default function FocusInsightsPage() {
  return <FocusInsights />;
}
