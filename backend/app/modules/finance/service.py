"""Personal finance (P4.4). Owns accounts, categories and budgets, transactions, recurring
payments, savings goals and investment valuations. INR only, in integer paise.

Balances, monthly totals, budget use and savings progress are computed on read, never
stored. Transactions are only created by an explicit user action (a form, or Record on a
due recurring payment), never in the background (SPEC §12).

A savings goal linked to a goal feeds that goal's health through
`goals.stats_hooks.savings_by_goal`, registered at startup (ADR 0001)."""

import csv
import io
import uuid
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import Conflict, NotFound, Unprocessable
from app.core.time import local_today, utcnow
from app.modules.activity import service as activity
from app.modules.finance import money
from app.modules.finance.models import (
    Account,
    AccountKind,
    AccountValuation,
    Budget,
    CategoryKind,
    FinanceCategory,
    RecurringPayment,
    SavingsGoal,
    Transaction,
    TxnKind,
)
from app.modules.finance.schemas import (
    AccountCreate,
    AccountOut,
    AccountPatch,
    BudgetLine,
    CategoryCreate,
    CategoryOut,
    CategoryPatch,
    CategorySpend,
    FinanceInsights,
    FinanceSummary,
    FinanceToday,
    GoalImpactOut,
    LastUsed,
    MonthTotals,
    PatternPoint,
    PurchaseIn,
    PurchaseOut,
    RecordIn,
    RecordOut,
    RecurringCreate,
    RecurringOut,
    RecurringPatch,
    SavingsCreate,
    SavingsOut,
    SavingsPatch,
    TxnCreate,
    TxnOut,
    TxnPage,
    TxnPatch,
    ValuationOut,
)
from app.modules.goals import service as goals
from app.modules.goals.progress import HealthStatus, compute_health, worse_health
from app.modules.users import service as users
from app.shared.enums import ActivityAction, Actor, GoalStatus
from app.shared.schemas import decode_cursor, offset_page

__all__ = ["register_hooks", "today"]

MAX_INSIGHT_MONTHS = 36
SAVING_RATE_MONTHS = 3
COMMITMENT_DAYS = 30
UPCOMING_DAYS = 7
# Bank, cash, wallet and card money can be spent today; investments can't.
LIQUID = (AccountKind.bank, AccountKind.cash, AccountKind.wallet, AccountKind.card)

EXP, INC = CategoryKind.expense, CategoryKind.income
STARTER_CATEGORIES: list[tuple[str, CategoryKind]] = [
    ("Rent and utilities", EXP),
    ("Groceries", EXP),
    ("Eating out", EXP),
    ("Transport", EXP),
    ("Fitness", EXP),
    ("Shopping", EXP),
    ("Entertainment", EXP),
    ("Travel", EXP),
    ("Health", EXP),
    ("Education", EXP),
    ("Subscriptions", EXP),
    ("Other", EXP),
    ("Salary", INC),
    ("Freelance", INC),
    ("Interest and dividends", INC),
    ("Gifts", INC),
    ("Other income", INC),
]


async def _record(
    db: AsyncSession,
    user_id: uuid.UUID,
    entity_type: str,
    entity_id: uuid.UUID,
    action: ActivityAction,
    changes: dict[str, Any] | None,
    actor: Actor = Actor.user,
) -> None:
    await activity.record(
        db,
        user_id=user_id,
        entity_type=entity_type,
        entity_id=entity_id,
        action=action,
        actor=actor,
        changes=changes,
    )


async def _owned[T](
    db: AsyncSession, model: type[T], user_id: uuid.UUID, row_id: uuid.UUID, what: str
) -> T:
    row = await db.get(model, row_id)
    if row is None or getattr(row, "user_id", None) != user_id:
        raise NotFound(f"{what.capitalize()} not found.", code=f"{what}_not_found")
    return row


def _not_future(day: date, user: users.User) -> None:
    if day > local_today(user.timezone):
        raise Unprocessable("That day hasn't happened yet.", code="future_day")


def _archive(row: Any, data: dict[str, Any]) -> None:
    """Turn an `archived` flag in a patch into `archived_at`."""
    if "archived" in data:
        archived = data.pop("archived")
        if archived is not None:
            data["archived_at"] = (row.archived_at or utcnow()) if archived else None


async def _unique_name(
    db: AsyncSession, model: Any, user_id: uuid.UUID, name: str, code: str, skip: uuid.UUID | None
) -> None:
    stmt = sa.select(model.id).where(
        model.user_id == user_id, sa.func.lower(model.name) == name.strip().lower()
    )
    if skip:
        stmt = stmt.where(model.id != skip)
    if await db.scalar(stmt.limit(1)):
        raise Conflict("That name is already used.", code=code)


# --- balances --------------------------------------------------------------------------


@dataclass
class Ledger:
    """Signed money movements per account, by day."""

    flows: dict[uuid.UUID, list[tuple[date, int]]] = field(
        default_factory=lambda: defaultdict(list)
    )
    counts: dict[uuid.UUID, int] = field(default_factory=lambda: defaultdict(int))

    def total(self, account_id: uuid.UUID) -> int:
        return sum(a for _, a in self.flows.get(account_id, []))


async def _ledger(db: AsyncSession, user_id: uuid.UUID) -> Ledger:
    rows = await db.execute(
        sa.select(
            Transaction.account_id,
            Transaction.to_account_id,
            Transaction.kind,
            Transaction.amount_paise,
            Transaction.day,
        ).where(Transaction.user_id == user_id)
    )
    ledger = Ledger()
    for account_id, to_id, kind, amount, day in rows.all():
        ledger.counts[account_id] += 1
        ledger.flows[account_id].append((day, amount if kind == TxnKind.income else -amount))
        if to_id is not None:
            ledger.counts[to_id] += 1
            ledger.flows[to_id].append((day, amount))
    return ledger


async def _latest_valuations(
    db: AsyncSession, user_id: uuid.UUID
) -> dict[uuid.UUID, tuple[date, int]]:
    rows = await db.execute(
        sa.select(AccountValuation.account_id, AccountValuation.as_of, AccountValuation.value_paise)
        .where(AccountValuation.user_id == user_id)
        .order_by(AccountValuation.as_of)
    )
    # Later rows overwrite earlier ones, leaving each account's latest.
    return {a: (d, v) for a, d, v in rows.all()}


