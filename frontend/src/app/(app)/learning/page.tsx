import type { Metadata } from "next";

import { LearningHome } from "@/features/learning/learning-home";

export const metadata: Metadata = { title: "Learning" };

export default function LearningPage() {
  return <LearningHome />;
}
