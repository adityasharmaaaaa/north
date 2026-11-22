"use client";

import { Archive, ArchiveRestore, LineChart as LineIcon, Wallet } from "lucide-react";
import { useState, type FormEvent } from "react";
import { toast } from "sonner";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { Dialog } from "@/components/ui/dialog";
import { EmptyState, ErrorNote, Skeleton } from "@/components/ui/feedback";
import { Field, Input, Select } from "@/components/ui/input";
import { errorMessage } from "@/lib/api/client";

import { useAccounts, useFinanceMutations, useValuations, type Account, type AccountKind } from "./api";
import { ACCOUNT_KIND_LABEL, dayLabel, parseRupees, parseSignedRupees, useMoney } from "./format";

export function AccountsTab({ today }: { today: string }) {
  const [showArchived, setShowArchived] = useState(false);
  const accounts = useAccounts(showArchived);
  const money = useMoney();
  const [valuing, setValuing] = useState<Account | null>(null);
  const { updateAccount } = useFinanceMutations();

  return (
    <div className="grid gap-4 lg:grid-cols-[1fr_20rem]">
      <div className="space-y-3">
        {accounts.error ? <ErrorNote message={errorMessage(accounts.error)} /> : null}
        {accounts.isLoading ? (
          <Skeleton className="h-48" />
        ) : accounts.data?.length ? (
          <Card>
            <CardBody className="px-0 py-1">
              <ul className="divide-y divide-border">
                {accounts.data.map((a) => (
                  <li key={a.id} className="flex flex-wrap items-center gap-x-3 gap-y-1 px-4 py-3">
                    <span className="min-w-0 flex-1">
                      <span className="flex items-center gap-2 text-sm font-medium">
                        {a.name}
                        {a.archived_at ? <Badge>Archived</Badge> : null}
                      </span>
                      <span className="block text-xs text-muted">
                        {ACCOUNT_KIND_LABEL[a.kind]} · {a.transaction_count} transaction
                        {a.transaction_count === 1 ? "" : "s"}
                        {a.latest_valuation ? ` · valued ${dayLabel(a.latest_valuation.as_of)}` : ""}
                      </span>
                    </span>
                    <span className="text-right">
                      <span
                        className={`block text-sm font-semibold tabular-nums ${a.balance_paise < 0 ? "text-danger" : ""}`}
                      >
                        {money(a.balance_paise)}
                      </span>
                      {a.kind === "investment" && a.balance_paise !== a.ledger_paise ? (
                        <span className="block text-xs text-muted tabular-nums">
                          {money(a.ledger_paise)} put in · {money(a.balance_paise - a.ledger_paise, { sign: true })}
                        </span>
                      ) : null}
                    </span>
                    {a.kind === "investment" && !a.archived_at ? (
                      <Button size="sm" variant="secondary" onClick={() => setValuing(a)}>
                        <LineIcon className="size-3.5" aria-hidden /> Value
                      </Button>
                    ) : null}
                    <Button
                      size="sm"
                      variant="ghost"
                      aria-label={a.archived_at ? `Restore ${a.name}` : `Archive ${a.name}`}
                      title={a.archived_at ? "Restore" : "Archive"}
                      onClick={() =>
                        updateAccount.mutate(
                          { id: a.id, archived: !a.archived_at },
                          { onError: (e) => toast.error(errorMessage(e)) },
                        )
                      }
                    >
                      {a.archived_at ? (
                        <ArchiveRestore className="size-3.5" aria-hidden />
                      ) : (
                        <Archive className="size-3.5" aria-hidden />
                      )}
                    </Button>
                  </li>
                ))}
              </ul>
            </CardBody>
          </Card>
        ) : (
          <EmptyState
            icon={<Wallet className="size-6" />}
            title="No accounts yet"
            description="Add your bank account, cash and cards. Balances are worked out from what you record."
          />
        )}
        <label className="flex items-center gap-2 text-xs text-muted">
          <input type="checkbox" checked={showArchived} onChange={(e) => setShowArchived(e.target.checked)} />
          Show archived accounts
        </label>
      </div>
      <NewAccountForm />
      {valuing ? <ValuationDialog account={valuing} today={today} onClose={() => setValuing(null)} /> : null}
    </div>
  );
}