async def _accounts_out(
    db: AsyncSession, user_id: uuid.UUID, accounts: list[Account]
) -> list[AccountOut]:
    ledger = await _ledger(db, user_id)
    valuations = await _latest_valuations(db, user_id)
    out = []
    for a in accounts:
        item = AccountOut.model_validate(a)
        item.ledger_paise = a.opening_balance_paise + ledger.total(a.id)
        item.balance_paise = item.ledger_paise
        item.transaction_count = ledger.counts.get(a.id, 0)
        v = valuations.get(a.id) if a.kind == AccountKind.investment else None
        if v is not None:
            item.latest_valuation = ValuationOut(as_of=v[0], value_paise=v[1])
            item.balance_paise = money.valued_balance(ledger.flows.get(a.id, []), v) or 0
        out.append(item)
    return out


async def _all_accounts(
    db: AsyncSession, user_id: uuid.UUID, include_archived: bool = True
) -> list[Account]:
    stmt = sa.select(Account).where(Account.user_id == user_id)
    if not include_archived:
        stmt = stmt.where(Account.archived_at.is_(None))
    rows = await db.scalars(stmt.order_by(Account.position, Account.created_at))
    return list(rows.all())


async def _balances(db: AsyncSession, user_id: uuid.UUID) -> dict[uuid.UUID, AccountOut]:
    return {a.id: a for a in await _accounts_out(db, user_id, await _all_accounts(db, user_id))}


# --- accounts --------------------------------------------------------------------------


async def list_accounts(
    db: AsyncSession, user: users.User, *, include_archived: bool = False
) -> list[AccountOut]:
    return await _accounts_out(
        db, user.id, await _all_accounts(db, user.id, include_archived=include_archived)
    )


async def account_out(db: AsyncSession, user: users.User, account_id: uuid.UUID) -> AccountOut:
    a = await _owned(db, Account, user.id, account_id, "account")
    return (await _accounts_out(db, user.id, [a]))[0]


async def create_account(db: AsyncSession, user: users.User, data: AccountCreate) -> AccountOut:
    await _unique_name(db, Account, user.id, data.name, "account_name_taken", None)
    position = await db.scalar(
        sa.select(sa.func.coalesce(sa.func.max(Account.position) + 1, 0)).where(
            Account.user_id == user.id
        )
    )
    a = Account(
        user_id=user.id,
        name=data.name.strip(),
        kind=data.kind,
        opening_balance_paise=data.opening_balance_paise,
        position=position or 0,
    )
    db.add(a)
    await db.flush()
    await _record(
        db, user.id, "account", a.id, ActivityAction.created, activity.snapshot(a, ["name", "kind"])
    )
    return await account_out(db, user, a.id)


async def update_account(
    db: AsyncSession, user: users.User, account_id: uuid.UUID, patch: AccountPatch
) -> AccountOut:
    a = await _owned(db, Account, user.id, account_id, "account")
    data = patch.model_dump(exclude_unset=True)
    if data.get("name"):
        data["name"] = data["name"].strip()
        await _unique_name(db, Account, user.id, data["name"], "account_name_taken", a.id)
    for k in ("name", "kind", "opening_balance_paise", "position"):
        if k in data and data[k] is None:
            data.pop(k)
    if data.get("kind") not in (None, AccountKind.investment) and a.kind == AccountKind.investment:
        has_valuations = await db.scalar(
            sa.select(AccountValuation.id).where(AccountValuation.account_id == a.id).limit(1)
        )
        if has_valuations:
            raise Conflict(
                "Remove this account's valuations before changing its kind.",
                code="account_has_valuations",
            )
    _archive(a, data)
    changes = activity.diff(a, data)
    for k, v in data.items():
        setattr(a, k, v)
    await db.flush()
    if changes:
        await _record(db, user.id, "account", a.id, ActivityAction.updated, changes)
    return await account_out(db, user, a.id)


async def delete_account(db: AsyncSession, user: users.User, account_id: uuid.UUID) -> None:
    a = await _owned(db, Account, user.id, account_id, "account")
    used = await db.scalar(
        sa.select(
            sa.exists().where(
                sa.or_(Transaction.account_id == a.id, Transaction.to_account_id == a.id)
            )
            | sa.exists().where(RecurringPayment.account_id == a.id)
            | sa.exists().where(SavingsGoal.account_id == a.id)
        )
    )
    if used:
        raise Conflict(
            "This account has transactions, payments or savings goals. Archive it instead.",
            code="account_in_use",
        )
    await db.delete(a)
    await db.flush()
    await _record(db, user.id, "account", a.id, ActivityAction.deleted, None)


async def _live_account(db: AsyncSession, user_id: uuid.UUID, account_id: uuid.UUID) -> Account:
    a = await _owned(db, Account, user_id, account_id, "account")
    if a.archived_at is not None:
        raise Unprocessable("That account is archived.", code="account_archived")
    return a


# --- valuations ------------------------------------------------------------------------


async def _investment(db: AsyncSession, user_id: uuid.UUID, account_id: uuid.UUID) -> Account:
    a = await _owned(db, Account, user_id, account_id, "account")
    if a.kind != AccountKind.investment:
        raise Unprocessable(
            "Only investment accounts are valued by hand.", code="not_investment_account"
        )
    return a


async def list_valuations(
    db: AsyncSession, user: users.User, account_id: uuid.UUID
) -> list[ValuationOut]:
    a = await _investment(db, user.id, account_id)
    rows = await db.scalars(
        sa.select(AccountValuation)
        .where(AccountValuation.account_id == a.id)
        .order_by(AccountValuation.as_of)
    )
    return [ValuationOut.model_validate(v) for v in rows.all()]


