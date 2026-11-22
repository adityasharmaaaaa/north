import { ArrowRight } from "lucide-react";
import Link from "next/link";

import { Markdown } from "@/components/ui/markdown";
import type { S } from "@/lib/api/client";

type Suggestion = S["Suggestion"];

/** Where a suggestion can be acted on. The AI only ever points; nothing is applied. */
export function suggestionHref(s: Suggestion, today: string): string | null {
  switch (s.action) {
    case "plan":
      return "/planner";
    case "what_if":
      return "/planner#what-if";
    case "review_cards":
      return "/learning/review";
    case "goal":
      return s.goal_id ? `/goals/${s.goal_id}` : null;
    case "journal":
      return `/journal/${today}`;
    default:
      return null;
  }
}

const ACTION_LABEL: Record<Suggestion["action"], string> = {
  plan: "Open planner",
  what_if: "Try a what-if",
  review_cards: "Review cards",
  goal: "Open goal",
  journal: "Open journal",
  none: "",
};

export function NarrativeView({ narrative, today }: { narrative: S["Narrative"]; today: string }) {
  return (
    <div className="space-y-3">
      <p className="font-display text-lg leading-snug font-medium">{narrative.headline}</p>
      <div className="text-sm">
        <Markdown source={narrative.body} />
      </div>
      {narrative.suggestions.length ? (
        <ul className="space-y-1.5" aria-label="Suggestions">
          {narrative.suggestions.map((s, i) => {
            const href = suggestionHref(s, today);
            return (
              <li key={i} className="flex flex-wrap items-baseline gap-x-2 gap-y-1 text-sm">
                <span className="text-accent" aria-hidden>
                  →
                </span>
                <span className="min-w-0 flex-1">{s.text}</span>
                {href ? (
                  <Link href={href} className="inline-flex items-center gap-1 text-xs text-accent hover:underline">
                    {ACTION_LABEL[s.action]}
                    <ArrowRight className="size-3" aria-hidden />
                  </Link>
                ) : null}
              </li>
            );
          })}
        </ul>
      ) : null}
    </div>
  );
}
