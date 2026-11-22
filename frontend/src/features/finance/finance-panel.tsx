"use client";

import { ProgressBar } from "@/components/ui/progress";

import type { FinanceToday } from "./api";
import { DueRow } from "./overview";
import { useMoney } from "./format";

/** The dashboard's "Spending this month": spent against the total budget, the biggest
 * categories, and payments due today or overdue (recorded with one click). */
export function SpendingSummary({ today: t }: { today: FinanceToday }) {
  const money = useMoney();
  const share = t.budget_total_paise ? t.spent_paise / t.budget_total_paise : null;
  return (
    <div className="space-y-3">
      <div className="space-y-1">
        <p className="flex items-baseline justify-between gap-2 text-sm">
          <span className="text-muted">Spent</span>
          <span className="font-semibold tabular-nums">
            {money(t.spent_paise)}
            {t.budget_total_paise ? (
              <span className="font-normal text-muted"> / {money(t.budget_total_paise)}</span>
            ) : null}
          </span>
        </p>
        {share != null ? (
          <ProgressBar
            value={share}
            label="Spending against budget"
            tone={share > 1 ? "danger" : share > 0.85 ? "warning" : "accent"}
          />
        ) : null}
      </div>
      {t.top_categories.length ? (
        <ul className="space-y-1 text-sm">
          {t.top_categories.map((c) => (
            <li key={c.category_id ?? "none"} className="flex justify-between gap-2">
              <span className="truncate">{c.name}</span>
              <span className="text-xs text-muted tabular-nums">{money(c.spent_paise)}</span>
            </li>
          ))}
        </ul>
      ) : (
        <p className="text-xs text-muted">Nothing spent this month yet.</p>
      )}
      {t.due.length ? (
        <ul className="divide-y divide-border border-t border-border">
          {t.due.map((r) => (
            <DueRow key={r.id} r={r} />
          ))}
        </ul>
      ) : null}
    </div>
  );
}
