import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { ReactNode } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { Account, FinanceSummary, FinanceToday, Recurring } from "@/features/finance/api";
import { csvUrl } from "@/features/finance/api";
import { SpendingSummary } from "@/features/finance/finance-panel";
import { fmtINR, monthLabel, parseRupees, parseSignedRupees, setHideAmounts } from "@/features/finance/format";
import { DueRow, lastUsed, QuickAdd } from "@/features/finance/overview";
import { BudgetRow } from "@/features/finance/plan";
import { PurchaseCheckDialog } from "@/features/finance/purchase-check";
import { api } from "@/lib/api/client";

afterEach(() => {
  vi.restoreAllMocks();
  act(() => setHideAmounts(false));
});

function wrap(ui: ReactNode) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={qc}>{ui}</QueryClientProvider>);
}

const ok = (data: unknown) => ({ data, response: new Response() }) as never;

const account = (over: Partial<Account> = {}): Account => ({
  id: "a1",
  name: "HDFC",
  kind: "bank",
  opening_balance_paise: 0,
  position: 0,
  archived_at: null,
  ledger_paise: 0,
  balance_paise: 0,
  latest_valuation: null,
  transaction_count: 0,
  ...over,
});

const recurring = (over: Partial<Recurring> = {}): Recurring => ({
  id: "r1",
  name: "Rent",
  amount_paise: 2_000_000,
  cadence: "monthly",
  next_due: "2026-11-20",
  is_subscription: false,
  account_id: "a1",
  category_id: null,
  archived_at: null,
  yearly_cost_paise: 24_000_000,
  state: "overdue",
  ...over,
});

function summary(over: Partial<FinanceSummary> = {}): FinanceSummary {
  return {
    date: "2026-11-22",
    month: { month: "2026-11-01", income_paise: 0, expense_paise: 0, savings_paise: 0 },
    net_worth_paise: 0,
    accounts: [account(), account({ id: "a2", name: "Card", kind: "card" })],
    budgets: [],
    budget_total_paise: 0,
    spent_by_category: [],
    due: [],
    savings: [],
    last_used: {
      expense_account_id: "a2",
      expense_category_id: "c-food",
      income_account_id: null,
      income_category_id: null,
    },
    monthly_saving_rate_paise: 0,
    ...over,
  };
}

describe("money formatting", () => {
  it("formats rupees with Indian grouping and hides on request", () => {
    expect(fmtINR(12_34_56_789_00)).toBe("₹12,34,56,789");
    expect(fmtINR(1_23_456_00)).toBe("₹1,23,456");
    expect(fmtINR(49_950)).toBe("₹499.50");
    expect(fmtINR(-5_000)).toBe("−₹50");
    expect(fmtINR(5_000, { sign: true })).toBe("+₹50");
    expect(fmtINR(2_50_00_000, { compact: true })).toBe("₹2.5 L");
    expect(fmtINR(3_00_00_00_000, { compact: true })).toBe("₹3 Cr");
    expect(fmtINR(5_000, { hidden: true })).toBe("₹ ••••");
  });

  it("parses typed rupees into paise", () => {
    expect(parseRupees("1,299.50")).toBe(129_950);
    expect(parseRupees("₹ 450")).toBe(45_000);
    expect(parseRupees("0")).toBeNull();
    expect(parseRupees("12.345")).toBeNull();
    expect(parseRupees("abc")).toBeNull();
    expect(parseSignedRupees("-2,000")).toBe(-200_000);
    expect(parseSignedRupees("")).toBe(0);
    expect(monthLabel("2026-11-01")).toMatch(/Nov.*2026/);
  });

  it("builds the CSV link without the note search", () => {
    expect(csvUrl({})).toBe("/api/v1/finance/transactions.csv");
    expect(csvUrl({ account_id: "a1", q: "chai", kind: "expense" })).toBe(
      "/api/v1/finance/transactions.csv?account_id=a1&kind=expense",
    );
  });
});

describe("quick add", () => {
  it("starts on the account and category used last", () => {
    expect(lastUsed(summary(), "expense")).toEqual({ account: "a2", category: "c-food" });
    expect(lastUsed(summary(), "income")).toEqual({ account: "a1", category: "" });
    // A last-used account that is gone falls back to the first.
    expect(lastUsed(summary({ accounts: [account()] }), "expense").account).toBe("a1");
  });

  it("sends rupees as paise, and transfers without a category", async () => {
    vi.spyOn(api, "GET").mockResolvedValue(ok([]));
    const post = vi.spyOn(api, "POST").mockResolvedValue(ok({}));
    wrap(<QuickAdd summary={summary()} />);
    const user = userEvent.setup();
    await user.type(screen.getByLabelText("Amount (₹)"), "abc");
    await user.click(screen.getByRole("button", { name: "Add expense" }));
    expect(await screen.findByText(/Enter an amount in rupees/)).toBeInTheDocument();
    expect(post).not.toHaveBeenCalled();

    await user.clear(screen.getByLabelText("Amount (₹)"));
    await user.type(screen.getByLabelText("Amount (₹)"), "1,250.5");
    await user.type(screen.getByLabelText("Note"), "Groceries run");
    await user.click(screen.getByRole("button", { name: "Add expense" }));
    await waitFor(() =>
      expect(post).toHaveBeenCalledWith("/api/v1/finance/transactions", {
        body: {
          kind: "expense",
          amount_paise: 125_050,
          account_id: "a2",
          to_account_id: null,
          category_id: "c-food",
          note: "Groceries run",
          day: "2026-11-22",
        },
      }),
    );

    await user.click(screen.getByRole("button", { name: "Transfer" }));
    await user.type(screen.getByLabelText("Amount (₹)"), "500");
    await user.selectOptions(screen.getByLabelText("To"), "HDFC");
    await user.click(screen.getByRole("button", { name: "Add transfer" }));
    await waitFor(() =>
      expect(post).toHaveBeenLastCalledWith("/api/v1/finance/transactions", {
        body: expect.objectContaining({
          kind: "transfer",
          amount_paise: 50_000,
          account_id: "a2",
          to_account_id: "a1",
          category_id: null,
        }),
      }),
    );
  });
});

