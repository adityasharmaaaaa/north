"use client";

import { CalendarClock, PiggyBank, SkipForward } from "lucide-react";
import { useState, type FormEvent } from "react";
import { toast } from "sonner";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { Segmented } from "@/components/ui/chart";
import { ErrorNote } from "@/components/ui/feedback";
import { Field, Input, Select } from "@/components/ui/input";
import { ProgressBar } from "@/components/ui/progress";
import { errorMessage } from "@/lib/api/client";

import { useCategories, useFinanceMutations, type FinanceSummary, type Recurring, type TxnKind } from "./api";
import { CADENCE_LABEL, dayLabel, monthLabel, parseRupees, useMoney } from "./format";

const KINDS: { value: TxnKind; label: string }[] = [
  { value: "expense", label: "Expense" },
  { value: "income", label: "Income" },
  { value: "transfer", label: "Transfer" },
];

/** The account and category used last for a kind, falling back to the first account. */
export function lastUsed(s: FinanceSummary, kind: TxnKind): { account: string; category: string } {
  const lu = s.last_used;
  const acc = kind === "income" ? lu.income_account_id : lu.expense_account_id;
  const cat = kind === "income" ? lu.income_category_id : kind === "expense" ? lu.expense_category_id : null;
  return {
    account: acc && s.accounts.some((a) => a.id === acc) ? acc : (s.accounts[0]?.id ?? ""),
    category: cat ?? "",
  };
}

/** Add a transaction in a few keystrokes. The account and category start on the ones used last. */
export function QuickAdd({ summary: s }: { summary: FinanceSummary }) {
  const categories = useCategories();
  const { addTxn } = useFinanceMutations();
  const accounts = s.accounts;
  const [kind, setKindState] = useState<TxnKind>("expense");
  const [amount, setAmount] = useState("");
  const [accountId, setAccountId] = useState(() => lastUsed(s, "expense").account);
  const [toId, setToId] = useState("");
  const [categoryId, setCategoryId] = useState(() => lastUsed(s, "expense").category);
  const [note, setNote] = useState("");
  const [day, setDay] = useState(s.date);
  const [error, setError] = useState<string | null>(null);

  // Switching kind starts from what was used last for that kind.
  function setKind(next: TxnKind) {
    const lu = lastUsed(s, next);
    setKindState(next);
    setAccountId(lu.account);
    setCategoryId(lu.category);
  }

  const options = (categories.data ?? []).filter((c) => c.kind === kind && !c.archived_at);

  async function submit(e: FormEvent) {
    e.preventDefault();
    const paise = parseRupees(amount);
    if (paise == null) return setError("Enter an amount in rupees, like 450 or 1,299.50.");
    if (!accountId) return setError("Add an account first.");
    if (kind === "transfer" && (!toId || toId === accountId))
      return setError("Pick a different account to move money to.");
    setError(null);
    try {
      await addTxn.mutateAsync({
        kind,
        amount_paise: paise,
        account_id: accountId,
        to_account_id: kind === "transfer" ? toId : null,
        category_id: kind === "transfer" ? null : categoryId || null,
        note: note.trim() || null,
        day,
      });
      setAmount("");
      setNote("");
      toast.success(kind === "income" ? "Income added" : kind === "transfer" ? "Transfer added" : "Expense added");
    } catch (err) {
      setError(errorMessage(err));
    }
  }

  return (
    <Card>
      <CardHeader title="Add" description="An expense, income or a move between accounts" />
      <CardBody>
        <form onSubmit={submit} className="space-y-3">
          <Segmented label="Kind" value={kind} options={KINDS} onChange={setKind} />
          {error ? <ErrorNote message={error} /> : null}
          <div className="grid gap-3 sm:grid-cols-2">
            <Field id="qa-amount" label="Amount (₹)">
              <Input
                id="qa-amount"
                inputMode="decimal"
                autoComplete="off"
                placeholder="0"
                value={amount}
                onChange={(e) => setAmount(e.target.value)}
              />
            </Field>
            <Field id="qa-account" label={kind === "transfer" ? "From" : "Account"}>
              <Select id="qa-account" value={accountId} onChange={(e) => setAccountId(e.target.value)}>
                {accounts.map((a) => (
                  <option key={a.id} value={a.id}>
                    {a.name}
                  </option>
                ))}
              </Select>
            </Field>
            {kind === "transfer" ? (
              <Field id="qa-to" label="To">
                <Select id="qa-to" value={toId} onChange={(e) => setToId(e.target.value)}>
                  <option value="">Choose…</option>
                  {accounts
                    .filter((a) => a.id !== accountId)
                    .map((a) => (
                      <option key={a.id} value={a.id}>
                        {a.name}
                      </option>
                    ))}
                </Select>
              </Field>
            ) : (
              <Field id="qa-category" label="Category">
                <Select id="qa-category" value={categoryId} onChange={(e) => setCategoryId(e.target.value)}>
                  <option value="">Uncategorised</option>
                  {options.map((c) => (
                    <option key={c.id} value={c.id}>
                      {c.name}
                    </option>
                  ))}
                </Select>
              </Field>
            )}
            <Field id="qa-day" label="Date">
              <Input id="qa-day" type="date" max={s.date} value={day} onChange={(e) => setDay(e.target.value)} />
            </Field>
          </div>
          <Field id="qa-note" label="Note">
            <Input id="qa-note" value={note} maxLength={500} onChange={(e) => setNote(e.target.value)} />
          </Field>
          <div className="flex justify-end">
            <Button type="submit" loading={addTxn.isPending}>
              Add {KINDS.find((k) => k.value === kind)!.label.toLowerCase()}
            </Button>
          </div>
        </form>
      </CardBody>
    </Card>
  );
}