async def set_valuation(
    db: AsyncSession, user: users.User, account_id: uuid.UUID, as_of: date, value_paise: int
) -> ValuationOut:
    a = await _investment(db, user.id, account_id)
    _not_future(as_of, user)
    row = await db.scalar(
        sa.select(AccountValuation).where(
            AccountValuation.account_id == a.id, AccountValuation.as_of == as_of
        )
    )
    if row is None:
        row = AccountValuation(user_id=user.id, account_id=a.id, as_of=as_of, value_paise=0)
        db.add(row)
    before = row.value_paise
    row.value_paise = value_paise
    await db.flush()
    await _record(
        db,
        user.id,
        "valuation",
        row.id,
        ActivityAction.updated,
        {
            "account_id": [None, str(a.id)],
            "as_of": [None, as_of.isoformat()],
            "value_paise": [before, value_paise],
        },
    )
    return ValuationOut.model_validate(row)


async def delete_valuation(
    db: AsyncSession, user: users.User, account_id: uuid.UUID, as_of: date
) -> None:
    a = await _investment(db, user.id, account_id)
    row = await db.scalar(
        sa.select(AccountValuation).where(
            AccountValuation.account_id == a.id, AccountValuation.as_of == as_of
        )
    )
    if row is None:
        raise NotFound("Valuation not found.", code="valuation_not_found")
    await db.delete(row)
    await db.flush()
    await _record(db, user.id, "valuation", row.id, ActivityAction.deleted, None)


# --- categories and budgets ------------------------------------------------------------


async def _ensure_categories(db: AsyncSession, user_id: uuid.UUID) -> None:
    """Add the starter categories the first time a user with none looks."""
    if await db.scalar(
        sa.select(FinanceCategory.id).where(FinanceCategory.user_id == user_id).limit(1)
    ):
        return
    # Two first requests can race here (the finance page loads several at once); the unique
    # name index makes the second insert a no-op instead of a 500.
    await db.execute(
        pg_insert(FinanceCategory)
        .values(
            [{"user_id": user_id, "name": name, "kind": kind} for name, kind in STARTER_CATEGORIES]
        )
        .on_conflict_do_nothing()
    )


async def _budgets(db: AsyncSession, user_id: uuid.UUID) -> dict[uuid.UUID, int]:
    rows = await db.execute(
        sa.select(Budget.category_id, Budget.monthly_paise).where(Budget.user_id == user_id)
    )
    return {c: v for c, v in rows.all()}


async def _categories(
    db: AsyncSession, user_id: uuid.UUID, include_archived: bool = True
) -> list[CategoryOut]:
    await _ensure_categories(db, user_id)
    stmt = sa.select(FinanceCategory).where(FinanceCategory.user_id == user_id)
    if not include_archived:
        stmt = stmt.where(FinanceCategory.archived_at.is_(None))
    rows = await db.scalars(stmt.order_by(FinanceCategory.kind, FinanceCategory.created_at))
    budgets = await _budgets(db, user_id)
    out = []
    for c in rows.all():
        item = CategoryOut.model_validate(c)
        item.budget_paise = budgets.get(c.id)
        out.append(item)
    return out


async def list_categories(
    db: AsyncSession, user: users.User, *, include_archived: bool = False
) -> list[CategoryOut]:
    return await _categories(db, user.id, include_archived)


async def _category_out(db: AsyncSession, user_id: uuid.UUID, c: FinanceCategory) -> CategoryOut:
    item = CategoryOut.model_validate(c)
    item.budget_paise = (await _budgets(db, user_id)).get(c.id)
    return item


async def create_category(db: AsyncSession, user: users.User, data: CategoryCreate) -> CategoryOut:
    await _ensure_categories(db, user.id)
    await _unique_name(db, FinanceCategory, user.id, data.name, "category_name_taken", None)
    c = FinanceCategory(user_id=user.id, name=data.name.strip(), kind=data.kind)
    db.add(c)
    await db.flush()
    await _record(
        db,
        user.id,
        "finance_category",
        c.id,
        ActivityAction.created,
        activity.snapshot(c, ["name", "kind"]),
    )
    return await _category_out(db, user.id, c)


async def update_category(
    db: AsyncSession, user: users.User, category_id: uuid.UUID, patch: CategoryPatch
) -> CategoryOut:
    c = await _owned(db, FinanceCategory, user.id, category_id, "category")
    data = patch.model_dump(exclude_unset=True)
    if data.get("name"):
        data["name"] = data["name"].strip()
        await _unique_name(db, FinanceCategory, user.id, data["name"], "category_name_taken", c.id)
    elif "name" in data:
        data.pop("name")
    _archive(c, data)
    changes = activity.diff(c, data)
    for k, v in data.items():
        setattr(c, k, v)
    await db.flush()
    if changes:
        await _record(db, user.id, "finance_category", c.id, ActivityAction.updated, changes)
    return await _category_out(db, user.id, c)


async def delete_category(db: AsyncSession, user: users.User, category_id: uuid.UUID) -> None:
    c = await _owned(db, FinanceCategory, user.id, category_id, "category")
    if await db.scalar(sa.select(sa.exists().where(Transaction.category_id == c.id))):
        raise Conflict(
            "This category has transactions. Archive it instead.", code="category_in_use"
        )
    await db.delete(c)
    await db.flush()
    await _record(db, user.id, "finance_category", c.id, ActivityAction.deleted, None)


async def _category(
    db: AsyncSession, user_id: uuid.UUID, category_id: uuid.UUID | None, kind: CategoryKind
) -> FinanceCategory | None:
    if category_id is None:
        return None
    c = await _owned(db, FinanceCategory, user_id, category_id, "category")
    if c.kind != kind:
        raise Unprocessable(f"That is an {c.kind.value} category.", code="category_kind_mismatch")
    return c


