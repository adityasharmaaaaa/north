# 0019 — Finance: paise in, balances out

**Status:** accepted (Phase 4, P4.4)

## Context
SPEC §12 asks for income, expenses, budgets, categories, savings goals, investments, recurring
payments and subscriptions, charts, and a purchase decision assistant. Every financial record
must come from an explicit user action. Phase 4 decision 3 fixes the money model: INR only,
integer paise, with accounts.

## Decision
- **One `finance` module beside `learning | habits | projects | fitness`.** It imports only
  `goals`, `users` and `activity`. The dashboard reads `finance.today`; goals learn about savings
  through `goals.stats_hooks.savings_by_goal` (ADR 0001).
- **Integer paise everywhere** (`bigint`, `amount_paise > 0`). The API speaks paise; the UI
  parses typed rupees (`1,299.50`) and formats with Indian grouping (`₹1,23,456`, `₹2.5 L`).
- **Balances are computed, never stored.** An account's ledger is its opening balance plus
  income, minus expenses, minus transfers out, plus transfers in. A card's balance goes
  negative as it is spent and back to zero when a transfer pays it. Transfers move money and
  are left out of income, spending and saving.
- **Investments are valued by hand.** `account_valuations` holds one value per account per day.
  An investment's balance is its latest valuation plus money moved in or out after that day, so a
  SIP made after a valuation still shows. The ledger is shown as "put in" beside it.
- **Transaction shape is enforced twice**: Pydantic and CHECK constraints (a transfer has a
  target and no category, never to itself). A category's kind must match the transaction's
  (`category_kind_mismatch`). No future days (`future_day`).
- **Archive, don't delete.** Accounts and categories with history are archived
  (`account_in_use`, `category_in_use`; FKs are RESTRICT). Archived accounts take no new
  money but their old transactions stay editable. Deleting a recurring payment keeps what was
  recorded (SET NULL).
- **Starter categories** (the SPEC §12 list plus income ones) are added the first time a user
  with none reads them, the exercise-library pattern.
- **Budgets are one monthly amount per expense category**, the same every month, set with an
  absolute PUT that upserts (`ON CONFLICT`), so two quick saves can't race. Months are calendar
  months of the local `day` each transaction stores.
- **Recurring payments are never recorded by themselves.** They show as overdue / due today /
  soon (7 days). **Record** creates the expense (defaults: today, the payment's amount, account
  and category) and moves `next_due` on; **Skip** only moves it. Monthly and yearly payments
  keep their `anchor_day`, so the 31st falls on the 30th or 28th and comes back. Yearly cost is
  amount × 52, 12 or 1.
- **Savings goals** read the linked account's balance against a target. With a target date they
  get a health from the goals timeline rule (`compute_health`, from the day they were made) and
  the monthly saving needed; with a saving rate, an ETA. A linked goal gets `savings_progress`
  and the worse of its own health and the savings health. Goals are soft-deleted, so a listener
  clears the link.
- **Saving rate** is the average of income − expense over the last 3 full months that had any.
- **The purchase check is pure** (`POST /finance/purchase-check`, nothing written). Free cash is
  bank, cash, wallet and card balances minus recurring payments due in the next 30 days.
  Money decides first: more than free cash is **wait**; more than half of it, over the
  category's budget room, or over 3 months of saving (or no saving at all) is **think**; else
  **go**. Usefulness ≥ 4 with high priority lifts think to go; usefulness ≤ 2 with low priority
  drops go to think. Each savings goal paid from the same account (or any, when no account is
  picked) shows progress before and after and the delay in days at the saving rate. Every
  reason that counted is listed.
- **Hide amounts** is a per-device toggle in localStorage (for using the app in public). It
  masks every amount on `/finance` and the dashboard widget.
- **CSV export** (`GET /finance/transactions.csv`) takes the list filters, writes rupees with two
  decimals, and prefixes cells starting with `= + - @` so a spreadsheet won't run them.

## Consequences
- Balances read every transaction's five columns. That is fine for one person (tens of
  thousands of rows); if it ever isn't, keep a per-account running total.
- Two savings goals on one account each count the whole balance. Use one account (or pot) per
  goal when that matters.
- Bank statement import, multiple currencies and per-month budget overrides are out of scope.
- **Found while building this:** FastAPI runs a `yield` dependency's exit after the response is
  sent unless it has `scope="function"`. `get_db` committed after the response went out, so a
  client refetching on success could read pre-write state (the flaky e2e steps). `DB` now uses
  `scope="function"`, and a test pins it.
