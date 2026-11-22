import type { Metadata } from "next";

import { FitnessView } from "@/features/fitness/fitness-view";

export const metadata: Metadata = { title: "Fitness" };

export default function FitnessPage() {
  return <FitnessView />;
}