async def set_budget(
    db: AsyncSession, user: users.User, category_id: uuid.UUID, monthly_paise: int | None
) -> CategoryOut:
    c = await _owned(db, FinanceCategory, user.id, category_id, "category")
    if c.kind != CategoryKind.expense:
        raise Unprocessable("Only expense categories have budgets.", code="not_expense_category")
    row = await db.scalar(
        sa.select(Budget).where(Budget.user_id == user.id, Budget.category_id == c.id)
    )
    before = row.monthly_paise if row else None
    if monthly_paise is None:
        await db.execute(
            sa.delete(Budget).where(Budget.user_id == user.id, Budget.category_id == c.id)
        )
    else:
        # An upsert, so two quick saves of the same budget can't both insert.
        stmt = pg_insert(Budget).values(
            user_id=user.id, category_id=c.id, monthly_paise=monthly_paise
        )
        await db.execute(
            stmt.on_conflict_do_update(
                constraint="uq_budgets_user_category",
                set_={"monthly_paise": stmt.excluded.monthly_paise, "updated_at": sa.func.now()},
            )
        )
    await db.flush()
    if before != monthly_paise:
        await _record(
            db,
            user.id,
            "budget",
            c.id,
            ActivityAction.updated,
            {"monthly_paise": [before, monthly_paise]},
        )
    return await _category_out(db, user.id, c)


# --- transactions ----------------------------------------------------------------------


async def _check_txn(
    db: AsyncSession,
    user: users.User,
    kind: TxnKind,
    account_id: uuid.UUID,
    to_account_id: uuid.UUID | None,
    category_id: uuid.UUID | None,
    day: date,
    *,
    allow_archived: bool = False,
) -> None:
    _not_future(day, user)
    if allow_archived:
        await _owned(db, Account, user.id, account_id, "account")
    else:
        await _live_account(db, user.id, account_id)
    if kind == TxnKind.transfer:
        if to_account_id is None:
            raise Unprocessable("A transfer needs a target account.", code="transfer_target")
        if to_account_id == account_id:
            raise Unprocessable("A transfer needs two accounts.", code="transfer_to_self")
        if allow_archived:
            await _owned(db, Account, user.id, to_account_id, "account")
        else:
            await _live_account(db, user.id, to_account_id)
        if category_id is not None:
            raise Unprocessable("A transfer has no category.", code="transfer_category")
    else:
        await _category(db, user.id, category_id, CategoryKind(kind.value))


async def create_transaction(
    db: AsyncSession,
    user: users.User,
    data: TxnCreate,
    recurring_id: uuid.UUID | None = None,
    actor: Actor = Actor.user,
) -> TxnOut:
    day = data.day or local_today(user.timezone)
    await _check_txn(
        db, user, data.kind, data.account_id, data.to_account_id, data.category_id, day
    )
    t = Transaction(
        user_id=user.id,
        account_id=data.account_id,
        kind=data.kind,
        amount_paise=data.amount_paise,
        day=day,
        category_id=data.category_id,
        note=(data.note or "").strip() or None,
        to_account_id=data.to_account_id,
        recurring_id=recurring_id,
    )
    db.add(t)
    await db.flush()
    await _record(
        db,
        user.id,
        "transaction",
        t.id,
        ActivityAction.created,
        activity.snapshot(t, ["kind", "amount_paise", "day", "account_id", "category_id"]),
        actor,
    )
    return TxnOut.model_validate(t)


async def update_transaction(
    db: AsyncSession, user: users.User, txn_id: uuid.UUID, patch: TxnPatch
) -> TxnOut:
    t = await _owned(db, Transaction, user.id, txn_id, "transaction")
    data = patch.model_dump(exclude_unset=True)
    for k in ("account_id", "amount_paise", "day"):
        if k in data and data[k] is None:
            data.pop(k)
    if "note" in data:
        data["note"] = (data["note"] or "").strip() or None
    merged = {
        "account_id": data.get("account_id", t.account_id),
        "to_account_id": data.get("to_account_id", t.to_account_id),
        "category_id": data.get("category_id", t.category_id),
        "day": data.get("day", t.day),
    }
    if t.kind != TxnKind.transfer and merged["to_account_id"] is not None:
        raise Unprocessable("Only a transfer has a target account.", code="transfer_target")
    # Editing old history on an archived account is fine; moving money into one isn't.
    moved = {"account_id", "to_account_id"} & {k for k in data if data[k] != getattr(t, k)}
    await _check_txn(
        db,
        user,
        t.kind,
        merged["account_id"],
        merged["to_account_id"],
        merged["category_id"],
        merged["day"],
        allow_archived=not moved,
    )
    changes = activity.diff(t, data)
    for k, v in data.items():
        setattr(t, k, v)
    await db.flush()
    if changes:
        await _record(db, user.id, "transaction", t.id, ActivityAction.updated, changes)
    return TxnOut.model_validate(t)


async def delete_transaction(db: AsyncSession, user: users.User, txn_id: uuid.UUID) -> None:
    t = await _owned(db, Transaction, user.id, txn_id, "transaction")
    snap = activity.snapshot(t, ["kind", "amount_paise", "day", "account_id"])
    await db.delete(t)
    await db.flush()
    await _record(db, user.id, "transaction", t.id, ActivityAction.deleted, snap)


def _txn_filter(
    user_id: uuid.UUID,
    *,
    date_from: date | None = None,
    date_to: date | None = None,
    account_id: uuid.UUID | None = None,
    category_id: uuid.UUID | None = None,
    kind: TxnKind | None = None,
    q: str | None = None,
) -> list[sa.ColumnElement[bool]]:
    where: list[sa.ColumnElement[bool]] = [Transaction.user_id == user_id]
    if date_from:
        where.append(Transaction.day >= date_from)
    if date_to:
        where.append(Transaction.day <= date_to)
    if account_id:
        where.append(
            sa.or_(Transaction.account_id == account_id, Transaction.to_account_id == account_id)
        )
    if category_id:
        where.append(Transaction.category_id == category_id)
    if kind:
        where.append(Transaction.kind == kind)
    if q and q.strip():
        escaped = q.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        where.append(Transaction.note.ilike(f"%{escaped}%", escape="\\"))
    return where


async def list_transactions(
    db: AsyncSession,
    user: users.User,
    *,
    limit: int = 50,
    cursor: str | None = None,
    **filters: Any,
) -> TxnPage:
    offset = int(decode_cursor(cursor).get("o", 0))
    rows = await db.scalars(
        sa.select(Transaction)
        .where(*_txn_filter(user.id, **filters))
        .order_by(Transaction.day.desc(), Transaction.created_at.desc(), Transaction.id.desc())
        .offset(offset)
        .limit(limit + 1)
    )
    items, next_cursor = offset_page(list(rows.all()), offset, limit)
    return TxnPage(items=[TxnOut.model_validate(t) for t in items], next_cursor=next_cursor)