export function MonthCard({ summary: s }: { summary: FinanceSummary }) {
  const money = useMoney();
  const m = s.month;
  const rows = [
    { label: "Income", value: money(m.income_paise) },
    { label: "Spent", value: money(m.expense_paise) },
    { label: "Saved", value: money(m.savings_paise, { sign: true }), tone: m.savings_paise < 0 ? "text-danger" : "" },
  ];
  return (
    <Card>
      <CardHeader title={monthLabel(m.month)} description="Transfers between your accounts don't count" />
      <CardBody className="space-y-4">
        <dl className="grid grid-cols-3 gap-3">
          {rows.map((r) => (
            <div key={r.label}>
              <dt className="text-xs text-muted">{r.label}</dt>
              <dd className={`mt-0.5 text-lg font-semibold tabular-nums ${r.tone ?? ""}`}>{r.value}</dd>
            </div>
          ))}
        </dl>
        <div className="flex items-baseline justify-between border-t border-border pt-3 text-sm">
          <span className="text-muted">Net worth</span>
          <span className="font-semibold tabular-nums">{money(s.net_worth_paise)}</span>
        </div>
        {s.monthly_saving_rate_paise ? (
          <p className="text-xs text-muted">
            You saved {money(s.monthly_saving_rate_paise)} a month on average over the last 3 months.
          </p>
        ) : null}
      </CardBody>
    </Card>
  );
}

const STATE_BADGE: Record<string, { tone: "danger" | "warning" | "neutral"; label: string }> = {
  overdue: { tone: "danger", label: "Overdue" },
  due: { tone: "warning", label: "Due today" },
  upcoming: { tone: "neutral", label: "Soon" },
};

export function DueRow({ r }: { r: Recurring }) {
  const money = useMoney();
  const { recordRecurring, skipRecurring } = useFinanceMutations();
  const badge = STATE_BADGE[r.state];
  async function record() {
    try {
      await recordRecurring.mutateAsync(r.id);
      toast.success(`Recorded ${r.name}`);
    } catch (e) {
      toast.error(errorMessage(e));
    }
  }
  return (
    <li className="flex flex-wrap items-center gap-x-3 gap-y-1 py-2">
      <span className="min-w-0 flex-1">
        <span className="block truncate text-sm font-medium">{r.name}</span>
        <span className="block text-xs text-muted tabular-nums">
          {money(r.amount_paise)} / {CADENCE_LABEL[r.cadence]} · {dayLabel(r.next_due)}
        </span>
      </span>
      {badge ? <Badge tone={badge.tone}>{badge.label}</Badge> : null}
      <Button size="sm" onClick={record} loading={recordRecurring.isPending} aria-label={`Record ${r.name}`}>
        Record
      </Button>
      <Button
        size="sm"
        variant="ghost"
        onClick={() => skipRecurring.mutate(r.id)}
        aria-label={`Skip ${r.name} this time`}
        title="Skip this time"
      >
        <SkipForward className="size-3.5" aria-hidden />
      </Button>
    </li>
  );
}

