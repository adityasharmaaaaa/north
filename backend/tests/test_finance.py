"""P4.4: finance. Balances with transfers, cards and valuations; categories and budgets in IST
months; recurring payments recorded only by hand; savings goals feeding goal health; the
purchase check; CSV export; isolation between users; the dashboard widget."""

import csv
import io
from collections.abc import Callable
from datetime import date, timedelta
from typing import Any

import sqlalchemy as sa
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.time import local_today
from app.modules.finance import money
from app.modules.finance.models import Cadence, SavingsGoal

Make = Callable[..., Any]
TZ = "Asia/Kolkata"


def _today() -> date:
    return local_today(TZ)


# --- pure ------------------------------------------------------------------------------


def test_months_and_due_days() -> None:
    assert money.add_months(date(2026, 1, 31), 1) == date(2026, 2, 28)
    # The anchor brings a 31st back after a short month.
    assert money.add_months(date(2026, 2, 28), 1, 31) == date(2026, 3, 31)
    assert money.add_months(date(2026, 12, 15), 1) == date(2027, 1, 15)
    assert money.add_months(date(2026, 1, 15), -1) == date(2025, 12, 15)
    anchor = date(2026, 1, 31)
    assert money.next_due(date(2026, 2, 28), Cadence.monthly, anchor) == date(2026, 3, 31)
    assert money.next_due(date(2026, 3, 1), Cadence.weekly, anchor) == date(2026, 3, 8)
    assert money.next_due(date(2028, 2, 29), Cadence.yearly, date(2028, 2, 29)) == date(2029, 2, 28)
    assert money.dues_between(
        date(2026, 1, 1), Cadence.weekly, date(2026, 1, 1), date(2026, 1, 20)
    ) == [
        date(2026, 1, 1),
        date(2026, 1, 8),
        date(2026, 1, 15),
    ]
    assert money.yearly_cost(49900, Cadence.monthly) == 598800
    assert money.yearly_cost(10000, Cadence.weekly) == 520000
    assert money.month_end(date(2028, 2, 3)) == date(2028, 2, 29)


def test_valuation_and_savings_forecast() -> None:
    d = date(2026, 6, 1)
    assert money.valued_balance([(d, 1000)], None) is None
    # A valuation, then a SIP after it.
    flows = [(d, 100_000), (d + timedelta(days=40), 10_000)]
    assert money.valued_balance(flows, (d + timedelta(days=30), 120_000)) == 130_000
    f = money.savings_forecast(25_000, 100_000, d + timedelta(days=365), d, 15_000)
    assert f.progress == 0.25 and f.remaining_paise == 75_000
    assert f.monthly_needed_paise is not None and 6000 < f.monthly_needed_paise < 6500
    assert f.eta == d + timedelta(days=round(5 * 365.25 / 12))
    done = money.savings_forecast(120_000, 100_000, None, d, 0)
    assert done.progress == 1 and done.eta == d and done.monthly_needed_paise is None
    assert money.saving_rate([(100, 40), (100, 80)]) == 40
    assert money.saving_rate([]) == 0


