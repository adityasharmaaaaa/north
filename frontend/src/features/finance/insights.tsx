"use client";

import { useState } from "react";

import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { ChartFigure, HBars, LegendItem, LineChart, Metric, PairedBars, Segmented } from "@/components/ui/chart";
import { ErrorNote, Skeleton } from "@/components/ui/feedback";
import { errorMessage } from "@/lib/api/client";

import { useFinanceInsights } from "./api";
import { fmtINR, monthLabel, useHideAmounts, useMoney } from "./format";

const MONTH_RANGES = [
  { value: 6, label: "6 months" },
  { value: 12, label: "12 months" },
  { value: 24, label: "24 months" },
];

export function InsightsTab() {
  const [months, setMonths] = useState(12);
  const insights = useFinanceInsights(months);
  const money = useMoney();
  const [hidden] = useHideAmounts();
  if (insights.error) return <ErrorNote message={errorMessage(insights.error)} />;
  if (!insights.data) return <Skeleton className="h-96" />;
  const d = insights.data;
  const totals = d.months.reduce(
    (acc, m) => ({ income: acc.income + m.income_paise, expense: acc.expense + m.expense_paise }),
    { income: 0, expense: 0 },
  );
  const rate = totals.income ? (totals.income - totals.expense) / totals.income : null;
  const label = (p: number) => fmtINR(p, { compact: true, hidden });

  return (
    <div className="space-y-4">
      <div className="flex justify-end">
        <Segmented label="Range" value={months} options={MONTH_RANGES} onChange={setMonths} />
      </div>
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <Metric label="Income" value={money(totals.income, { compact: true })} hint={`Last ${months} months`} />
        <Metric label="Spent" value={money(totals.expense, { compact: true })} hint={`Last ${months} months`} />
        <Metric
          label="Saving rate"
          value={rate == null ? "–" : `${Math.round(rate * 100)}%`}
          hint="Share of income kept"
        />
        <Metric
          label="Recurring a year"
          value={money(d.recurring_yearly_paise, { compact: true })}
          hint={`${money(d.subscriptions_yearly_paise, { compact: true })} of it subscriptions`}
        />
      </div>

      <Card>
        <CardHeader title="Income, spending and savings" description="Per month" />
        <CardBody className="space-y-3">
          <ChartFigure
            label="Income, spending and savings per month"
            table={{
              columns: ["Month", "Income", "Spent", "Saved"],
              rows: d.months.map((m) => [
                monthLabel(m.month),
                money(m.income_paise),
                money(m.expense_paise),
                money(m.savings_paise),
              ]),
            }}
          >
            <PairedBars
              labelEvery={months > 12 ? 3 : 1}
              columns={d.months.map((m) => ({
                key: m.month,
                label: monthLabel(m.month, true),
                values: [
                  { value: m.income_paise, className: "bg-success" },
                  { value: m.expense_paise, className: "bg-warning" },
                  { value: Math.max(m.savings_paise, 0), className: "bg-accent" },
                ],
              }))}
            />
          </ChartFigure>
          <div className="flex flex-wrap gap-4">
            <LegendItem className="bg-success">Income</LegendItem>
            <LegendItem className="bg-warning">Spent</LegendItem>
            <LegendItem className="bg-accent">Saved</LegendItem>
          </div>
        </CardBody>
      </Card>

      <div className="grid gap-4 lg:grid-cols-2">
        <Card>
          <CardHeader title="Spending by category" description={`Last ${months} months`} />
          <CardBody>
            {d.by_category.length ? (
              <ChartFigure
                label="Spending by category"
                table={{
                  columns: ["Category", "Spent"],
                  rows: d.by_category.map((c) => [c.name, money(c.spent_paise)]),
                }}
              >
                <HBars
                  rows={d.by_category.slice(0, 10).map((c) => ({
                    key: c.category_id ?? "none",
                    label: c.name,
                    value: c.spent_paise,
                    display: money(c.spent_paise, { compact: true }),
                  }))}
                />
              </ChartFigure>
            ) : (
              <p className="text-xs text-muted">No spending yet.</p>
            )}
          </CardBody>
        </Card>
        <Card>
          <CardHeader title="This month against last" description="Spending so far, day by day" />
          <CardBody className="space-y-3">
            {d.pattern.length ? (
              <>
                <ChartFigure
                  label="Cumulative spending this month and last month"
                  table={{
                    columns: ["Day", "This month", "Last month"],
                    rows: d.pattern.map((p) => [
                      p.day,
                      p.this_month_paise != null ? money(p.this_month_paise) : "–",
                      p.last_month_paise != null ? money(p.last_month_paise) : "–",
                    ]),
                  }}
                >
                  <LineChart
                    yLabel={label}
                    xLabels={["Day 1", `Day ${d.pattern.at(-1)!.day}`]}
                    series={[
                      {
                        key: "last",
                        className: "stroke-muted",
                        dashed: true,
                        points: d.pattern
                          .filter((p) => p.last_month_paise != null)
                          .map((p) => ({ x: p.day, y: p.last_month_paise! })),
                      },
                      {
                        key: "this",
                        className: "stroke-accent",
                        points: d.pattern
                          .filter((p) => p.this_month_paise != null)
                          .map((p) => ({ x: p.day, y: p.this_month_paise! })),
                      },
                    ]}
                  />
                </ChartFigure>
                <div className="flex flex-wrap gap-4">
                  <LegendItem className="bg-accent">This month</LegendItem>
                  <LegendItem className="bg-muted">Last month</LegendItem>
                </div>
              </>
            ) : (
              <p className="text-xs text-muted">No spending yet.</p>
            )}
          </CardBody>
        </Card>
      </div>
    </div>
  );
}