describe("recurring and the dashboard widget", () => {
  it("records a due payment only when asked", async () => {
    const post = vi.spyOn(api, "POST").mockResolvedValue(ok({}));
    wrap(
      <ul>
        <DueRow r={recurring()} />
      </ul>,
    );
    expect(screen.getByText("Overdue")).toBeInTheDocument();
    expect(post).not.toHaveBeenCalled();
    await userEvent.setup().click(screen.getByRole("button", { name: "Record Rent" }));
    await waitFor(() =>
      expect(post).toHaveBeenCalledWith("/api/v1/finance/recurring/{recurring_id}/record", {
        params: { path: { recurring_id: "r1" } },
        body: {},
      }),
    );
  });

  it("shows spending against budget, and hides amounts", () => {
    const t: FinanceToday = {
      date: "2026-11-22",
      spent_paise: 900_000,
      income_paise: 0,
      budget_total_paise: 1_000_000,
      top_categories: [{ category_id: "c1", name: "Groceries", spent_paise: 600_000 }],
      due: [recurring({ state: "due" })],
    };
    wrap(<SpendingSummary today={t} />);
    expect(screen.getByText("₹9,000")).toBeInTheDocument();
    expect(screen.getByRole("progressbar", { name: "Spending against budget" })).toHaveAttribute("aria-valuenow", "90");
    expect(screen.getByText("Due today")).toBeInTheDocument();
    act(() => setHideAmounts(true));
    expect(screen.queryByText("₹9,000")).toBeNull();
    expect(screen.getAllByText("₹ ••••").length).toBeGreaterThan(1);
  });
});

describe("budgets", () => {
  it("saves once when Enter is followed by the blur", async () => {
    const put = vi.spyOn(api, "PUT").mockResolvedValue(ok({}));
    const category = { id: "c1", name: "Groceries", kind: "expense", archived_at: null, budget_paise: null } as const;
    wrap(
      <ul>
        <BudgetRow category={category} />
      </ul>,
    );
    const user = userEvent.setup();
    await user.type(screen.getByLabelText("Groceries"), "8,000{Enter}");
    await user.tab();
    await waitFor(() => expect(put).toHaveBeenCalledTimes(1));
    expect(put).toHaveBeenCalledWith("/api/v1/finance/budgets/{category_id}", {
      params: { path: { category_id: "c1" } },
      body: { monthly_paise: 800_000 },
    });
  });
});

describe("purchase check", () => {
  it("shows the verdict, reasons and goal impact", async () => {
    vi.spyOn(api, "GET").mockResolvedValue(ok([]));
    const post = vi.spyOn(api, "POST").mockResolvedValue(
      ok({
        verdict: "think",
        reasons: ["It takes more than half of your free cash."],
        liquid_paise: 10_000_000,
        commitments_paise: 2_000_000,
        free_cash_paise: 8_000_000,
        free_after_paise: 3_000_000,
        budget_room_paise: null,
        months_of_saving: 2.5,
        monthly_saving_rate_paise: 2_000_000,
        goals: [
          {
            savings_id: "s1",
            name: "Laptop",
            affected: true,
            progress_before: 0.6,
            progress_after: 0.1,
            delay_days: 76,
          },
        ],
      }),
    );
    wrap(<PurchaseCheckDialog open onOpenChange={() => {}} accounts={[account()]} />);
    const user = userEvent.setup();
    await user.type(screen.getByLabelText("Price (₹)"), "50000");
    await user.selectOptions(screen.getByLabelText("Priority"), "high");
    await user.click(screen.getByRole("button", { name: "Check" }));
    expect(await screen.findByText("Think it over")).toBeInTheDocument();
    expect(post).toHaveBeenCalledWith("/api/v1/finance/purchase-check", {
      body: { price_paise: 5_000_000, account_id: null, category_id: null, usefulness: 3, priority: "high" },
    });
    expect(screen.getByText("It takes more than half of your free cash.")).toBeInTheDocument();
    expect(screen.getByText("60% → 10% · 76 days later")).toBeInTheDocument();
  });
});
