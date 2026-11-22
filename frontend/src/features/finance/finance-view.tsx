"use client";

import { Eye, EyeOff, Scale } from "lucide-react";
import { useState } from "react";

import { Button } from "@/components/ui/button";
import { ErrorNote, PageHeader, Skeleton } from "@/components/ui/feedback";
import { TabList, TabPanel, Tabs } from "@/components/ui/tabs";
import { errorMessage } from "@/lib/api/client";

import { AccountsTab } from "./accounts";
import { useFinanceSummary } from "./api";
import { useHideAmounts } from "./format";
import { InsightsTab } from "./insights";
import { BudgetsCard, DueCard, MonthCard, QuickAdd, SavingsCard } from "./overview";
import { PlanTab } from "./plan";
import { PurchaseCheckDialog } from "./purchase-check";
import { TransactionsTab } from "./transactions";

export function FinanceView() {
  const summary = useFinanceSummary();
  const [hidden, setHidden] = useHideAmounts();
  const [checkOpen, setCheckOpen] = useState(false);
  const [tab, setTab] = useState("overview");
  const s = summary.data;
  const noAccounts = s && !s.accounts.length;

  return (
    <div className="space-y-6">
      <PageHeader
        title="Finance"
        description="Money in, money out, budgets and what you're saving for. Every entry is yours to make."
        actions={
          <>
            <Button variant="secondary" aria-pressed={hidden} onClick={() => setHidden(!hidden)}>
              {hidden ? <Eye className="size-4" aria-hidden /> : <EyeOff className="size-4" aria-hidden />}
              {hidden ? "Show amounts" : "Hide amounts"}
            </Button>
            <Button variant="secondary" onClick={() => setCheckOpen(true)} disabled={!s}>
              <Scale className="size-4" aria-hidden /> Purchase check
            </Button>
          </>
        }
      />
      {summary.error ? <ErrorNote message={errorMessage(summary.error)} /> : null}
      <Tabs value={noAccounts ? "accounts" : tab} onValueChange={setTab}>
        <TabList
          items={[
            { value: "overview", label: "Overview" },
            { value: "transactions", label: "Transactions" },
            { value: "plan", label: "Plan" },
            { value: "insights", label: "Insights" },
            { value: "accounts", label: "Accounts" },
          ]}
        />
        <TabPanel value="overview" className="mt-4">
          {s ? (
            <div className="grid gap-4 lg:grid-cols-[minmax(0,1.1fr)_minmax(0,1fr)]">
              <div className="space-y-4">
                <QuickAdd summary={s} />
                <BudgetsCard summary={s} />
              </div>
              <div className="space-y-4">
                <MonthCard summary={s} />
                <DueCard summary={s} />
                <SavingsCard summary={s} />
              </div>
            </div>
          ) : (
            <div className="grid gap-4 lg:grid-cols-2">
              <Skeleton className="h-72" />
              <Skeleton className="h-72" />
            </div>
          )}
        </TabPanel>
        <TabPanel value="transactions" className="mt-4">
          <TransactionsTab />
        </TabPanel>
        <TabPanel value="plan" className="mt-4">
          {s ? <PlanTab accounts={s.accounts} savings={s.savings} today={s.date} /> : <Skeleton className="h-96" />}
        </TabPanel>
        <TabPanel value="insights" className="mt-4">
          <InsightsTab />
        </TabPanel>
        <TabPanel value="accounts" className="mt-4">
          {noAccounts ? (
            <p className="mb-4 text-sm text-muted">Start by adding the accounts your money lives in.</p>
          ) : null}
          {s ? <AccountsTab today={s.date} /> : <Skeleton className="h-48" />}
        </TabPanel>
      </Tabs>
      {s ? <PurchaseCheckDialog open={checkOpen} onOpenChange={setCheckOpen} accounts={s.accounts} /> : null}
    </div>
  );
}