def test_purchase_verdicts() -> None:
    kw: dict[str, Any] = {
        "liquid": 100_000,
        "commitments": 20_000,
        "budget_room": None,
        "monthly_rate": 30_000,
    }
    go = money.purchase_check(10_000, **kw, usefulness=3, priority="medium")
    assert go.verdict == "go" and go.free_cash_paise == 80_000 and go.free_after_paise == 70_000
    # Over half the free cash: a stretch, unless it's valued.
    assert money.purchase_check(50_000, **kw, usefulness=3, priority="medium").verdict == "think"
    assert money.purchase_check(50_000, **kw, usefulness=5, priority="high").verdict == "go"
    # Affordable but low value.
    assert money.purchase_check(10_000, **kw, usefulness=1, priority="low").verdict == "think"
    # More than free cash after commitments: wait, whatever the value.
    wait = money.purchase_check(90_000, **kw, usefulness=5, priority="high")
    assert wait.verdict == "wait" and any("savings goal" in r for r in wait.reasons)
    over_budget = money.purchase_check(
        10_000, **{**kw, "budget_room": 5_000}, usefulness=3, priority="medium"
    )
    assert over_budget.verdict == "think" and over_budget.months_of_saving == 0.3
    no_saving = money.purchase_check(
        10_000, **{**kw, "monthly_rate": 0}, usefulness=3, priority="medium"
    )
    assert no_saving.verdict == "think" and no_saving.months_of_saving is None
    impacts = money.goal_impacts(
        30_000,
        [money.GoalState("Laptop", 60_000, 120_000, True), money.GoalState("Trip", 10, 100, False)],
        30_000,
    )
    assert impacts[0].progress_after == 0.25 and impacts[0].delay_days == 30
    assert impacts[1].affected is False and impacts[1].delay_days == 0


# --- accounts and transactions ---------------------------------------------------------


async def test_balances_transfers_and_cards(client: AsyncClient, make: Make) -> None:
    bank = await make("finance/accounts", name="HDFC", kind="bank", opening_balance_paise=500_000)
    card = await make("finance/accounts", name="Credit card", kind="card")
    cats = (await client.get("finance/categories")).json()
    by_name = {c["name"]: c for c in cats}
    assert {"Groceries", "Rent and utilities", "Salary"} <= set(by_name)
    groceries, salary = by_name["Groceries"]["id"], by_name["Salary"]["id"]

    await make(
        "finance/transactions",
        account_id=bank["id"],
        kind="income",
        amount_paise=10_000_000,
        category_id=salary,
    )
    await make(
        "finance/transactions",
        account_id=card["id"],
        amount_paise=250_000,
        category_id=groceries,
        note="Big shop",
    )
    await make(
        "finance/transactions",
        account_id=bank["id"],
        kind="transfer",
        amount_paise=250_000,
        to_account_id=card["id"],
        note="Card bill",
    )

    accounts = {a["name"]: a for a in (await client.get("finance/accounts")).json()}
    assert accounts["HDFC"]["balance_paise"] == 500_000 + 10_000_000 - 250_000
    assert accounts["Credit card"]["balance_paise"] == 0
    assert accounts["Credit card"]["transaction_count"] == 2

    summary = (await client.get("finance/summary")).json()
    # The transfer neither earns nor spends.
    assert summary["month"]["income_paise"] == 10_000_000
    assert summary["month"]["expense_paise"] == 250_000
    assert summary["net_worth_paise"] == 500_000 + 10_000_000 - 250_000
    assert summary["last_used"]["expense_account_id"] == card["id"]
    assert summary["last_used"]["expense_category_id"] == groceries

    # Shapes that can't be.
    bad = [
        {"account_id": bank["id"], "kind": "expense", "amount_paise": 100, "category_id": salary},
        {
            "account_id": bank["id"],
            "kind": "transfer",
            "amount_paise": 100,
            "to_account_id": bank["id"],
        },
        {
            "account_id": bank["id"],
            "amount_paise": 100,
            "day": (_today() + timedelta(days=1)).isoformat(),
        },
    ]
    codes = []
    for body in bad:
        r = await client.post("finance/transactions", json=body)
        assert r.status_code == 422, r.text
        codes.append(r.json()["code"])
    assert codes == ["category_kind_mismatch", "transfer_to_self", "future_day"]
    r = await client.post(
        "finance/transactions",
        json={
            "account_id": bank["id"],
            "kind": "income",
            "amount_paise": 100,
            "to_account_id": card["id"],
        },
    )
    assert r.status_code == 422
    r = await client.post(
        "finance/transactions", json={"account_id": bank["id"], "amount_paise": 0}
    )
    assert r.status_code == 422

    # An account with history is archived, never deleted.
    r = await client.delete(f"finance/accounts/{card['id']}")
    assert r.status_code == 409 and r.json()["code"] == "account_in_use"
    await client.patch(f"finance/accounts/{card['id']}", json={"archived": True})
    assert [a["name"] for a in (await client.get("finance/accounts")).json()] == ["HDFC"]
    r = await client.post(
        "finance/transactions", json={"account_id": card["id"], "amount_paise": 5}
    )
    assert r.json()["code"] == "account_archived"
    empty = await make("finance/accounts", name="Old wallet", kind="wallet")
    assert (await client.delete(f"finance/accounts/{empty['id']}")).status_code == 204
    r = await client.post("finance/accounts", json={"name": "hdfc"})
    assert r.status_code == 409 and r.json()["code"] == "account_name_taken"