def _csv_safe(value: str) -> str:
    """Spreadsheets run cells that start with these as formulas."""
    return "'" + value if value[:1] in ("=", "+", "-", "@", "\t", "\r") else value


async def export_csv(db: AsyncSession, user: users.User, **filters: Any) -> str:
    rows = await db.scalars(
        sa.select(Transaction)
        .where(*_txn_filter(user.id, **filters))
        .order_by(Transaction.day, Transaction.created_at)
    )
    accounts = {a.id: a.name for a in await _all_accounts(db, user.id)}
    categories = {c.id: c.name for c in await _categories(db, user.id)}
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["date", "kind", "amount_inr", "account", "to_account", "category", "note"])
    for t in rows.all():
        w.writerow(
            [
                t.day.isoformat(),
                t.kind.value,
                f"{t.amount_paise / 100:.2f}",
                _csv_safe(accounts.get(t.account_id, "")),
                _csv_safe(accounts.get(t.to_account_id, "") if t.to_account_id else ""),
                _csv_safe(categories.get(t.category_id, "") if t.category_id else ""),
                _csv_safe(t.note or ""),
            ]
        )
    await _record(
        db,
        user.id,
        "transaction_export",
        user.id,
        ActivityAction.created,
        {"filters": [None, {k: str(v) for k, v in filters.items() if v is not None}]},
    )
    return buf.getvalue()


# --- recurring payments ----------------------------------------------------------------


def _state(due: date, today_: date) -> str:
    if due < today_:
        return "overdue"
    if due == today_:
        return "due"
    if due <= today_ + timedelta(days=UPCOMING_DAYS):
        return "upcoming"
    return "later"


def _recurring_out(r: RecurringPayment, today_: date) -> RecurringOut:
    out = RecurringOut.model_validate(r)
    out.yearly_cost_paise = money.yearly_cost(r.amount_paise, r.cadence)
    out.state = _state(r.next_due, today_)  # type: ignore[assignment]
    return out


async def _all_recurring(
    db: AsyncSession, user_id: uuid.UUID, include_archived: bool = False
) -> list[RecurringPayment]:
    stmt = sa.select(RecurringPayment).where(RecurringPayment.user_id == user_id)
    if not include_archived:
        stmt = stmt.where(RecurringPayment.archived_at.is_(None))
    rows = await db.scalars(stmt.order_by(RecurringPayment.next_due, RecurringPayment.name))
    return list(rows.all())


async def list_recurring(
    db: AsyncSession, user: users.User, *, include_archived: bool = False
) -> list[RecurringOut]:
    today_ = local_today(user.timezone)
    return [_recurring_out(r, today_) for r in await _all_recurring(db, user.id, include_archived)]


async def create_recurring(
    db: AsyncSession, user: users.User, data: RecurringCreate
) -> RecurringOut:
    await _live_account(db, user.id, data.account_id)
    await _category(db, user.id, data.category_id, CategoryKind.expense)
    r = RecurringPayment(
        user_id=user.id,
        name=data.name.strip(),
        amount_paise=data.amount_paise,
        cadence=data.cadence,
        anchor_day=data.next_due,
        next_due=data.next_due,
        is_subscription=data.is_subscription,
        account_id=data.account_id,
        category_id=data.category_id,
    )
    db.add(r)
    await db.flush()
    await _record(
        db,
        user.id,
        "recurring_payment",
        r.id,
        ActivityAction.created,
        activity.snapshot(r, ["name", "amount_paise", "cadence", "next_due"]),
    )
    return _recurring_out(r, local_today(user.timezone))


async def update_recurring(
    db: AsyncSession, user: users.User, recurring_id: uuid.UUID, patch: RecurringPatch
) -> RecurringOut:
    r = await _owned(db, RecurringPayment, user.id, recurring_id, "recurring")
    data = patch.model_dump(exclude_unset=True)
    for k in ("name", "amount_paise", "cadence", "next_due", "is_subscription", "account_id"):
        if k in data and data[k] is None:
            data.pop(k)
    if "name" in data:
        data["name"] = data["name"].strip()
    if "account_id" in data and data["account_id"] != r.account_id:
        await _live_account(db, user.id, data["account_id"])
    if data.get("category_id"):
        await _category(db, user.id, data["category_id"], CategoryKind.expense)
    if "next_due" in data and data["next_due"] != r.next_due:
        data["anchor_day"] = data["next_due"]  # a new due day becomes the anchor
    _archive(r, data)
    changes = activity.diff(r, data)
    for k, v in data.items():
        setattr(r, k, v)
    await db.flush()
    if changes:
        await _record(db, user.id, "recurring_payment", r.id, ActivityAction.updated, changes)
    return _recurring_out(r, local_today(user.timezone))


async def delete_recurring(db: AsyncSession, user: users.User, recurring_id: uuid.UUID) -> None:
    """Recorded payments stay (their link is cleared)."""
    r = await _owned(db, RecurringPayment, user.id, recurring_id, "recurring")
    await db.delete(r)
    await db.flush()
    await _record(db, user.id, "recurring_payment", r.id, ActivityAction.deleted, None)


async def record_recurring(
    db: AsyncSession, user: users.User, recurring_id: uuid.UUID, data: RecordIn
) -> RecordOut:
    """The one-click Record: an expense for this payment, then the next due day."""
    r = await _owned(db, RecurringPayment, user.id, recurring_id, "recurring")
    if r.archived_at is not None:
        raise Unprocessable("That payment is archived.", code="recurring_archived")
    category = r.category_id
    if category is not None:
        c = await db.get(FinanceCategory, category)
        if c is None or c.archived_at is not None:
            category = None
    txn = await create_transaction(
        db,
        user,
        TxnCreate(
            account_id=data.account_id or r.account_id,
            kind=TxnKind.expense,
            amount_paise=data.amount_paise or r.amount_paise,
            day=data.day,
            category_id=category,
            note=r.name,
        ),
        recurring_id=r.id,
    )
    await _advance(db, user, r)
    return RecordOut(transaction=txn, recurring=_recurring_out(r, local_today(user.timezone)))


