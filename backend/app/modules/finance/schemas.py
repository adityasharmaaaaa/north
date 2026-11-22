import uuid
from datetime import date, datetime
from typing import Annotated, Literal, Self

from pydantic import Field, model_validator

from app.modules.finance.models import AccountKind, Cadence, CategoryKind, TxnKind
from app.modules.goals.schemas import GoalRef
from app.shared.schemas import Schema

# 10 crore rupees, in paise: a sanity cap on any single amount.
MAX_PAISE = 10_000_000_00 * 100
PositivePaise = Annotated[int, Field(gt=0, le=MAX_PAISE)]

# --- accounts --------------------------------------------------------------------------


class AccountCreate(Schema):
    name: str = Field(min_length=1, max_length=80)
    kind: AccountKind = AccountKind.bank
    opening_balance_paise: int = Field(default=0, ge=-MAX_PAISE, le=MAX_PAISE)


class AccountPatch(Schema):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    kind: AccountKind | None = None
    opening_balance_paise: int | None = Field(default=None, ge=-MAX_PAISE, le=MAX_PAISE)
    position: int | None = Field(default=None, ge=0, le=10_000)
    archived: bool | None = None


class ValuationOut(Schema):
    as_of: date
    value_paise: int


class AccountOut(Schema):
    id: uuid.UUID
    name: str
    kind: AccountKind
    opening_balance_paise: int
    position: int
    archived_at: datetime | None
    # Opening balance plus every transaction (the money put in, for an investment).
    ledger_paise: int = 0
    # What it holds now: the ledger, or for an investment its latest valuation plus money
    # moved after it.
    balance_paise: int = 0
    latest_valuation: ValuationOut | None = None
    transaction_count: int = 0


class ValuationSet(Schema):
    value_paise: int = Field(ge=0, le=MAX_PAISE)


# --- categories and budgets ------------------------------------------------------------


class CategoryCreate(Schema):
    name: str = Field(min_length=1, max_length=60)
    kind: CategoryKind = CategoryKind.expense


class CategoryPatch(Schema):
    name: str | None = Field(default=None, min_length=1, max_length=60)
    archived: bool | None = None


class CategoryOut(Schema):
    id: uuid.UUID
    name: str
    kind: CategoryKind
    archived_at: datetime | None
    budget_paise: int | None = None


class BudgetSet(Schema):
    """Absolute monthly amount; null removes the budget."""

    monthly_paise: int | None = Field(default=None, gt=0, le=MAX_PAISE)


class BudgetLine(Schema):
    category: CategoryOut
    budget_paise: int
    spent_paise: int = 0
    # budget - spent; negative when over.
    left_paise: int = 0


# --- transactions ----------------------------------------------------------------------


class TxnCreate(Schema):
    account_id: uuid.UUID
    kind: TxnKind = TxnKind.expense
    amount_paise: PositivePaise
    day: date | None = None  # defaults to today in the user's timezone
    category_id: uuid.UUID | None = None
    note: str | None = Field(default=None, max_length=500)
    to_account_id: uuid.UUID | None = None

    @model_validator(mode="after")
    def _shape(self) -> Self:
        if self.kind == TxnKind.transfer:
            if self.to_account_id is None:
                raise ValueError("a transfer needs to_account_id")
            if self.category_id is not None:
                raise ValueError("a transfer has no category")
        elif self.to_account_id is not None:
            raise ValueError("only a transfer has to_account_id")
        return self


class TxnPatch(Schema):
    account_id: uuid.UUID | None = None
    amount_paise: int | None = Field(default=None, gt=0, le=MAX_PAISE)
    day: date | None = None
    category_id: uuid.UUID | None = None
    note: str | None = Field(default=None, max_length=500)
    to_account_id: uuid.UUID | None = None


class TxnOut(Schema):
    id: uuid.UUID
    account_id: uuid.UUID
    kind: TxnKind
    amount_paise: int
    day: date
    category_id: uuid.UUID | None
    note: str | None
    to_account_id: uuid.UUID | None
    recurring_id: uuid.UUID | None
    created_at: datetime


class TxnPage(Schema):
    items: list[TxnOut]
    next_cursor: str | None = None


# --- recurring payments ----------------------------------------------------------------


class RecurringCreate(Schema):
    name: str = Field(min_length=1, max_length=80)
    amount_paise: PositivePaise
    cadence: Cadence = Cadence.monthly
    next_due: date
    is_subscription: bool = False
    account_id: uuid.UUID
    category_id: uuid.UUID | None = None


class RecurringPatch(Schema):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    amount_paise: int | None = Field(default=None, gt=0, le=MAX_PAISE)
    cadence: Cadence | None = None
    next_due: date | None = None
    is_subscription: bool | None = None
    account_id: uuid.UUID | None = None
    category_id: uuid.UUID | None = None
    archived: bool | None = None