async def test_edit_list_search_and_csv(client: AsyncClient, make: Make) -> None:
    bank = await make("finance/accounts", name="Bank", opening_balance_paise=0)
    t = await make(
        "finance/transactions", account_id=bank["id"], amount_paise=12_345, note="=HYPERLINK(evil)"
    )
    yesterday = (_today() - timedelta(days=1)).isoformat()
    await make(
        "finance/transactions", account_id=bank["id"], amount_paise=500, note="Chai", day=yesterday
    )
    r = await client.patch(f"finance/transactions/{t['id']}", json={"amount_paise": 20_000})
    assert r.status_code == 200 and r.json()["amount_paise"] == 20_000
    r = await client.patch(f"finance/transactions/{t['id']}", json={"to_account_id": bank["id"]})
    assert r.status_code == 422

    page = (await client.get("finance/transactions", params={"limit": 1})).json()
    assert len(page["items"]) == 1 and page["next_cursor"]
    assert page["items"][0]["id"] == t["id"]  # newest day first
    nxt = (
        await client.get("finance/transactions", params={"limit": 1, "cursor": page["next_cursor"]})
    ).json()
    assert nxt["items"][0]["note"] == "Chai" and nxt["next_cursor"] is None
    found = (await client.get("finance/transactions", params={"q": "cha"})).json()["items"]
    assert [x["note"] for x in found] == ["Chai"]
    # LIKE wildcards are literal.
    assert (await client.get("finance/transactions", params={"q": "%"})).json()["items"] == []

    r = await client.get("finance/transactions.csv")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv")
    rows = list(csv.reader(io.StringIO(r.text)))
    assert rows[0][:3] == ["date", "kind", "amount_inr"]
    assert rows[1][2] == "5.00" and rows[2][2] == "200.00"
    assert rows[2][6] == "'=HYPERLINK(evil)"  # not a formula in a spreadsheet

    assert (await client.delete(f"finance/transactions/{t['id']}")).status_code == 204
    acc = (await client.get(f"finance/accounts/{bank['id']}")).json()
    assert acc["balance_paise"] == -500
    log = (await client.get("activity", params={"entity_type": "transaction"})).json()
    assert {e["action"] for e in log["items"]} >= {"created", "updated", "deleted"}


