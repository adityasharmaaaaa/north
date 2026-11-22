"use client";

import { useInfiniteQuery, useMutation, useQuery, useQueryClient, type QueryClient } from "@tanstack/react-query";

import { api, unwrap, type S } from "@/lib/api/client";

export type Account = S["AccountOut"];
export type AccountKind = S["AccountKind"];
export type Category = S["CategoryOut"];
export type Txn = S["TxnOut"];
export type TxnKind = S["TxnKind"];
export type Recurring = S["RecurringOut"];
export type Savings = S["SavingsOut"];
export type FinanceSummary = S["FinanceSummary"];
export type FinanceInsights = S["FinanceInsights"];
export type FinanceToday = S["FinanceToday"];
export type PurchaseOut = S["PurchaseOut"];

export type TxnFilters = {
  account_id?: string;
  category_id?: string;
  kind?: TxnKind;
  q?: string;
  from?: string;
  to?: string;
};

/** Money feeds the dashboard and (through linked savings goals) goal health. */
export function invalidateFinance(qc: QueryClient) {
  return Promise.all(["finance", "dashboard", "goals", "goal"].map((k) => qc.invalidateQueries({ queryKey: [k] })));
}

export function useFinanceSummary() {
  return useQuery({
    queryKey: ["finance", "summary"],
    queryFn: () => unwrap(api.GET("/api/v1/finance/summary")),
  });
}

export function useFinanceInsights(months: number) {
  return useQuery({
    queryKey: ["finance", "insights", months],
    queryFn: () => unwrap(api.GET("/api/v1/finance/insights", { params: { query: { months } } })),
  });
}

export function useAccounts(includeArchived = false) {
  return useQuery({
    queryKey: ["finance", "accounts", includeArchived],
    queryFn: () =>
      unwrap(api.GET("/api/v1/finance/accounts", { params: { query: { include_archived: includeArchived } } })),
  });
}

export function useCategories(includeArchived = false) {
  return useQuery({
    queryKey: ["finance", "categories", includeArchived],
    queryFn: () =>
      unwrap(api.GET("/api/v1/finance/categories", { params: { query: { include_archived: includeArchived } } })),
  });
}

export function useRecurring() {
  return useQuery({
    queryKey: ["finance", "recurring"],
    queryFn: () => unwrap(api.GET("/api/v1/finance/recurring")),
  });
}

export function useValuations(accountId: string, enabled: boolean) {
  return useQuery({
    queryKey: ["finance", "valuations", accountId],
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/finance/accounts/{account_id}/valuations", { params: { path: { account_id: accountId } } }),
      ),
    enabled,
  });
}

export function useTransactions(filters: TxnFilters) {
  return useInfiniteQuery({
    queryKey: ["finance", "transactions", filters],
    initialPageParam: undefined as string | undefined,
    queryFn: ({ pageParam }) =>
      unwrap(
        api.GET("/api/v1/finance/transactions", {
          params: { query: { ...clean(filters), limit: 50, cursor: pageParam } },
        }),
      ),
    getNextPageParam: (last) => last.next_cursor ?? undefined,
  });
}

/** Drop empty filters so they aren't sent. */
export function clean(filters: TxnFilters): TxnFilters {
  return Object.fromEntries(Object.entries(filters).filter(([, v]) => v != null && v !== "")) as TxnFilters;
}

export function csvUrl(filters: TxnFilters): string {
  // The export takes every filter except the note search.
  const rest = Object.entries(clean(filters)).filter(([k]) => k !== "q") as [string, string][];
  const qs = new URLSearchParams(rest).toString();
  return `/api/v1/finance/transactions.csv${qs ? `?${qs}` : ""}`;
}

export function useFinanceMutations() {
  const qc = useQueryClient();
  const done = () => invalidateFinance(qc);
  const acc = (id: string) => ({ params: { path: { account_id: id } } });
  const rec = (id: string) => ({ params: { path: { recurring_id: id } } });
  return {
    addTxn: useMutation({
      mutationFn: (body: S["TxnCreate"]) => unwrap(api.POST("/api/v1/finance/transactions", { body })),
      onSuccess: done,
    }),
    deleteTxn: useMutation({
      mutationFn: (id: string) =>
        unwrap(api.DELETE("/api/v1/finance/transactions/{txn_id}", { params: { path: { txn_id: id } } })),
      onSuccess: done,
    }),
    createAccount: useMutation({
      mutationFn: (body: S["AccountCreate"]) => unwrap(api.POST("/api/v1/finance/accounts", { body })),
      onSuccess: done,
    }),
    updateAccount: useMutation({
      mutationFn: ({ id, ...body }: S["AccountPatch"] & { id: string }) =>
        unwrap(api.PATCH("/api/v1/finance/accounts/{account_id}", { ...acc(id), body })),
      onSuccess: done,
    }),
    setValuation: useMutation({
      mutationFn: ({ id, as_of, value_paise }: { id: string; as_of: string; value_paise: number }) =>
        unwrap(
          api.PUT("/api/v1/finance/accounts/{account_id}/valuations/{as_of}", {
            params: { path: { account_id: id, as_of } },
            body: { value_paise },
          }),
        ),
      onSuccess: done,
    }),
    createCategory: useMutation({
      mutationFn: (body: S["CategoryCreate"]) => unwrap(api.POST("/api/v1/finance/categories", { body })),
      onSuccess: done,
    }),
    setBudget: useMutation({
      mutationFn: ({ categoryId, monthly_paise }: { categoryId: string; monthly_paise: number | null }) =>
        unwrap(
          api.PUT("/api/v1/finance/budgets/{category_id}", {
            params: { path: { category_id: categoryId } },
            body: { monthly_paise },
          }),
        ),
      onSuccess: done,
    }),
    createRecurring: useMutation({
      mutationFn: (body: S["RecurringCreate"]) => unwrap(api.POST("/api/v1/finance/recurring", { body })),
      onSuccess: done,
    }),
    updateRecurring: useMutation({
      mutationFn: ({ id, ...body }: S["RecurringPatch"] & { id: string }) =>
        unwrap(api.PATCH("/api/v1/finance/recurring/{recurring_id}", { ...rec(id), body })),
      onSuccess: done,
    }),
    recordRecurring: useMutation({
      mutationFn: (id: string) =>
        unwrap(api.POST("/api/v1/finance/recurring/{recurring_id}/record", { ...rec(id), body: {} })),
      onSuccess: done,
    }),
    skipRecurring: useMutation({
      mutationFn: (id: string) => unwrap(api.POST("/api/v1/finance/recurring/{recurring_id}/skip", rec(id))),
      onSuccess: done,
    }),
    createSavings: useMutation({
      mutationFn: (body: S["SavingsCreate"]) => unwrap(api.POST("/api/v1/finance/savings", { body })),
      onSuccess: done,
    }),
    updateSavings: useMutation({
      mutationFn: ({ id, ...body }: S["SavingsPatch"] & { id: string }) =>
        unwrap(api.PATCH("/api/v1/finance/savings/{savings_id}", { params: { path: { savings_id: id } }, body })),
      onSuccess: done,
    }),
    // Pure: nothing to refresh.
    purchaseCheck: useMutation({
      mutationFn: (body: S["PurchaseIn"]) => unwrap(api.POST("/api/v1/finance/purchase-check", { body })),
    }),
  };
}
