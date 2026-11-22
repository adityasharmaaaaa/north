import type { Metadata } from "next";

import { GoalDetailView } from "@/features/goals/goal-detail";

export const metadata: Metadata = { title: "Goal" };

export default async function GoalPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return <GoalDetailView id={id} />;
}
