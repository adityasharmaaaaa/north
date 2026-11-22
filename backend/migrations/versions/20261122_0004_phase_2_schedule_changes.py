"""phase 2: schedule changes (move items on proposals)

Revision ID: 0004
Revises: 0003
Create Date: 2026-11-22
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLE = "schedule_proposal_items"


def upgrade() -> None:
    op.add_column(TABLE, sa.Column("from_start_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column(TABLE, sa.Column("from_end_at", sa.DateTime(timezone=True), nullable=True))
    # The action enum is a CHECK constraint (native_enum=False): widen it for `move`.
    op.drop_constraint(
        op.f("ck_schedule_proposal_items_proposal_item_action"), TABLE, type_="check"
    )
    op.create_check_constraint(
        op.f("ck_schedule_proposal_items_proposal_item_action"),
        TABLE,
        "action IN ('create', 'mark_missed', 'move')",
    )
    op.create_check_constraint(
        op.f("ck_schedule_proposal_items_move_has_slot"),
        TABLE,
        "action <> 'move' OR (session_id IS NOT NULL AND start_at IS NOT NULL"
        " AND end_at > start_at AND from_start_at IS NOT NULL)",
    )


def downgrade() -> None:
    op.execute(f"DELETE FROM {TABLE} WHERE action = 'move'")
    op.drop_constraint(op.f("ck_schedule_proposal_items_move_has_slot"), TABLE, type_="check")
    op.drop_constraint(
        op.f("ck_schedule_proposal_items_proposal_item_action"), TABLE, type_="check"
    )
    op.create_check_constraint(
        op.f("ck_schedule_proposal_items_proposal_item_action"),
        TABLE,
        "action IN ('create', 'mark_missed')",
    )
    op.drop_column(TABLE, "from_end_at")
    op.drop_column(TABLE, "from_start_at")
