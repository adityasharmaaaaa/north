"use client";

import { Archive } from "lucide-react";
import { useRef, useState, type FormEvent } from "react";
import { toast } from "sonner";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { ErrorNote, Skeleton } from "@/components/ui/feedback";
import { Field, Input, Select } from "@/components/ui/input";
import { useGoals } from "@/features/goals/api";
import { errorMessage } from "@/lib/api/client";

import { useCategories, useFinanceMutations, useRecurring, type Account, type Category, type Savings } from "./api";
import { CADENCE_LABEL, dayLabel, parseRupees, useMoney } from "./format";

export function PlanTab({ accounts, savings, today }: { accounts: Account[]; savings: Savings[]; today: string }) {
  return (
    <div className="grid gap-4 lg:grid-cols-2">
      <BudgetsEditor />
      <div className="space-y-4">
        <RecurringList accounts={accounts} today={today} />
        <SavingsEditor accounts={accounts} savings={savings} today={today} />
      </div>
    </div>
  );
}

// --- budgets ---------------------------------------------------------------------------

function BudgetsEditor() {
  const categories = useCategories();
  const { createCategory } = useFinanceMutations();
  const [name, setName] = useState("");
  const [kind, setKind] = useState<"expense" | "income">("expense");
  if (categories.isLoading) return <Skeleton className="h-96" />;
  const expense = categories.data?.filter((c) => c.kind === "expense") ?? [];
  const income = categories.data?.filter((c) => c.kind === "income") ?? [];

  async function add(e: FormEvent) {
    e.preventDefault();
    try {
      await createCategory.mutateAsync({ name: name.trim(), kind });
      setName("");
    } catch (err) {
      toast.error(errorMessage(err));
    }
  }

  return (
    <Card>
      <CardHeader title="Categories and monthly budgets" description="Leave a budget empty for none" />
      <CardBody className="space-y-4">
        <ul className="space-y-2">
          {expense.map((c) => (
            <BudgetRow key={c.id} category={c} />
          ))}
        </ul>
        <p className="border-t border-border pt-3 text-xs text-muted">
          Income: {income.map((c) => c.name).join(", ") || "none"}
        </p>
        <form onSubmit={add} className="flex flex-wrap items-end gap-2">
          <Field id="cat-name" label="New category" className="min-w-40 flex-1">
            <Input id="cat-name" required maxLength={60} value={name} onChange={(e) => setName(e.target.value)} />
          </Field>
          <Select
            aria-label="Category kind"
            className="w-32"
            value={kind}
            onChange={(e) => setKind(e.target.value as "expense" | "income")}
          >
            <option value="expense">Expense</option>
            <option value="income">Income</option>
          </Select>
          <Button type="submit" variant="secondary" loading={createCategory.isPending}>
            Add
          </Button>
        </form>
      </CardBody>
    </Card>
  );
}

export function BudgetRow({ category: c }: { category: Category }) {
  const { setBudget } = useFinanceMutations();
  const initial = c.budget_paise != null ? String(c.budget_paise / 100) : "";
  const [value, setValue] = useState(initial);
  // The last value sent, so Enter (which blurs) and the blur itself save once.
  const saved = useRef(initial);
  const id = `budget-${c.id}`;

  function save() {
    if (value.trim() === saved.current) return;
    const paise = value.trim() ? parseRupees(value) : null;
    if (value.trim() && paise == null) {
      toast.error("Enter a budget in rupees.");
      setValue(saved.current);
      return;
    }
    saved.current = value.trim();
    setBudget.mutate(
      { categoryId: c.id, monthly_paise: paise },
      {
        onError: (e) => {
          saved.current = initial;
          toast.error(errorMessage(e));
        },
      },
    );
  }

  return (
    <li className="flex items-center gap-3">
      <label htmlFor={id} className="flex-1 truncate text-sm">
        {c.name}
      </label>
      <div className="relative w-36">
        <span className="pointer-events-none absolute top-1/2 left-3 -translate-y-1/2 text-sm text-muted">₹</span>
        <Input
          id={id}
          inputMode="decimal"
          className="pl-7 text-right tabular-nums"
          placeholder="No budget"
          value={value}
          onChange={(e) => setValue(e.target.value)}
          onBlur={save}
          onKeyDown={(e) => e.key === "Enter" && (e.preventDefault(), e.currentTarget.blur())}
        />
      </div>
    </li>
  );
}