async def skip_recurring(
    db: AsyncSession, user: users.User, recurring_id: uuid.UUID
) -> RecurringOut:
    """Move to the next due day without recording a payment."""
    r = await _owned(db, RecurringPayment, user.id, recurring_id, "recurring")
    await _advance(db, user, r)
    return _recurring_out(r, local_today(user.timezone))


async def _advance(db: AsyncSession, user: users.User, r: RecurringPayment) -> None:
    before = r.next_due
    r.next_due = money.next_due(r.next_due, r.cadence, r.anchor_day)
    await db.flush()
    await _record(
        db,
        user.id,
        "recurring_payment",
        r.id,
        ActivityAction.updated,
        {"next_due": [before.isoformat(), r.next_due.isoformat()]},
    )


# --- monthly totals --------------------------------------------------------------------


async def _month_totals(
    db: AsyncSession, user_id: uuid.UUID, first: date, last: date
) -> list[MonthTotals]:
    """Income and expense per calendar month in [first's month, last]."""
    month = sa.func.date_trunc("month", Transaction.day).cast(sa.Date)
    rows = await db.execute(
        sa.select(month, Transaction.kind, sa.func.sum(Transaction.amount_paise))
        .where(
            Transaction.user_id == user_id,
            Transaction.day >= money.month_start(first),
            Transaction.day <= last,
            Transaction.kind != TxnKind.transfer,
        )
        .group_by(month, Transaction.kind)
    )
    totals: dict[date, MonthTotals] = {}
    m = money.month_start(first)
    while m <= last:
        totals[m] = MonthTotals(month=m)
        m = money.add_months(m, 1)
    for mon, kind, amount in rows.all():
        point = totals.get(mon)
        if point is None:
            continue
        if kind == TxnKind.income:
            point.income_paise = int(amount)
        else:
            point.expense_paise = int(amount)
    for p in totals.values():
        p.savings_paise = p.income_paise - p.expense_paise
    return list(totals.values())


async def _spent_by_category(
    db: AsyncSession, user_id: uuid.UUID, first: date, last: date
) -> dict[uuid.UUID | None, int]:
    rows = await db.execute(
        sa.select(Transaction.category_id, sa.func.sum(Transaction.amount_paise))
        .where(
            Transaction.user_id == user_id,
            Transaction.kind == TxnKind.expense,
            Transaction.day >= first,
            Transaction.day <= last,
        )
        .group_by(Transaction.category_id)
    )
    return {c: int(v) for c, v in rows.all()}


async def period_totals(
    db: AsyncSession, user: users.User, first: date, last: date
) -> tuple[int, int, list[CategorySpend]]:
    """Income, spending and spending by category over the local days [first, last]
    (weekly and monthly reviews). Transfers are neither."""
    rows = await db.execute(
        sa.select(Transaction.kind, sa.func.sum(Transaction.amount_paise))
        .where(
            Transaction.user_id == user.id,
            Transaction.day >= first,
            Transaction.day <= last,
            Transaction.kind != TxnKind.transfer,
        )
        .group_by(Transaction.kind)
    )
    totals = {kind: int(v) for kind, v in rows.all()}
    spent = await _spent_by_category(db, user.id, first, last)
    names = {c.id: c.name for c in await _categories(db, user.id)}
    return (
        totals.get(TxnKind.income, 0),
        totals.get(TxnKind.expense, 0),
        _category_spend(spent, names),
    )


def _category_spend(
    spent: dict[uuid.UUID | None, int], names: dict[uuid.UUID, str]
) -> list[CategorySpend]:
    items = [
        CategorySpend(
            category_id=c,
            name=names.get(c, "Uncategorised") if c else "Uncategorised",
            spent_paise=v,
        )
        for c, v in spent.items()
        if v > 0
    ]
    return sorted(items, key=lambda i: -i.spent_paise)


async def _saving_rate(db: AsyncSession, user_id: uuid.UUID, today_: date) -> int:
    """Average net saving over the last 3 full months that have any income or expense."""
    this_month = money.month_start(today_)
    first = money.add_months(this_month, -SAVING_RATE_MONTHS)
    months = await _month_totals(db, user_id, first, this_month - timedelta(days=1))
    return money.saving_rate(
        [(m.income_paise, m.expense_paise) for m in months if m.income_paise or m.expense_paise]
    )


# --- savings goals ---------------------------------------------------------------------


def _savings_out(
    s: SavingsGoal,
    balances: dict[uuid.UUID, AccountOut],
    goal_refs: dict[uuid.UUID, Any],
    today_: date,
    rate: int,
) -> SavingsOut:
    out = SavingsOut.model_validate(s)
    acc = balances.get(s.account_id)
    out.balance_paise = acc.balance_paise if acc else 0
    f = money.savings_forecast(out.balance_paise, s.target_paise, s.target_date, today_, rate)
    out.progress = round(f.progress, 4)
    out.remaining_paise = f.remaining_paise
    out.monthly_needed_paise = f.monthly_needed_paise
    out.eta = f.eta
    out.goal = goal_refs.get(s.goal_id) if s.goal_id else None
    if s.goal_id and out.goal is None:
        out.goal_id = None
    if s.archived_at is None:
        h = compute_health(f.progress, s.start_date, s.target_date, today_, GoalStatus.active)
        out.health = h.status if h else None
    return out


async def _all_savings(
    db: AsyncSession, user_id: uuid.UUID, include_archived: bool = False
) -> list[SavingsGoal]:
    stmt = sa.select(SavingsGoal).where(SavingsGoal.user_id == user_id)
    if not include_archived:
        stmt = stmt.where(SavingsGoal.archived_at.is_(None))
    rows = await db.scalars(stmt.order_by(SavingsGoal.created_at))
    return list(rows.all())


async def _savings_list(
    db: AsyncSession, user: users.User, rows: list[SavingsGoal], rate: int | None = None
) -> list[SavingsOut]:
    today_ = local_today(user.timezone)
    balances = await _balances(db, user.id)
    refs = await goals.refs(db, user.id, {s.goal_id for s in rows if s.goal_id})
    if rate is None:
        rate = await _saving_rate(db, user.id, today_)
    return [_savings_out(s, balances, refs, today_, rate) for s in rows]


