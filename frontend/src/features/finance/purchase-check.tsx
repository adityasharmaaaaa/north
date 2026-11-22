"use client";

import { useState, type FormEvent } from "react";

import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { ErrorNote } from "@/components/ui/feedback";
import { Field, Input, Select } from "@/components/ui/input";
import { errorMessage } from "@/lib/api/client";

import { useCategories, useFinanceMutations, type Account, type PurchaseOut } from "./api";
import { parseRupees, useMoney } from "./format";

// The verdict is plain text with a coloured dot: coloured text on a soft fill is too faint.
export const VERDICT: Record<PurchaseOut["verdict"], { dot: string; label: string }> = {
  go: { dot: "bg-success", label: "Go ahead" },
  think: { dot: "bg-warning", label: "Think it over" },
  wait: { dot: "bg-danger", label: "Wait" },
};

/** "Can I afford this?" Weighs a price against free cash, budget and savings. Saves nothing. */
export function PurchaseCheckDialog({
  open,
  onOpenChange,
  accounts,
}: {
  open: boolean;
  onOpenChange: (o: boolean) => void;
  accounts: Account[];
}) {
  const money = useMoney();
  const categories = useCategories();
  const { purchaseCheck } = useFinanceMutations();
  const [price, setPrice] = useState("");
  const [accountId, setAccountId] = useState("");
  const [categoryId, setCategoryId] = useState("");
  const [usefulness, setUsefulness] = useState(3);
  const [priority, setPriority] = useState<"low" | "medium" | "high">("medium");
  const [error, setError] = useState<string | null>(null);
  const r = purchaseCheck.data;

  async function submit(e: FormEvent) {
    e.preventDefault();
    const paise = parseRupees(price);
    if (paise == null) return setError("Enter the price in rupees.");
    setError(null);
    purchaseCheck.mutate({
      price_paise: paise,
      account_id: accountId || null,
      category_id: categoryId || null,
      usefulness,
      priority,
    });
  }

  return (
    <Dialog
      open={open}
      onOpenChange={onOpenChange}
      title="Purchase check"
      description="How a purchase fits your cash, this month's budget and your savings goals. Nothing is saved."
    >
      <form onSubmit={submit} className="space-y-3">
        {error || purchaseCheck.error ? <ErrorNote message={error ?? errorMessage(purchaseCheck.error)} /> : null}
        <div className="grid grid-cols-2 gap-3">
          <Field id="pc-price" label="Price (₹)">
            <Input id="pc-price" inputMode="decimal" value={price} onChange={(e) => setPrice(e.target.value)} />
          </Field>
          <Field id="pc-account" label="Paid from">
            <Select id="pc-account" value={accountId} onChange={(e) => setAccountId(e.target.value)}>
              <option value="">Savings in general</option>
              {accounts
                .filter((a) => a.kind !== "investment")
                .map((a) => (
                  <option key={a.id} value={a.id}>
                    {a.name}
                  </option>
                ))}
            </Select>
          </Field>
          <Field id="pc-category" label="Category">
            <Select id="pc-category" value={categoryId} onChange={(e) => setCategoryId(e.target.value)}>
              <option value="">None</option>
              {categories.data
                ?.filter((c) => c.kind === "expense")
                .map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.name}
                  </option>
                ))}
            </Select>
          </Field>
          <Field id="pc-priority" label="Priority">
            <Select id="pc-priority" value={priority} onChange={(e) => setPriority(e.target.value as typeof priority)}>
              <option value="low">Low</option>
              <option value="medium">Medium</option>
              <option value="high">High</option>
            </Select>
          </Field>
        </div>
        <Field id="pc-useful" label={`How useful: ${usefulness} of 5`}>
          <input
            id="pc-useful"
            type="range"
            min={1}
            max={5}
            value={usefulness}
            onChange={(e) => setUsefulness(Number(e.target.value))}
            className="accent-[var(--accent)]"
          />
        </Field>
        <div className="flex justify-end">
          <Button type="submit" loading={purchaseCheck.isPending}>
            Check
          </Button>
        </div>
      </form>

      {r ? (
        <section aria-live="polite" className="mt-4 space-y-3 border-t border-border pt-4">
          <p className="flex items-center gap-2 text-base font-semibold">
            <span className={`size-2.5 rounded-full ${VERDICT[r.verdict].dot}`} aria-hidden />
            {VERDICT[r.verdict].label}
          </p>
          <ul className="list-disc space-y-1 pl-5 text-sm">
            {r.reasons.map((reason) => (
              <li key={reason}>{reason}</li>
            ))}
          </ul>
          <dl className="grid grid-cols-2 gap-x-4 gap-y-1 text-sm">
            <dt className="text-muted">Cash you can spend</dt>
            <dd className="text-right tabular-nums">{money(r.liquid_paise)}</dd>
            <dt className="text-muted">Due in the next 30 days</dt>
            <dd className="text-right tabular-nums">−{money(r.commitments_paise)}</dd>
            <dt className="text-muted">Free cash</dt>
            <dd className="text-right tabular-nums">{money(r.free_cash_paise)}</dd>
            <dt className="text-muted">Free cash after</dt>
            <dd className={`text-right tabular-nums ${r.free_after_paise < 0 ? "text-danger" : ""}`}>
              {money(r.free_after_paise)}
            </dd>
            {r.budget_room_paise != null ? (
              <>
                <dt className="text-muted">Budget left this month</dt>
                <dd className="text-right tabular-nums">{money(r.budget_room_paise)}</dd>
              </>
            ) : null}
            <dt className="text-muted">Months of saving</dt>
            <dd className="text-right tabular-nums">{r.months_of_saving ?? "–"}</dd>
          </dl>
          {r.goals.length ? (
            <ul className="space-y-1 text-sm">
              {r.goals.map((g) => (
                <li key={g.savings_id} className="flex justify-between gap-2">
                  <span className="truncate">{g.name}</span>
                  <span className="shrink-0 text-xs text-muted tabular-nums">
                    {g.affected
                      ? `${Math.round(g.progress_before * 100)}% → ${Math.round(g.progress_after * 100)}%${
                          g.delay_days ? ` · ${g.delay_days} days later` : ""
                        }`
                      : "Not affected"}
                  </span>
                </li>
              ))}
            </ul>
          ) : null}
        </section>
      ) : null}
    </Dialog>
  );
}
