import type { Metadata } from "next";

import { LearningInsights } from "@/features/learning/insights-view";

export const metadata: Metadata = { title: "Learning insights" };

export default function LearningInsightsPage() {
  return <LearningInsights />;
}