async def list_savings(
    db: AsyncSession, user: users.User, *, include_archived: bool = False
) -> list[SavingsOut]:
    return await _savings_list(db, user, await _all_savings(db, user.id, include_archived))


async def _savings_one(db: AsyncSession, user: users.User, s: SavingsGoal) -> SavingsOut:
    return (await _savings_list(db, user, [s]))[0]


async def create_savings(db: AsyncSession, user: users.User, data: SavingsCreate) -> SavingsOut:
    await _live_account(db, user.id, data.account_id)
    if data.goal_id:
        await goals.get_goal(db, user.id, data.goal_id)
    today_ = local_today(user.timezone)
    if data.target_date is not None and data.target_date < today_:
        raise Unprocessable("The target date has passed.", code="target_in_past")
    s = SavingsGoal(
        user_id=user.id,
        name=data.name.strip(),
        target_paise=data.target_paise,
        start_date=today_,
        target_date=data.target_date,
        account_id=data.account_id,
        goal_id=data.goal_id,
    )
    db.add(s)
    await db.flush()
    await _record(
        db,
        user.id,
        "savings_goal",
        s.id,
        ActivityAction.created,
        activity.snapshot(s, ["name", "target_paise", "target_date", "account_id"]),
    )
    return await _savings_one(db, user, s)


async def update_savings(
    db: AsyncSession, user: users.User, savings_id: uuid.UUID, patch: SavingsPatch
) -> SavingsOut:
    s = await _owned(db, SavingsGoal, user.id, savings_id, "savings")
    data = patch.model_dump(exclude_unset=True)
    for k in ("name", "target_paise", "account_id"):
        if k in data and data[k] is None:
            data.pop(k)
    if "name" in data:
        data["name"] = data["name"].strip()
    if "account_id" in data and data["account_id"] != s.account_id:
        await _live_account(db, user.id, data["account_id"])
    if data.get("goal_id"):
        await goals.get_goal(db, user.id, data["goal_id"])
    if data.get("target_date") is not None and data["target_date"] < s.start_date:
        raise Unprocessable("The target date is before the start.", code="target_in_past")
    _archive(s, data)
    changes = activity.diff(s, data)
    for k, v in data.items():
        setattr(s, k, v)
    await db.flush()
    if changes:
        await _record(db, user.id, "savings_goal", s.id, ActivityAction.updated, changes)
    return await _savings_one(db, user, s)


async def delete_savings(db: AsyncSession, user: users.User, savings_id: uuid.UUID) -> None:
    s = await _owned(db, SavingsGoal, user.id, savings_id, "savings")
    await db.delete(s)
    await db.flush()
    await _record(db, user.id, "savings_goal", s.id, ActivityAction.deleted, None)


# --- overview --------------------------------------------------------------------------


async def _last_used(db: AsyncSession, user_id: uuid.UUID) -> LastUsed:
    out = LastUsed()
    for kind in (TxnKind.expense, TxnKind.income):
        row = (
            await db.execute(
                sa.select(Transaction.account_id, Transaction.category_id)
                .where(Transaction.user_id == user_id, Transaction.kind == kind)
                .order_by(Transaction.created_at.desc())
                .limit(1)
            )
        ).first()
        if row is not None:
            setattr(out, f"{kind.value}_account_id", row[0])
            setattr(out, f"{kind.value}_category_id", row[1])
    return out


def _budget_lines(
    categories: Iterable[CategoryOut], spent: dict[uuid.UUID | None, int]
) -> list[BudgetLine]:
    lines = []
    for c in categories:
        if c.budget_paise is None or c.kind != CategoryKind.expense:
            continue
        used = spent.get(c.id, 0)
        lines.append(
            BudgetLine(
                category=c,
                budget_paise=c.budget_paise,
                spent_paise=used,
                left_paise=c.budget_paise - used,
            )
        )
    return sorted(lines, key=lambda b: -(b.spent_paise / b.budget_paise))


async def summary(db: AsyncSession, user: users.User) -> FinanceSummary:
    today_ = local_today(user.timezone)
    first = money.month_start(today_)
    accounts = await list_accounts(db, user)
    categories = await _categories(db, user.id)
    spent = await _spent_by_category(db, user.id, first, today_)
    rate = await _saving_rate(db, user.id, today_)
    budgets = _budget_lines(
        [c for c in categories if c.archived_at is None or c.budget_paise], spent
    )
    return FinanceSummary(
        date=today_,
        month=(await _month_totals(db, user.id, first, today_))[0],
        net_worth_paise=sum(a.balance_paise for a in accounts),
        accounts=accounts,
        budgets=budgets,
        budget_total_paise=sum(b.budget_paise for b in budgets),
        spent_by_category=_category_spend(spent, {c.id: c.name for c in categories}),
        due=[r for r in await list_recurring(db, user) if r.state != "later"],
        savings=await _savings_list(db, user, await _all_savings(db, user.id), rate),
        last_used=await _last_used(db, user.id),
        monthly_saving_rate_paise=rate,
    )


async def today(db: AsyncSession, user: users.User) -> FinanceToday:
    """The dashboard's "Spending this month" widget."""
    today_ = local_today(user.timezone)
    first = money.month_start(today_)
    totals = (await _month_totals(db, user.id, first, today_))[0]
    categories = await _categories(db, user.id)
    spent = await _spent_by_category(db, user.id, first, today_)
    return FinanceToday(
        date=today_,
        spent_paise=totals.expense_paise,
        income_paise=totals.income_paise,
        budget_total_paise=sum(c.budget_paise or 0 for c in categories),
        top_categories=_category_spend(spent, {c.id: c.name for c in categories})[:3],
        due=[r for r in await list_recurring(db, user) if r.state in ("overdue", "due")],
    )