async def test_investment_valuations(client: AsyncClient, make: Make) -> None:
    bank = await make("finance/accounts", name="Bank", opening_balance_paise=1_000_000)
    inv = await make("finance/accounts", name="Index fund", kind="investment")
    week_ago = (_today() - timedelta(days=7)).isoformat()
    await make(
        "finance/transactions",
        account_id=bank["id"],
        kind="transfer",
        amount_paise=300_000,
        to_account_id=inv["id"],
        day=week_ago,
    )
    r = await client.put(
        f"finance/accounts/{inv['id']}/valuations/{week_ago}", json={"value_paise": 330_000}
    )
    assert r.status_code == 200
    await make(
        "finance/transactions",
        account_id=bank["id"],
        kind="transfer",
        amount_paise=50_000,
        to_account_id=inv["id"],
    )
    a = (await client.get(f"finance/accounts/{inv['id']}")).json()
    assert a["ledger_paise"] == 350_000  # money put in
    assert a["balance_paise"] == 380_000  # valuation plus the SIP after it
    assert a["latest_valuation"]["value_paise"] == 330_000
    # Same day overwrites.
    await client.put(
        f"finance/accounts/{inv['id']}/valuations/{week_ago}", json={"value_paise": 310_000}
    )
    vals = (await client.get(f"finance/accounts/{inv['id']}/valuations")).json()
    assert [v["value_paise"] for v in vals] == [310_000]
    r = await client.put(
        f"finance/accounts/{bank['id']}/valuations/{week_ago}", json={"value_paise": 1}
    )
    assert r.json()["code"] == "not_investment_account"
    future = (_today() + timedelta(days=1)).isoformat()
    r = await client.put(
        f"finance/accounts/{inv['id']}/valuations/{future}", json={"value_paise": 1}
    )
    assert r.json()["code"] == "future_day"
    r = await client.patch(f"finance/accounts/{inv['id']}", json={"kind": "bank"})
    assert r.json()["code"] == "account_has_valuations"
    r = await client.delete(f"finance/accounts/{inv['id']}/valuations/{week_ago}")
    assert r.status_code == 204
    a = (await client.get(f"finance/accounts/{inv['id']}")).json()
    assert a["balance_paise"] == a["ledger_paise"] == 350_000


# --- categories, budgets and months ----------------------------------------------------


async def test_budgets_count_local_months(client: AsyncClient, make: Make) -> None:
    bank = await make("finance/accounts", name="Bank", opening_balance_paise=10_000_000)
    cats = {c["name"]: c for c in (await client.get("finance/categories")).json()}
    food = cats["Eating out"]["id"]
    r = await client.put(f"finance/budgets/{food}", json={"monthly_paise": 500_000})
    assert r.status_code == 200 and r.json()["budget_paise"] == 500_000
    r = await client.put(f"finance/budgets/{cats['Salary']['id']}", json={"monthly_paise": 1})
    assert r.json()["code"] == "not_expense_category"

    first = money.month_start(_today())
    await make(
        "finance/transactions",
        account_id=bank["id"],
        amount_paise=200_000,
        category_id=food,
        day=first.isoformat(),
    )
    # The last day of last month belongs to last month, not this one.
    await make(
        "finance/transactions",
        account_id=bank["id"],
        amount_paise=900_000,
        category_id=food,
        day=(first - timedelta(days=1)).isoformat(),
    )
    s = (await client.get("finance/summary")).json()
    line = next(b for b in s["budgets"] if b["category"]["id"] == food)
    assert line["spent_paise"] == 200_000 and line["left_paise"] == 300_000
    assert s["budget_total_paise"] == 500_000
    assert s["spent_by_category"][0] == {
        "category_id": food,
        "name": "Eating out",
        "spent_paise": 200_000,
    }
    # Last month saved -9000 rupees: the saving rate counts full months with activity.
    assert s["monthly_saving_rate_paise"] == -900_000

    ins = (await client.get("finance/insights", params={"months": 3})).json()
    assert len(ins["months"]) == 3
    assert [m["expense_paise"] for m in ins["months"][-2:]] == [900_000, 200_000]
    assert ins["pattern"][0]["this_month_paise"] == 200_000
    assert ins["pattern"][-1]["last_month_paise"] == 900_000

    # A used category is archived, not deleted; a fresh one goes.
    r = await client.delete(f"finance/categories/{food}")
    assert r.json()["code"] == "category_in_use"
    new = await make("finance/categories", name="Pets")
    assert (await client.delete(f"finance/categories/{new['id']}")).status_code == 204
    r = await client.post("finance/categories", json={"name": "groceries"})
    assert r.json()["code"] == "category_name_taken"
    r = await client.put(f"finance/budgets/{food}", json={"monthly_paise": None})
    assert r.json()["budget_paise"] is None


