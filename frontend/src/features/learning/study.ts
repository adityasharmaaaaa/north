"use client";

import { useQueryClient } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { toast } from "sonner";

import { useFocusMutations } from "@/features/focus/api";
import { useTaskMutations } from "@/features/tasks/api";
import { errorMessage } from "@/lib/api/client";

import { invalidateLearning, useLearningMutations } from "./api";

interface StudyTopic {
  id: string;
  title: string;
  status: "not_started" | "learning" | "completed";
}

/** "Study this": either a task linked to the topic (so the planner can schedule it), or a
 * focus session on the topic right now. Either way a not-started topic becomes "learning". */
export function useStudyActions() {
  const router = useRouter();
  const qc = useQueryClient();
  const { create } = useTaskMutations();
  const { start } = useFocusMutations();
  const { updateTopic } = useLearningMutations();
  const [busy, setBusy] = useState<string | null>(null);

  const markLearning = async (t: StudyTopic) => {
    if (t.status === "not_started") await updateTopic.mutateAsync({ id: t.id, status: "learning" });
  };

  return {
    busy,
    async createTask(t: StudyTopic, opts: { goalId?: string | null; minutes?: number } = {}) {
      setBusy(`task:${t.id}`);
      try {
        await create.mutateAsync({
          title: `Study: ${t.title}`,
          topic_id: t.id,
          goal_id: opts.goalId ?? null,
          estimated_minutes: opts.minutes ?? 60,
        });
        await markLearning(t);
        await invalidateLearning(qc);
        toast.success("Study task added", {
          description: "The planner can now fit it into your week.",
          action: { label: "Open tasks", onClick: () => router.push("/tasks") },
        });
      } catch (e) {
        toast.error(errorMessage(e));
      } finally {
        setBusy(null);
      }
    },
    async startFocus(t: StudyTopic) {
      setBusy(`focus:${t.id}`);
      try {
        await start.mutateAsync({ mode: "pomodoro", topic_id: t.id });
        await markLearning(t);
        router.push("/focus");
      } catch (e) {
        toast.error(errorMessage(e));
      } finally {
        setBusy(null);
      }
    },
  };
}