async def insights(db: AsyncSession, user: users.User, months: int = 12) -> FinanceInsights:
    months = min(max(months, 1), MAX_INSIGHT_MONTHS)
    today_ = local_today(user.timezone)
    this_month = money.month_start(today_)
    first = money.add_months(this_month, -(months - 1))
    categories = await _categories(db, user.id)
    spent = await _spent_by_category(db, user.id, first, today_)

    last_month = money.add_months(this_month, -1)
    rows = await db.execute(
        sa.select(Transaction.day, sa.func.sum(Transaction.amount_paise))
        .where(
            Transaction.user_id == user.id,
            Transaction.kind == TxnKind.expense,
            Transaction.day >= last_month,
            Transaction.day <= today_,
        )
        .group_by(Transaction.day)
    )
    by_day = {d: int(v) for d, v in rows.all()}
    last_len = money.month_end(last_month).day
    pattern = []
    this_acc = last_acc = 0
    for day in range(1, 32):
        point = PatternPoint(day=day)
        if day <= last_len:
            last_acc += by_day.get(last_month.replace(day=day), 0)
            point.last_month_paise = last_acc
        if day <= today_.day:
            this_acc += by_day.get(this_month.replace(day=day), 0)
            point.this_month_paise = this_acc
        if point.last_month_paise is None and point.this_month_paise is None:
            break
        pattern.append(point)

    recurring = await _all_recurring(db, user.id)
    return FinanceInsights(
        months=await _month_totals(db, user.id, first, today_),
        by_category=_category_spend(spent, {c.id: c.name for c in categories}),
        pattern=pattern,
        subscriptions_yearly_paise=sum(
            money.yearly_cost(r.amount_paise, r.cadence) for r in recurring if r.is_subscription
        ),
        recurring_yearly_paise=sum(money.yearly_cost(r.amount_paise, r.cadence) for r in recurring),
    )


# --- purchase check --------------------------------------------------------------------


async def purchase_check(db: AsyncSession, user: users.User, data: PurchaseIn) -> PurchaseOut:
    """Pure: reads the books, writes nothing."""
    today_ = local_today(user.timezone)
    if data.account_id:
        await _owned(db, Account, user.id, data.account_id, "account")
    balances = await _balances(db, user.id)
    liquid = sum(
        a.balance_paise for a in balances.values() if a.kind in LIQUID and a.archived_at is None
    )
    horizon = today_ + timedelta(days=COMMITMENT_DAYS)
    commitments = sum(
        r.amount_paise * len(money.dues_between(r.next_due, r.cadence, r.anchor_day, horizon))
        for r in await _all_recurring(db, user.id)
    )
    budget_room = None
    if data.category_id:
        c = await _category(db, user.id, data.category_id, CategoryKind.expense)
        assert c is not None
        budget = (await _budgets(db, user.id)).get(c.id)
        if budget is not None:
            spent = await _spent_by_category(db, user.id, money.month_start(today_), today_)
            budget_room = budget - spent.get(c.id, 0)
    rate = await _saving_rate(db, user.id, today_)
    result = money.purchase_check(
        data.price_paise,
        liquid=liquid,
        commitments=commitments,
        budget_room=budget_room,
        monthly_rate=rate,
        usefulness=data.usefulness,
        priority=data.priority,
    )
    savings = await _all_savings(db, user.id)
    impacts = money.goal_impacts(
        data.price_paise,
        [
            money.GoalState(
                s.name,
                balances[s.account_id].balance_paise if s.account_id in balances else 0,
                s.target_paise,
                data.account_id is None or data.account_id == s.account_id,
            )
            for s in savings
        ],
        rate,
    )
    return PurchaseOut(
        verdict=result.verdict,
        reasons=result.reasons,
        liquid_paise=liquid,
        commitments_paise=commitments,
        free_cash_paise=result.free_cash_paise,
        free_after_paise=result.free_after_paise,
        budget_room_paise=result.budget_room_paise,
        months_of_saving=result.months_of_saving,
        monthly_saving_rate_paise=rate,
        goals=[
            GoalImpactOut(
                savings_id=s.id,
                name=i.name,
                affected=i.affected,
                progress_before=round(i.progress_before, 4),
                progress_after=round(i.progress_after, 4),
                delay_days=i.delay_days,
            )
            for s, i in zip(savings, impacts, strict=True)
        ],
    )


# --- hooks -----------------------------------------------------------------------------


async def _savings_by_goal(
    db: AsyncSession, user_id: uuid.UUID, tz_name: str, today_: date
) -> dict[uuid.UUID, tuple[float, HealthStatus | None]]:
    rows = [s for s in await _all_savings(db, user_id) if s.goal_id]
    if not rows:
        return {}
    balances = await _balances(db, user_id)
    out: dict[uuid.UUID, tuple[float, HealthStatus | None]] = {}
    for s in rows:
        assert s.goal_id is not None
        bal = balances[s.account_id].balance_paise if s.account_id in balances else 0
        progress = max(0.0, min(1.0, bal / s.target_paise))
        h = compute_health(progress, s.start_date, s.target_date, today_, GoalStatus.active)
        status = h.status if h else None
        if s.goal_id in out:
            p0, h0 = out[s.goal_id]
            out[s.goal_id] = (min(p0, progress), worse_health(h0, status))
        else:
            out[s.goal_id] = (progress, status)
    return out


async def _on_goal_deleted(db: AsyncSession, user_id: uuid.UUID, goal_id: uuid.UUID) -> None:
    await db.execute(
        sa.update(SavingsGoal)
        .where(SavingsGoal.user_id == user_id, SavingsGoal.goal_id == goal_id)
        .values(goal_id=None)
    )


def register_hooks() -> None:
    goals.stats_hooks.savings_by_goal = _savings_by_goal
    goals.add_listener(goals.goal_deleted_listeners, _on_goal_deleted)


async def daily_spend(
    db: AsyncSession, user_id: uuid.UUID, first: date, last: date
) -> dict[date, int]:
    """Expenses in paise per day (P6.5)."""
    rows = await db.execute(
        sa.select(Transaction.day, sa.func.sum(Transaction.amount_paise))
        .where(
            Transaction.user_id == user_id,
            Transaction.kind == TxnKind.expense,
            Transaction.day >= first,
            Transaction.day <= last,
        )
        .group_by(Transaction.day)
    )
    return {d: int(v or 0) for d, v in rows.all()}