function NewAccountForm() {
  const { createAccount } = useFinanceMutations();
  const [name, setName] = useState("");
  const [kind, setKind] = useState<AccountKind>("bank");
  const [opening, setOpening] = useState("");
  const [error, setError] = useState<string | null>(null);

  async function submit(e: FormEvent) {
    e.preventDefault();
    const paise = parseSignedRupees(opening);
    if (paise == null) return setError("Enter the opening balance in rupees (negative for a card that owes).");
    setError(null);
    try {
      await createAccount.mutateAsync({ name: name.trim(), kind, opening_balance_paise: paise });
      setName("");
      setOpening("");
    } catch (err) {
      setError(errorMessage(err));
    }
  }

  return (
    <Card>
      <CardHeader title="New account" />
      <CardBody>
        <form onSubmit={submit} className="space-y-3">
          {error ? <ErrorNote message={error} /> : null}
          <Field id="acc-name" label="Name">
            <Input id="acc-name" required maxLength={80} value={name} onChange={(e) => setName(e.target.value)} />
          </Field>
          <Field id="acc-kind" label="Kind">
            <Select id="acc-kind" value={kind} onChange={(e) => setKind(e.target.value as AccountKind)}>
              {Object.entries(ACCOUNT_KIND_LABEL).map(([k, label]) => (
                <option key={k} value={k}>
                  {label}
                </option>
              ))}
            </Select>
          </Field>
          <Field id="acc-opening" label="Balance today (₹)" hint="What the account holds now. Negative if a card owes.">
            <Input
              id="acc-opening"
              inputMode="decimal"
              placeholder="0"
              value={opening}
              onChange={(e) => setOpening(e.target.value)}
            />
          </Field>
          <div className="flex justify-end">
            <Button type="submit" loading={createAccount.isPending}>
              Add account
            </Button>
          </div>
        </form>
      </CardBody>
    </Card>
  );
}

function ValuationDialog({ account, today, onClose }: { account: Account; today: string; onClose: () => void }) {
  const money = useMoney();
  const history = useValuations(account.id, true);
  const { setValuation } = useFinanceMutations();
  const [asOf, setAsOf] = useState(today);
  const [value, setValue] = useState("");
  const [error, setError] = useState<string | null>(null);

  async function submit(e: FormEvent) {
    e.preventDefault();
    const paise = parseRupees(value);
    if (paise == null) return setError("Enter what it is worth in rupees.");
    try {
      await setValuation.mutateAsync({ id: account.id, as_of: asOf, value_paise: paise });
      onClose();
    } catch (err) {
      setError(errorMessage(err));
    }
  }

  return (
    <Dialog
      open
      onOpenChange={(o) => (o ? null : onClose())}
      title={`Value ${account.name}`}
      description="Type what it's worth on a day. Money moved in or out after that day is added on top."
    >
      <form onSubmit={submit} className="space-y-3">
        {error ? <ErrorNote message={error} /> : null}
        <div className="grid grid-cols-2 gap-3">
          <Field id="val-day" label="As of">
            <Input id="val-day" type="date" max={today} value={asOf} onChange={(e) => setAsOf(e.target.value)} />
          </Field>
          <Field id="val-value" label="Worth (₹)">
            <Input id="val-value" inputMode="decimal" value={value} onChange={(e) => setValue(e.target.value)} />
          </Field>
        </div>
        {history.data?.length ? (
          <ul className="space-y-1 border-t border-border pt-3 text-xs text-muted">
            {history.data
              .slice(-5)
              .reverse()
              .map((v) => (
                <li key={v.as_of} className="flex justify-between tabular-nums">
                  <span>{dayLabel(v.as_of)}</span>
                  <span>{money(v.value_paise)}</span>
                </li>
              ))}
          </ul>
        ) : null}
        <div className="flex justify-end gap-2">
          <Button variant="secondary" onClick={onClose}>
            Cancel
          </Button>
          <Button type="submit" loading={setValuation.isPending}>
            Save value
          </Button>
        </div>
      </form>
    </Dialog>
  );
}