// --- recurring payments ----------------------------------------------------------------

function RecurringList({ accounts, today }: { accounts: Account[]; today: string }) {
  const money = useMoney();
  const recurring = useRecurring();
  const categories = useCategories();
  const { createRecurring, updateRecurring } = useFinanceMutations();
  const [name, setName] = useState("");
  const [amount, setAmount] = useState("");
  const [cadence, setCadence] = useState<"weekly" | "monthly" | "yearly">("monthly");
  const [due, setDue] = useState(today);
  const [accountId, setAccountId] = useState("");
  const [categoryId, setCategoryId] = useState("");
  const [subscription, setSubscription] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const yearly = recurring.data?.reduce((s, r) => s + r.yearly_cost_paise, 0) ?? 0;

  async function add(e: FormEvent) {
    e.preventDefault();
    const paise = parseRupees(amount);
    if (paise == null) return setError("Enter the amount in rupees.");
    const account = accountId || accounts[0]?.id;
    if (!account) return setError("Add an account first.");
    setError(null);
    try {
      await createRecurring.mutateAsync({
        name: name.trim(),
        amount_paise: paise,
        cadence,
        next_due: due,
        account_id: account,
        category_id: categoryId || null,
        is_subscription: subscription,
      });
      setName("");
      setAmount("");
    } catch (err) {
      setError(errorMessage(err));
    }
  }

  return (
    <Card>
      <CardHeader
        title="Recurring payments"
        description={yearly ? `${money(yearly)} a year in total` : "Rent, bills and subscriptions"}
      />
      <CardBody className="space-y-4">
        {recurring.data?.length ? (
          <ul className="divide-y divide-border">
            {recurring.data.map((r) => (
              <li key={r.id} className="flex items-center gap-3 py-2">
                <span className="min-w-0 flex-1">
                  <span className="flex items-center gap-2 text-sm">
                    <span className="truncate">{r.name}</span>
                    {r.is_subscription ? <Badge tone="accent">Subscription</Badge> : null}
                  </span>
                  <span className="block text-xs text-muted tabular-nums">
                    {money(r.amount_paise)} / {CADENCE_LABEL[r.cadence]} · next {dayLabel(r.next_due)} ·{" "}
                    {money(r.yearly_cost_paise)}/yr
                  </span>
                </span>
                <Button
                  size="sm"
                  variant="ghost"
                  aria-label={`Archive ${r.name}`}
                  title="Archive"
                  onClick={() => updateRecurring.mutate({ id: r.id, archived: true })}
                >
                  <Archive className="size-3.5" aria-hidden />
                </Button>
              </li>
            ))}
          </ul>
        ) : null}
        <form onSubmit={add} className="space-y-3 border-t border-border pt-3">
          {error ? <ErrorNote message={error} /> : null}
          <div className="grid grid-cols-2 gap-3">
            <Field id="rec-name" label="Name">
              <Input id="rec-name" required maxLength={80} value={name} onChange={(e) => setName(e.target.value)} />
            </Field>
            <Field id="rec-amount" label="Amount (₹)">
              <Input id="rec-amount" inputMode="decimal" value={amount} onChange={(e) => setAmount(e.target.value)} />
            </Field>
            <Field id="rec-cadence" label="Every">
              <Select id="rec-cadence" value={cadence} onChange={(e) => setCadence(e.target.value as typeof cadence)}>
                <option value="weekly">Week</option>
                <option value="monthly">Month</option>
                <option value="yearly">Year</option>
              </Select>
            </Field>
            <Field id="rec-due" label="Next due">
              <Input id="rec-due" type="date" required value={due} onChange={(e) => setDue(e.target.value)} />
            </Field>
            <Field id="rec-account" label="Paid from">
              <Select id="rec-account" value={accountId} onChange={(e) => setAccountId(e.target.value)}>
                {accounts.map((a) => (
                  <option key={a.id} value={a.id}>
                    {a.name}
                  </option>
                ))}
              </Select>
            </Field>
            <Field id="rec-category" label="Category">
              <Select id="rec-category" value={categoryId} onChange={(e) => setCategoryId(e.target.value)}>
                <option value="">Uncategorised</option>
                {categories.data
                  ?.filter((c) => c.kind === "expense")
                  .map((c) => (
                    <option key={c.id} value={c.id}>
                      {c.name}
                    </option>
                  ))}
              </Select>
            </Field>
          </div>
          <div className="flex items-center justify-between gap-2">
            <label className="flex items-center gap-2 text-sm">
              <input type="checkbox" checked={subscription} onChange={(e) => setSubscription(e.target.checked)} />
              Subscription
            </label>
            <Button type="submit" variant="secondary" loading={createRecurring.isPending}>
              Add payment
            </Button>
          </div>
        </form>
      </CardBody>
    </Card>
  );
}