export function DueCard({ summary: s }: { summary: FinanceSummary }) {
  return (
    <Card>
      <CardHeader title="Payments due" description="Overdue, today and the next 7 days. Nothing is paid by itself." />
      <CardBody className="pt-0">
        {s.due.length ? (
          <ul className="divide-y divide-border">
            {s.due.map((r) => (
              <DueRow key={r.id} r={r} />
            ))}
          </ul>
        ) : (
          <p className="flex items-center gap-2 text-xs text-muted">
            <CalendarClock className="size-4" aria-hidden /> Nothing due this week.
          </p>
        )}
      </CardBody>
    </Card>
  );
}

export function BudgetsCard({ summary: s }: { summary: FinanceSummary }) {
  const money = useMoney();
  return (
    <Card>
      <CardHeader title="Budgets" description="Spent this month against each category's budget" />
      <CardBody className="space-y-3">
        {s.budgets.length ? (
          s.budgets.map((b) => {
            const share = b.spent_paise / b.budget_paise;
            return (
              <div key={b.category.id} className="space-y-1">
                <p className="flex items-baseline justify-between gap-2 text-sm">
                  <span>{b.category.name}</span>
                  <span className="text-xs text-muted tabular-nums">
                    {money(b.spent_paise)} / {money(b.budget_paise)}
                    {b.left_paise < 0 ? <span className="text-danger"> · over by {money(-b.left_paise)}</span> : null}
                  </span>
                </p>
                <ProgressBar
                  value={share}
                  label={`${b.category.name} budget used`}
                  tone={share > 1 ? "danger" : share > 0.85 ? "warning" : "accent"}
                />
              </div>
            );
          })
        ) : (
          <p className="text-xs text-muted">No budgets yet. Set them under Plan.</p>
        )}
      </CardBody>
    </Card>
  );
}

const HEALTH: Record<string, { tone: "success" | "warning" | "danger"; label: string }> = {
  on_track: { tone: "success", label: "On track" },
  at_risk: { tone: "warning", label: "At risk" },
  off_track: { tone: "danger", label: "Behind" },
};

export function SavingsCard({ summary: s }: { summary: FinanceSummary }) {
  const money = useMoney();
  return (
    <Card>
      <CardHeader title="Savings goals" description="Progress is the linked account's balance" />
      <CardBody className="space-y-4">
        {s.savings.length ? (
          s.savings.map((g) => {
            const h = g.health ? HEALTH[g.health] : null;
            return (
              <div key={g.id} className="space-y-1">
                <p className="flex items-center justify-between gap-2 text-sm">
                  <span className="truncate font-medium">{g.name}</span>
                  {h ? <Badge tone={h.tone}>{h.label}</Badge> : null}
                </p>
                <ProgressBar
                  value={g.progress}
                  label={`${g.name} saved`}
                  tone={g.progress >= 1 ? "success" : "accent"}
                />
                <p className="text-xs text-muted tabular-nums">
                  {money(g.balance_paise)} of {money(g.target_paise)}
                  {g.target_date ? ` by ${dayLabel(g.target_date)}` : ""}
                  {g.monthly_needed_paise ? ` · ${money(g.monthly_needed_paise)}/month needed` : ""}
                  {g.goal ? ` · counts toward “${g.goal.title}”` : ""}
                </p>
              </div>
            );
          })
        ) : (
          <p className="flex items-center gap-2 text-xs text-muted">
            <PiggyBank className="size-4" aria-hidden /> No savings goals yet. Add one under Plan.
          </p>
        )}
      </CardBody>
    </Card>
  );
}
