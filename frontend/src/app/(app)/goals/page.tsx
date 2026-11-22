import type { Metadata } from "next";

import { GoalList } from "@/features/goals/goal-list";

export const metadata: Metadata = { title: "GoalPilot" };

export default function GoalsPage() {
  return <GoalList />;
}