# --- recurring payments ----------------------------------------------------------------


async def test_recurring_recorded_by_hand(client: AsyncClient, make: Make) -> None:
    bank = await make("finance/accounts", name="Bank", opening_balance_paise=5_000_000)
    cats = {c["name"]: c for c in (await client.get("finance/categories")).json()}
    today = _today()
    rent = await make(
        "finance/recurring",
        name="Rent",
        amount_paise=2_000_000,
        next_due=(today - timedelta(days=2)).isoformat(),
        account_id=bank["id"],
        category_id=cats["Rent and utilities"]["id"],
    )
    netflix = await make(
        "finance/recurring",
        name="Netflix",
        amount_paise=64_900,
        next_due=(today + timedelta(days=3)).isoformat(),
        is_subscription=True,
        account_id=bank["id"],
    )
    await make(
        "finance/recurring",
        name="Domain",
        amount_paise=100_000,
        cadence="yearly",
        next_due=(today + timedelta(days=200)).isoformat(),
        account_id=bank["id"],
    )
    assert rent["state"] == "overdue" and netflix["state"] == "upcoming"
    assert netflix["yearly_cost_paise"] == 64_900 * 12

    # Nothing was recorded by itself.
    assert (await client.get("finance/transactions")).json()["items"] == []
    s = (await client.get("finance/summary")).json()
    assert [d["name"] for d in s["due"]] == ["Rent", "Netflix"]

    r = await client.post(f"finance/recurring/{rent['id']}/record", json={})
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["transaction"]["amount_paise"] == 2_000_000
    assert body["transaction"]["recurring_id"] == rent["id"]
    assert body["transaction"]["day"] == today.isoformat()
    assert body["transaction"]["category_id"] == cats["Rent and utilities"]["id"]
    assert (
        body["recurring"]["next_due"] == money.add_months(today - timedelta(days=2), 1).isoformat()
    )

    r = await client.post(f"finance/recurring/{netflix['id']}/skip")
    assert r.json()["next_due"] == money.add_months(today + timedelta(days=3), 1).isoformat()
    assert len((await client.get("finance/transactions")).json()["items"]) == 1

    ins = (await client.get("finance/insights")).json()
    assert ins["subscriptions_yearly_paise"] == 64_900 * 12
    assert ins["recurring_yearly_paise"] == 2_000_000 * 12 + 64_900 * 12 + 100_000

    # Deleting a payment keeps what was recorded.
    assert (await client.delete(f"finance/recurring/{rent['id']}")).status_code == 204
    items = (await client.get("finance/transactions")).json()["items"]
    assert len(items) == 1 and items[0]["recurring_id"] is None
    r = await client.post(
        "finance/recurring",
        json={
            "name": "x",
            "amount_paise": 1,
            "next_due": today.isoformat(),
            "account_id": bank["id"],
            "category_id": cats["Salary"]["id"],
        },
    )
    assert r.json()["code"] == "category_kind_mismatch"


# --- savings goals and goal health -----------------------------------------------------


