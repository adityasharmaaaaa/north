import type { Plan, PlanMilestone, PlanTask } from "./api";

/** Pure, immutable edits to a GoalPilot draft. Removing a task also removes every
 * dependency on it, so the plan the server receives is always a valid graph. */

export function planMinutes(plan: Plan): number {
  return plan.milestones.reduce((sum, m) => sum + milestoneMinutes(m), 0);
}

export function milestoneMinutes(m: PlanMilestone): number {
  return m.tasks.reduce((sum, t) => sum + t.estimated_minutes, 0);
}

export function taskCount(plan: Plan): number {
  return plan.milestones.reduce((n, m) => n + m.tasks.length, 0);
}

export function updateMilestone(plan: Plan, mi: number, patch: Partial<PlanMilestone>): Plan {
  return { ...plan, milestones: plan.milestones.map((m, i) => (i === mi ? { ...m, ...patch } : m)) };
}

export function updateTask(plan: Plan, mi: number, ti: number, patch: Partial<PlanTask>): Plan {
  const m = plan.milestones[mi]!;
  return updateMilestone(plan, mi, { tasks: m.tasks.map((t, i) => (i === ti ? { ...t, ...patch } : t)) });
}

function dropDeps(plan: Plan, keys: Set<string>): Plan {
  return {
    ...plan,
    milestones: plan.milestones.map((m) => ({
      ...m,
      tasks: m.tasks.map((t) =>
        t.depends_on.some((d) => keys.has(d)) ? { ...t, depends_on: t.depends_on.filter((d) => !keys.has(d)) } : t,
      ),
    })),
  };
}

export function removeTask(plan: Plan, mi: number, ti: number): Plan {
  const key = plan.milestones[mi]!.tasks[ti]!.key;
  const m = plan.milestones[mi]!;
  return dropDeps(updateMilestone(plan, mi, { tasks: m.tasks.filter((_, i) => i !== ti) }), new Set([key]));
}

export function removeMilestone(plan: Plan, mi: number): Plan {
  const keys = new Set(plan.milestones[mi]!.tasks.map((t) => t.key));
  return dropDeps({ ...plan, milestones: plan.milestones.filter((_, i) => i !== mi) }, keys);
}

export function nextKey(plan: Plan): string {
  const used = new Set(plan.milestones.flatMap((m) => m.tasks.map((t) => t.key)));
  let n = used.size + 1;
  while (used.has(`t${n}`)) n++;
  return `t${n}`;
}

export function addTask(plan: Plan, mi: number, title = "New task"): Plan {
  const task: PlanTask = {
    key: nextKey(plan),
    title,
    description: null,
    estimated_minutes: 60,
    priority: "medium",
    difficulty: null,
    energy: null,
    depends_on: [],
    topic_id: null,
  };
  const m = plan.milestones[mi]!;
  return updateMilestone(plan, mi, { tasks: [...m.tasks, task] });
}

export function addMilestone(plan: Plan, title = "New milestone"): Plan {
  return {
    ...plan,
    milestones: [...plan.milestones, { title, description: null, target_date: null, tasks: [] }],
  };
}

/** Problems the server would reject, shown before the user tries to approve. */
export function planProblems(plan: Plan): string[] {
  const problems: string[] = [];
  if (!plan.title.trim()) problems.push("The goal needs a title.");
  if (plan.milestones.length === 0) problems.push("Keep at least one milestone.");
  plan.milestones.forEach((m, i) => {
    if (!m.title.trim()) problems.push(`Milestone ${i + 1} needs a title.`);
    m.tasks.forEach((t) => {
      if (!t.title.trim()) problems.push(`A task in “${m.title || `milestone ${i + 1}`}” needs a title.`);
      if (!(t.estimated_minutes >= 5))
        problems.push(`“${t.title || "A task"}” needs an estimate of at least 5 minutes.`);
    });
  });
  return problems;
}
