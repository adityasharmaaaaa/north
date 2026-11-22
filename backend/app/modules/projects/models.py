import uuid

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import ARRAY, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.shared.enums import ProjectStatus
from app.shared.models import IdMixin, TimestampMixin, UserOwnedMixin, str_enum

# Palette keys; the frontend maps each to a theme token (same keys as learning subjects).
PROJECT_COLORS = ("amber", "sage", "clay", "slate", "plum", "teal")


class Project(IdMixin, UserOwnedMixin, TimestampMixin, Base):
    """A technical project (SPEC §10). Its tasks, bugs and goals point at it through
    `tasks.project_id` and `goals.project_id`; its milestones are those goals' milestones.
    Progress and development hours are computed, never stored."""

    __tablename__ = "projects"
    __table_args__ = (
        sa.Index("uq_projects_user_lower_name", "user_id", sa.text("lower(name)"), unique=True),
        sa.CheckConstraint(
            "color IN ('amber','sage','clay','slate','plum','teal')", name="color_valid"
        ),
    )

    name: Mapped[str] = mapped_column(sa.Text, nullable=False)
    description: Mapped[str | None] = mapped_column(sa.Text)
    status: Mapped[ProjectStatus] = mapped_column(
        str_enum(ProjectStatus, "project_status"),
        nullable=False,
        server_default=ProjectStatus.active.value,
    )
    repo_url: Mapped[str | None] = mapped_column(sa.Text)
    deploy_url: Mapped[str | None] = mapped_column(sa.Text)
    tech_stack: Mapped[list[str]] = mapped_column(
        ARRAY(sa.Text), nullable=False, server_default="{}"
    )
    # Markdown.
    objectives: Mapped[str | None] = mapped_column(sa.Text)
    area_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), sa.ForeignKey("areas.id", ondelete="SET NULL")
    )
    color: Mapped[str] = mapped_column(sa.String(20), nullable=False, server_default="slate")
    position: Mapped[str] = mapped_column(sa.Text(collation="C"), nullable=False)