async def test_savings_feed_goal_health(client: AsyncClient, make: Make, db: AsyncSession) -> None:
    savings_acc = await make("finance/accounts", name="Savings", opening_balance_paise=2_000_000)
    goal = await make("goals", title="Buy a laptop", horizon="quarterly")
    target = (_today() + timedelta(days=100)).isoformat()
    sg = await make(
        "finance/savings",
        name="Laptop",
        target_paise=10_000_000,
        target_date=target,
        account_id=savings_acc["id"],
        goal_id=goal["id"],
    )
    assert sg["progress"] == 0.2 and sg["remaining_paise"] == 8_000_000
    assert sg["goal"]["title"] == "Buy a laptop" and sg["health"] == "on_track"
    g = (await client.get(f"goals/{goal['id']}")).json()
    assert g["savings_progress"] == 0.2 and g["health"] == "on_track"

    # Started long ago and only a fifth of the way: the goal is off track.
    await db.execute(
        sa.update(SavingsGoal)
        .where(SavingsGoal.id == sg["id"])
        .values(start_date=_today() - timedelta(days=300))
    )
    g = (await client.get(f"goals/{goal['id']}")).json()
    assert g["health"] == "off_track"

    r = await client.post(
        "finance/savings",
        json={
            "name": "x",
            "target_paise": 1,
            "account_id": savings_acc["id"],
            "target_date": (_today() - timedelta(days=1)).isoformat(),
        },
    )
    assert r.json()["code"] == "target_in_past"

    # A soft-deleted goal is unlinked.
    assert (await client.delete(f"goals/{goal['id']}")).status_code == 204
    s = (await client.get("finance/savings")).json()
    assert s[0]["goal_id"] is None and s[0]["goal"] is None


async def test_purchase_check(client: AsyncClient, make: Make) -> None:
    bank = await make("finance/accounts", name="Bank", opening_balance_paise=10_000_000)
    other_acc = await make("finance/accounts", name="Goal pot", opening_balance_paise=1_000_000)
    await make(
        "finance/accounts", name="Stocks", kind="investment", opening_balance_paise=50_000_000
    )
    cats = {c["name"]: c for c in (await client.get("finance/categories")).json()}
    shop = cats["Shopping"]["id"]
    await client.put(f"finance/budgets/{shop}", json={"monthly_paise": 1_000_000})
    await make(
        "finance/recurring",
        name="Rent",
        amount_paise=3_000_000,
        next_due=(_today() + timedelta(days=5)).isoformat(),
        account_id=bank["id"],
    )
    await make("finance/savings", name="Trip", target_paise=5_000_000, account_id=other_acc["id"])

    r = await client.post(
        "finance/purchase-check",
        json={
            "price_paise": 2_000_000,
            "account_id": bank["id"],
            "category_id": shop,
            "usefulness": 4,
            "priority": "medium",
        },
    )
    assert r.status_code == 200, r.text
    out = r.json()
    # Investments aren't spendable; rent due in the next 30 days is committed.
    assert out["liquid_paise"] == 11_000_000
    assert out["commitments_paise"] == 3_000_000
    assert out["free_cash_paise"] == 8_000_000 and out["free_after_paise"] == 6_000_000
    assert out["budget_room_paise"] == 1_000_000
    assert out["verdict"] == "think"  # over this month's shopping budget, no saving rate
    assert out["goals"][0]["name"] == "Trip" and out["goals"][0]["affected"] is False

    big = (await client.post("finance/purchase-check", json={"price_paise": 9_000_000})).json()
    assert big["verdict"] == "wait"
    assert big["goals"][0]["affected"] is True and big["goals"][0]["progress_after"] == 0
    # Nothing was written.
    assert (await client.get("finance/transactions")).json()["items"] == []


# --- isolation and dashboard -----------------------------------------------------------


async def test_isolation_and_dashboard(client: AsyncClient, make: Make, other: AsyncClient) -> None:
    bank = await make("finance/accounts", name="Bank")
    t = await make("finance/transactions", account_id=bank["id"], amount_paise=1000)
    for path in (f"finance/accounts/{bank['id']}", f"finance/transactions/{t['id']}"):
        assert (await other.patch(path, json={})).status_code == 404
    r = await other.post("finance/transactions", json={"account_id": bank["id"], "amount_paise": 1})
    assert r.status_code == 404 and r.json()["code"] == "account_not_found"
    assert (await other.get("finance/accounts")).json() == []

    dash = (await client.get("dashboard/today")).json()
    assert dash["finance"]["spent_paise"] == 1000
    assert dash["finance"]["top_categories"][0]["name"] == "Uncategorised"
    layout = (await client.get("dashboard/layout")).json()
    assert "finance" in [w["id"] for w in layout["widgets"]]
