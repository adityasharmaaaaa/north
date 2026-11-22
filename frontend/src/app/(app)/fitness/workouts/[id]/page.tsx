import type { Metadata } from "next";

import { WorkoutView } from "@/features/fitness/workout-view";

export const metadata: Metadata = { title: "Workout" };

export default async function WorkoutPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return <WorkoutView id={id} />;
}