// --- savings goals ---------------------------------------------------------------------

function SavingsEditor({ accounts, savings, today }: { accounts: Account[]; savings: Savings[]; today: string }) {
  const money = useMoney();
  const goals = useGoals({ status: ["active", "draft", "paused"] });
  const { createSavings, updateSavings } = useFinanceMutations();
  const [name, setName] = useState("");
  const [target, setTarget] = useState("");
  const [date, setDate] = useState("");
  const [accountId, setAccountId] = useState("");
  const [goalId, setGoalId] = useState("");
  const [error, setError] = useState<string | null>(null);

  async function add(e: FormEvent) {
    e.preventDefault();
    const paise = parseRupees(target);
    if (paise == null) return setError("Enter the target in rupees.");
    const account = accountId || accounts[0]?.id;
    if (!account) return setError("Add an account first.");
    setError(null);
    try {
      await createSavings.mutateAsync({
        name: name.trim(),
        target_paise: paise,
        target_date: date || null,
        account_id: account,
        goal_id: goalId || null,
      });
      setName("");
      setTarget("");
      setDate("");
    } catch (err) {
      setError(errorMessage(err));
    }
  }

  return (
    <Card>
      <CardHeader title="Savings goals" description="Progress is the chosen account's balance" />
      <CardBody className="space-y-4">
        {savings.length ? (
          <ul className="divide-y divide-border">
            {savings.map((s) => (
              <li key={s.id} className="flex items-center gap-3 py-2">
                <span className="min-w-0 flex-1">
                  <span className="block truncate text-sm">{s.name}</span>
                  <span className="block text-xs text-muted tabular-nums">
                    {money(s.balance_paise)} of {money(s.target_paise)} ({Math.round(s.progress * 100)}%)
                    {s.eta && s.progress < 1 ? ` · at this rate ${dayLabel(s.eta)}` : ""}
                  </span>
                </span>
                <Button
                  size="sm"
                  variant="ghost"
                  aria-label={`Archive ${s.name}`}
                  title="Archive"
                  onClick={() => updateSavings.mutate({ id: s.id, archived: true })}
                >
                  <Archive className="size-3.5" aria-hidden />
                </Button>
              </li>
            ))}
          </ul>
        ) : null}
        <form onSubmit={add} className="space-y-3 border-t border-border pt-3">
          {error ? <ErrorNote message={error} /> : null}
          <div className="grid grid-cols-2 gap-3">
            <Field id="sav-name" label="Saving for">
              <Input id="sav-name" required maxLength={80} value={name} onChange={(e) => setName(e.target.value)} />
            </Field>
            <Field id="sav-target" label="Target (₹)">
              <Input id="sav-target" inputMode="decimal" value={target} onChange={(e) => setTarget(e.target.value)} />
            </Field>
            <Field id="sav-date" label="By (optional)">
              <Input id="sav-date" type="date" min={today} value={date} onChange={(e) => setDate(e.target.value)} />
            </Field>
            <Field id="sav-account" label="Kept in">
              <Select id="sav-account" value={accountId} onChange={(e) => setAccountId(e.target.value)}>
                {accounts.map((a) => (
                  <option key={a.id} value={a.id}>
                    {a.name}
                  </option>
                ))}
              </Select>
            </Field>
          </div>
          <Field id="sav-goal" label="Counts toward goal" hint="Falling behind makes that goal's health worse.">
            <Select id="sav-goal" value={goalId} onChange={(e) => setGoalId(e.target.value)}>
              <option value="">No goal</option>
              {goals.data?.map((g) => (
                <option key={g.id} value={g.id}>
                  {g.title}
                </option>
              ))}
            </Select>
          </Field>
          <div className="flex justify-end">
            <Button type="submit" variant="secondary" loading={createSavings.isPending}>
              Add savings goal
            </Button>
          </div>
        </form>
      </CardBody>
    </Card>
  );
}
