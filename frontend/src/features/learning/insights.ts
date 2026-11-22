import type { Column } from "@/components/ui/chart";
import { weekLabel } from "@/features/focus/insights";
import type { S } from "@/lib/api/client";

import { CONFIDENCE_LABEL, SWATCH } from "./options";

export type LearningAnalytics = S["LearningAnalytics"];

/** Weekly study minutes stacked by subject, in subject order. */
export function subjectColumns(a: LearningAnalytics): Column[] {
  const names = new Map(a.subjects.map((s) => [s.id, s]));
  return a.weekly.map((w) => ({
    key: w.week_start,
    label: weekLabel(w.week_start),
    segments: w.by_subject.map((x) => {
      const s = names.get(x.subject_id);
      return {
        key: x.subject_id,
        value: x.minutes,
        className: s ? SWATCH[s.color] : "bg-border",
      };
    }),
  }));
}

/** Minutes per subject over the whole window, largest first. */
export function subjectTotals(a: LearningAnalytics): { subject: S["SubjectRef"]; minutes: number }[] {
  const totals = new Map<string, number>();
  for (const w of a.weekly)
    for (const x of w.by_subject) totals.set(x.subject_id, (totals.get(x.subject_id) ?? 0) + x.minutes);
  return a.subjects
    .map((subject) => ({ subject, minutes: totals.get(subject.id) ?? 0 }))
    .filter((t) => t.minutes > 0)
    .sort((x, y) => y.minutes - x.minutes);
}

/** Running total of completed topics at the end of each week. */
export function cumulativeCompleted(a: LearningAnalytics): number[] {
  let total = a.topics_completed_before;
  return a.weekly.map((w) => (total += w.topics_completed));
}

/** Card and revision adherence together, or null when nothing was due and done. */
export function adherence(a: LearningAnalytics): { onTime: number; total: number; rate: number | null } {
  const onTime = a.card_adherence.on_time + a.revision_adherence.on_time;
  const total = a.card_adherence.total + a.revision_adherence.total;
  return { onTime, total, rate: total ? onTime / total : null };
}

/** Study days as week columns (the window starts on a week start), padded at the end. */
export function dayColumns(days: S["StudyDay"][]): (S["StudyDay"] | null)[][] {
  const cols: (S["StudyDay"] | null)[][] = [];
  for (let i = 0; i < days.length; i += 7) {
    const week: (S["StudyDay"] | null)[] = days.slice(i, i + 7);
    while (week.length < 7) week.push(null);
    cols.push(week);
  }
  return cols;
}

/** Heat level of a study day: 0 none, then quarter steps up to two hours or more. */
export function studyLevel(minutes: number): number {
  if (minutes <= 0) return 0;
  return Math.min(1, Math.ceil(minutes / 30) / 4);
}

export function confidenceLabel(level: number | null | undefined): string {
  return level ? `${level} · ${CONFIDENCE_LABEL[level]}` : "Not rated";
}
