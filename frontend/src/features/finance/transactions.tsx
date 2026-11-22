"use client";

import { ArrowRightLeft, Download, Receipt, Trash2 } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import { Card, CardBody } from "@/components/ui/card";
import { EmptyState, ErrorNote, Skeleton } from "@/components/ui/feedback";
import { Input, Select } from "@/components/ui/input";
import { errorMessage } from "@/lib/api/client";

import {
  csvUrl,
  useAccounts,
  useCategories,
  useFinanceMutations,
  useTransactions,
  type TxnFilters,
  type Txn,
} from "./api";
import { dayLabel, useMoney } from "./format";

export function TransactionsTab() {
  const [filters, setFilters] = useState<TxnFilters>({});
  const [search, setSearch] = useState("");
  const accounts = useAccounts(true);
  const categories = useCategories(true);
  const txns = useTransactions({ ...filters, q: search.trim() || undefined });
  const accName = new Map(accounts.data?.map((a) => [a.id, a.name]));
  const catName = new Map(categories.data?.map((c) => [c.id, c.name]));
  const items = txns.data?.pages.flatMap((p) => p.items) ?? [];
  const set = (patch: TxnFilters) => setFilters((f) => ({ ...f, ...patch }));

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-end gap-2">
        <Input
          aria-label="Search notes"
          placeholder="Search notes"
          className="w-48"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
        />
        <Select
          aria-label="Account"
          className="w-40"
          value={filters.account_id ?? ""}
          onChange={(e) => set({ account_id: e.target.value || undefined })}
        >
          <option value="">All accounts</option>
          {accounts.data?.map((a) => (
            <option key={a.id} value={a.id}>
              {a.name}
            </option>
          ))}
        </Select>
        <Select
          aria-label="Category"
          className="w-44"
          value={filters.category_id ?? ""}
          onChange={(e) => set({ category_id: e.target.value || undefined })}
        >
          <option value="">All categories</option>
          {categories.data?.map((c) => (
            <option key={c.id} value={c.id}>
              {c.name}
            </option>
          ))}
        </Select>
        <Select
          aria-label="Kind"
          className="w-32"
          value={filters.kind ?? ""}
          onChange={(e) => set({ kind: (e.target.value || undefined) as TxnFilters["kind"] })}
        >
          <option value="">All kinds</option>
          <option value="expense">Expenses</option>
          <option value="income">Income</option>
          <option value="transfer">Transfers</option>
        </Select>
        <a
          href={csvUrl(filters)}
          download
          className="ml-auto inline-flex h-9 items-center gap-1.5 rounded-md border border-border bg-surface px-3 text-sm shadow-xs hover:bg-surface-2"
        >
          <Download className="size-4" aria-hidden /> Export CSV
        </a>
      </div>
      {txns.error ? <ErrorNote message={errorMessage(txns.error)} /> : null}
      {txns.isLoading ? (
        <Skeleton className="h-64" />
      ) : items.length ? (
        <Card>
          <CardBody className="px-0 py-1">
            <ul className="divide-y divide-border">
              {items.map((t) => (
                <TxnRow
                  key={t.id}
                  t={t}
                  account={accName.get(t.account_id) ?? ""}
                  to={t.to_account_id ? (accName.get(t.to_account_id) ?? "") : null}
                  category={t.category_id ? (catName.get(t.category_id) ?? "") : null}
                />
              ))}
            </ul>
          </CardBody>
        </Card>
      ) : (
        <EmptyState
          icon={<Receipt className="size-6" />}
          title="No transactions"
          description="Add one from the Overview tab. Recurring payments are added when you press Record."
        />
      )}
      {txns.hasNextPage ? (
        <div className="flex justify-center">
          <Button variant="secondary" onClick={() => txns.fetchNextPage()} loading={txns.isFetchingNextPage}>
            Load more
          </Button>
        </div>
      ) : null}
    </div>
  );
}

function TxnRow({ t, account, to, category }: { t: Txn; account: string; to: string | null; category: string | null }) {
  const money = useMoney();
  const { deleteTxn } = useFinanceMutations();
  const signed = t.kind === "income" ? t.amount_paise : t.kind === "expense" ? -t.amount_paise : 0;
  const title = t.note || category || (t.kind === "transfer" ? "Transfer" : "Uncategorised");
  async function remove() {
    if (!window.confirm(`Delete “${title}”?`)) return;
    try {
      await deleteTxn.mutateAsync(t.id);
    } catch (e) {
      toast.error(errorMessage(e));
    }
  }
  return (
    <li className="group flex items-center gap-3 px-4 py-2.5">
      <span className="w-14 shrink-0 text-xs text-muted tabular-nums">{dayLabel(t.day)}</span>
      <span className="min-w-0 flex-1">
        <span className="block truncate text-sm">{title}</span>
        <span className="flex items-center gap-1 truncate text-xs text-muted">
          {t.kind === "transfer" ? (
            <>
              {account} <ArrowRightLeft className="size-3" aria-label="to" /> {to}
            </>
          ) : (
            <>
              {account}
              {category && t.note ? ` · ${category}` : ""}
            </>
          )}
        </span>
      </span>
      <span
        className={`shrink-0 text-sm font-medium tabular-nums ${signed > 0 ? "text-success" : signed < 0 ? "" : "text-muted"}`}
      >
        {t.kind === "transfer" ? money(t.amount_paise) : money(signed, { sign: true })}
      </span>
      <Button
        size="sm"
        variant="ghost"
        onClick={remove}
        aria-label={`Delete ${title}`}
        className="opacity-60 group-hover:opacity-100"
      >
        <Trash2 className="size-3.5" aria-hidden />
      </Button>
    </li>
  );
}