DueState = Literal["overdue", "due", "upcoming", "later"]


class RecurringOut(Schema):
    id: uuid.UUID
    name: str
    amount_paise: int
    cadence: Cadence
    next_due: date
    is_subscription: bool
    account_id: uuid.UUID
    category_id: uuid.UUID | None
    archived_at: datetime | None
    yearly_cost_paise: int = 0
    # overdue: before today; due: today; upcoming: within the next 7 days.
    state: DueState = "later"


class RecordIn(Schema):
    """Record one payment. Each field defaults to the recurring payment's own."""

    day: date | None = None
    amount_paise: int | None = Field(default=None, gt=0, le=MAX_PAISE)
    account_id: uuid.UUID | None = None


class RecordOut(Schema):
    transaction: TxnOut
    recurring: RecurringOut


# --- savings goals ---------------------------------------------------------------------


class SavingsCreate(Schema):
    name: str = Field(min_length=1, max_length=80)
    target_paise: PositivePaise
    target_date: date | None = None
    account_id: uuid.UUID
    goal_id: uuid.UUID | None = None


class SavingsPatch(Schema):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    target_paise: int | None = Field(default=None, gt=0, le=MAX_PAISE)
    target_date: date | None = None
    account_id: uuid.UUID | None = None
    goal_id: uuid.UUID | None = None
    archived: bool | None = None


class SavingsOut(Schema):
    id: uuid.UUID
    name: str
    target_paise: int
    start_date: date
    target_date: date | None
    account_id: uuid.UUID
    goal_id: uuid.UUID | None
    goal: GoalRef | None = None
    archived_at: datetime | None
    balance_paise: int = 0
    progress: float = 0
    remaining_paise: int = 0
    monthly_needed_paise: int | None = None
    eta: date | None = None
    health: Literal["on_track", "at_risk", "off_track"] | None = None


# --- overview and insights -------------------------------------------------------------


class MonthTotals(Schema):
    month: date  # first day of the month
    income_paise: int = 0
    expense_paise: int = 0
    # income - expense (transfers move money, they don't earn or spend it).
    savings_paise: int = 0


class CategorySpend(Schema):
    category_id: uuid.UUID | None
    name: str
    spent_paise: int


class LastUsed(Schema):
    """The account and category of the latest income and expense, for the quick-add form."""

    expense_account_id: uuid.UUID | None = None
    expense_category_id: uuid.UUID | None = None
    income_account_id: uuid.UUID | None = None
    income_category_id: uuid.UUID | None = None


class FinanceSummary(Schema):
    date: date
    month: MonthTotals
    net_worth_paise: int = 0
    accounts: list[AccountOut] = []
    budgets: list[BudgetLine] = []
    budget_total_paise: int = 0
    spent_by_category: list[CategorySpend] = []
    # Recurring payments that are overdue, due today or due within 7 days.
    due: list[RecurringOut] = []
    savings: list[SavingsOut] = []
    last_used: LastUsed
    # Average net saving per month over the last 3 full months.
    monthly_saving_rate_paise: int = 0


class PatternPoint(Schema):
    day: int  # day of the month
    this_month_paise: int | None = None  # cumulative spend; None after today
    last_month_paise: int | None = None  # cumulative spend; None past its month's length


class FinanceInsights(Schema):
    months: list[MonthTotals]
    # Spending per category over the whole window, largest first.
    by_category: list[CategorySpend]
    # Cumulative spending through this month against last month.
    pattern: list[PatternPoint]
    subscriptions_yearly_paise: int = 0
    recurring_yearly_paise: int = 0


class FinanceToday(Schema):
    """The dashboard's "Spending this month" widget."""

    date: date
    spent_paise: int = 0
    income_paise: int = 0
    budget_total_paise: int = 0
    top_categories: list[CategorySpend] = []
    due: list[RecurringOut] = []


# --- purchase check --------------------------------------------------------------------


class PurchaseIn(Schema):
    price_paise: PositivePaise
    # Paid from this account (else from savings in general).
    account_id: uuid.UUID | None = None
    category_id: uuid.UUID | None = None
    usefulness: int = Field(default=3, ge=1, le=5)
    priority: Literal["low", "medium", "high"] = "medium"


class GoalImpactOut(Schema):
    savings_id: uuid.UUID
    name: str
    affected: bool
    progress_before: float
    progress_after: float
    delay_days: int | None


class PurchaseOut(Schema):
    verdict: Literal["go", "think", "wait"]
    reasons: list[str]
    liquid_paise: int
    # Recurring payments due in the next 30 days.
    commitments_paise: int
    free_cash_paise: int
    free_after_paise: int
    budget_room_paise: int | None
    months_of_saving: float | None
    monthly_saving_rate_paise: int
    goals: list[GoalImpactOut]
