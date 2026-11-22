"""Personal finance (P4.4). INR only, stored as integer paise (Phase 4 decision 3).

Balances, monthly totals, budget use and savings progress are computed from transactions
and never stored. A transaction is only ever created by an explicit user action: recurring
payments show as due and are recorded with one click, never automatically (SPEC §12)."""

import uuid
from datetime import date, datetime
from enum import StrEnum

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.shared.models import IdMixin, TimestampMixin, UserOwnedMixin, str_enum


class AccountKind(StrEnum):
    bank = "bank"
    cash = "cash"
    card = "card"  # a credit card: spending makes the balance negative (owed)
    wallet = "wallet"
    investment = "investment"  # valued by hand (account_valuations)


class TxnKind(StrEnum):
    income = "income"
    expense = "expense"
    transfer = "transfer"


class CategoryKind(StrEnum):
    income = "income"
    expense = "expense"


class Cadence(StrEnum):
    weekly = "weekly"
    monthly = "monthly"
    yearly = "yearly"


class Account(IdMixin, UserOwnedMixin, TimestampMixin, Base):
    __tablename__ = "accounts"
    __table_args__ = (
        sa.Index("uq_accounts_user_lower_name", "user_id", sa.text("lower(name)"), unique=True),
    )

    name: Mapped[str] = mapped_column(sa.Text, nullable=False)
    kind: Mapped[AccountKind] = mapped_column(str_enum(AccountKind, "account_kind"), nullable=False)
    # May be negative (a card that already owes money).
    opening_balance_paise: Mapped[int] = mapped_column(
        sa.BigInteger, nullable=False, server_default="0"
    )
    position: Mapped[int] = mapped_column(sa.Integer, nullable=False, server_default="0")
    archived_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))


class FinanceCategory(IdMixin, UserOwnedMixin, TimestampMixin, Base):
    """Income or expense categories. A starter set is added the first time they are read."""

    __tablename__ = "finance_categories"
    __table_args__ = (
        sa.Index(
            "uq_finance_categories_user_lower_name", "user_id", sa.text("lower(name)"), unique=True
        ),
    )

    name: Mapped[str] = mapped_column(sa.Text, nullable=False)
    kind: Mapped[CategoryKind] = mapped_column(
        str_enum(CategoryKind, "category_kind"), nullable=False
    )
    archived_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))


class RecurringPayment(IdMixin, UserOwnedMixin, TimestampMixin, Base):
    """Rent, bills and subscriptions. Shown as due; recorded only by the user."""

    __tablename__ = "recurring_payments"
    __table_args__ = (sa.CheckConstraint("amount_paise > 0", name="amount_positive"),)

    name: Mapped[str] = mapped_column(sa.Text, nullable=False)
    amount_paise: Mapped[int] = mapped_column(sa.BigInteger, nullable=False)
    cadence: Mapped[Cadence] = mapped_column(str_enum(Cadence, "cadence"), nullable=False)
    # The first due day; monthly and yearly payments keep its day of the month.
    anchor_day: Mapped[date] = mapped_column(sa.Date, nullable=False)
    next_due: Mapped[date] = mapped_column(sa.Date, nullable=False)
    is_subscription: Mapped[bool] = mapped_column(
        sa.Boolean, nullable=False, server_default=sa.false()
    )
    account_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), sa.ForeignKey("accounts.id", ondelete="RESTRICT"), nullable=False
    )
    category_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), sa.ForeignKey("finance_categories.id", ondelete="SET NULL")
    )
    archived_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))


class Transaction(IdMixin, UserOwnedMixin, TimestampMixin, Base):
    __tablename__ = "transactions"
    __table_args__ = (
        sa.CheckConstraint("amount_paise > 0", name="amount_positive"),
        sa.CheckConstraint(
            "(kind = 'transfer') = (to_account_id IS NOT NULL)", name="transfer_has_target"
        ),
        sa.CheckConstraint(
            "kind <> 'transfer' OR category_id IS NULL", name="transfer_has_no_category"
        ),
        sa.CheckConstraint(
            "to_account_id IS NULL OR to_account_id <> account_id", name="transfer_not_to_self"
        ),
        sa.Index("ix_transactions_user_day", "user_id", "day"),
    )

    # RESTRICT: an account or category with history is archived, never deleted.
    account_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        sa.ForeignKey("accounts.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    day: Mapped[date] = mapped_column(sa.Date, nullable=False)
    kind: Mapped[TxnKind] = mapped_column(str_enum(TxnKind, "txn_kind"), nullable=False)
    amount_paise: Mapped[int] = mapped_column(sa.BigInteger, nullable=False)
    category_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), sa.ForeignKey("finance_categories.id", ondelete="RESTRICT")
    )
    note: Mapped[str | None] = mapped_column(sa.Text)
    to_account_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        sa.ForeignKey("accounts.id", ondelete="RESTRICT"),
        index=True,
    )
    recurring_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), sa.ForeignKey("recurring_payments.id", ondelete="SET NULL")
    )


class Budget(IdMixin, UserOwnedMixin, TimestampMixin, Base):
    """A monthly amount for one expense category, the same every month."""

    __tablename__ = "budgets"
    __table_args__ = (
        sa.UniqueConstraint("user_id", "category_id", name="uq_budgets_user_category"),
        sa.CheckConstraint("monthly_paise > 0", name="monthly_positive"),
    )

    category_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        sa.ForeignKey("finance_categories.id", ondelete="CASCADE"),
        nullable=False,
    )
    monthly_paise: Mapped[int] = mapped_column(sa.BigInteger, nullable=False)


class SavingsGoal(IdMixin, UserOwnedMixin, TimestampMixin, Base):
    """Progress is the linked account's balance against the target."""

    __tablename__ = "savings_goals"
    __table_args__ = (
        sa.CheckConstraint("target_paise > 0", name="target_positive"),
        sa.CheckConstraint(
            "target_date IS NULL OR target_date >= start_date", name="target_after_start"
        ),
    )

    name: Mapped[str] = mapped_column(sa.Text, nullable=False)
    target_paise: Mapped[int] = mapped_column(sa.BigInteger, nullable=False)
    start_date: Mapped[date] = mapped_column(sa.Date, nullable=False)
    target_date: Mapped[date | None] = mapped_column(sa.Date)
    account_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), sa.ForeignKey("accounts.id", ondelete="RESTRICT"), nullable=False
    )
    # Feeds this goal's health (goals.stats_hooks.savings_by_goal).
    goal_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), sa.ForeignKey("goals.id", ondelete="SET NULL")
    )
    archived_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))


class AccountValuation(IdMixin, UserOwnedMixin, TimestampMixin, Base):
    """What an investment account was worth on a day, typed in by hand."""

    __tablename__ = "account_valuations"
    __table_args__ = (
        sa.UniqueConstraint("account_id", "as_of", name="uq_account_valuations_account_as_of"),
        sa.CheckConstraint("value_paise >= 0", name="value_nonneg"),
    )

    account_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), sa.ForeignKey("accounts.id", ondelete="CASCADE"), nullable=False
    )
    as_of: Mapped[date] = mapped_column(sa.Date, nullable=False)
    value_paise: Mapped[int] = mapped_column(sa.BigInteger, nullable=False)
