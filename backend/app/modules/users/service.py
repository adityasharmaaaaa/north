import itertools
import uuid
from collections import defaultdict
from datetime import UTC, datetime
from typing import Any

import sqlalchemy as sa
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import Conflict, NotFound, Unprocessable
from app.modules.users.models import Area, AvailabilityWindow, Tag, User, UserSettings
from app.modules.users.schemas import (
    AreaIn,
    AreaPatch,
    AvailabilityWindowIn,
    ProfilePatch,
    SettingsPatch,
    TagIn,
)

__all__ = [
    "Area",
    "AvailabilityWindow",
    "Tag",
    "User",
    "UserSettings",
]


# --- users -----------------------------------------------------------------------------


async def get_user(db: AsyncSession, user_id: uuid.UUID) -> User | None:
    return await db.get(User, user_id)


async def get_user_by_email(db: AsyncSession, email: str) -> User | None:
    return await db.scalar(sa.select(User).where(User.email == email.strip()))


async def list_user_ids(db: AsyncSession) -> list[uuid.UUID]:
    return list((await db.scalars(sa.select(User.id).order_by(User.id))).all())


async def count_users(db: AsyncSession) -> int:
    return int(await db.scalar(sa.select(sa.func.count()).select_from(User)) or 0)


async def create_user(
    db: AsyncSession, *, email: str, password_hash: str, display_name: str, timezone: str
) -> User:
    if await get_user_by_email(db, email):
        raise Conflict("An account with this email already exists.", code="email_taken")
    user = User(
        email=email.strip(),
        password_hash=password_hash,
        display_name=display_name,
        timezone=timezone,
    )
    db.add(user)
    await db.flush()
    db.add(UserSettings(user_id=user.id))
    await db.flush()
    return user


async def update_profile(db: AsyncSession, user: User, patch: ProfilePatch) -> User:
    for field, value in patch.model_dump(exclude_unset=True).items():
        if value is not None:
            setattr(user, field, value)
    await db.flush()
    return user


async def mark_login(db: AsyncSession, user: User) -> None:
    user.last_login_at = datetime.now(UTC)


# --- settings --------------------------------------------------------------------------


async def get_settings(db: AsyncSession, user_id: uuid.UUID) -> UserSettings:
    settings = await db.get(UserSettings, user_id)
    if settings is None:
        settings = UserSettings(user_id=user_id)
        db.add(settings)
        await db.flush()
        await db.refresh(settings)
    return settings


async def update_settings(
    db: AsyncSession, user_id: uuid.UUID, patch: SettingsPatch
) -> UserSettings:
    settings = await get_settings(db, user_id)
    data = patch.model_dump(exclude_unset=True)
    nullable = {
        "daily_work_limit_minutes",
        "weekly_work_limit_minutes",
        "daily_focus_target_minutes",
        "weekly_focus_target_minutes",
    }
    for field, value in data.items():
        if value is None and field not in nullable:
            continue
        setattr(settings, field, value)
    await db.flush()
    await db.refresh(settings)
    return settings


async def get_dashboard_layout(db: AsyncSession, user_id: uuid.UUID) -> dict[str, Any] | None:
    return (await get_settings(db, user_id)).dashboard_layout


async def set_dashboard_layout(
    db: AsyncSession, user_id: uuid.UUID, layout: dict[str, Any]
) -> dict[str, Any]:
    settings = await get_settings(db, user_id)
    settings.dashboard_layout = layout
    await db.flush()
    return layout


# --- availability ----------------------------------------------------------------------


async def get_availability(db: AsyncSession, user_id: uuid.UUID) -> list[AvailabilityWindow]:
    rows = await db.scalars(
        sa.select(AvailabilityWindow)
        .where(AvailabilityWindow.user_id == user_id)
        .order_by(AvailabilityWindow.weekday, AvailabilityWindow.start_time)
    )
    return list(rows.all())


async def replace_availability(
    db: AsyncSession, user_id: uuid.UUID, windows: list[AvailabilityWindowIn]
) -> list[AvailabilityWindow]:
    by_day: dict[int, list[AvailabilityWindowIn]] = defaultdict(list)
    for w in windows:
        by_day[w.weekday].append(w)
    for day, items in by_day.items():
        items.sort(key=lambda w: w.start_time)
        for prev, cur in itertools.pairwise(items):
            if cur.start_time < prev.end_time:
                raise Unprocessable(
                    f"Availability windows overlap on weekday {day}.",
                    code="availability_overlap",
                )
    await db.execute(sa.delete(AvailabilityWindow).where(AvailabilityWindow.user_id == user_id))
    for w in windows:
        db.add(AvailabilityWindow(user_id=user_id, **w.model_dump()))
    await db.flush()
    return await get_availability(db, user_id)


# --- areas -----------------------------------------------------------------------------


async def list_areas(db: AsyncSession, user_id: uuid.UUID) -> list[Area]:
    rows = await db.scalars(
        sa.select(Area).where(Area.user_id == user_id).order_by(Area.sort_order, Area.name)
    )
    return list(rows.all())


async def get_area(db: AsyncSession, user_id: uuid.UUID, area_id: uuid.UUID) -> Area:
    area = await db.get(Area, area_id)
    if area is None or area.user_id != user_id:
        raise NotFound("Area not found.", code="area_not_found")
    return area


async def ensure_area(db: AsyncSession, user_id: uuid.UUID, area_id: uuid.UUID | None) -> None:
    if area_id is not None:
        await get_area(db, user_id, area_id)


async def _ensure_unique_name(
    db: AsyncSession,
    model: type[Area] | type[Tag],
    user_id: uuid.UUID,
    name: str,
    exclude_id: uuid.UUID | None = None,
) -> None:
    """Names are unique per user, case-insensitively (backed by a unique index)."""
    stmt = sa.select(model.id).where(
        model.user_id == user_id, sa.func.lower(model.name) == name.strip().lower()
    )
    if exclude_id is not None:
        stmt = stmt.where(model.id != exclude_id)
    with db.no_autoflush:
        taken = await db.scalar(stmt.limit(1))
    if taken is not None:
        what = model.__tablename__.rstrip("s")
        raise Conflict(f"A {what} with this name already exists.", code=f"{what}_exists")


async def _flush_unique(db: AsyncSession, what: str) -> None:
    """Backstop for a concurrent insert that slipped past the pre-check."""
    try:
        await db.flush()
    except IntegrityError as exc:
        raise Conflict(f"A {what} with this name already exists.", code=f"{what}_exists") from exc


async def create_area(db: AsyncSession, user_id: uuid.UUID, data: AreaIn) -> Area:
    await _ensure_unique_name(db, Area, user_id, data.name)
    area = Area(user_id=user_id, **data.model_dump())
    db.add(area)
    await _flush_unique(db, "area")
    return area


async def update_area(
    db: AsyncSession, user_id: uuid.UUID, area_id: uuid.UUID, patch: AreaPatch
) -> Area:
    area = await get_area(db, user_id, area_id)
    data = patch.model_dump(exclude_unset=True)
    if data.get("name"):
        await _ensure_unique_name(db, Area, user_id, data["name"], exclude_id=area.id)
    archived = data.pop("archived", None)
    for field, value in data.items():
        if value is not None or field in {"color", "icon"}:
            setattr(area, field, value)
    if archived is not None:
        area.archived_at = datetime.now(UTC) if archived else None
    await _flush_unique(db, "area")
    return area


async def delete_area(db: AsyncSession, user_id: uuid.UUID, area_id: uuid.UUID) -> None:
    area = await get_area(db, user_id, area_id)
    # FKs from goals/tasks/events are ON DELETE SET NULL, so items simply lose their area.
    await db.delete(area)
    await db.flush()


# --- tags ------------------------------------------------------------------------------


async def list_tags(db: AsyncSession, user_id: uuid.UUID) -> list[Tag]:
    rows = await db.scalars(sa.select(Tag).where(Tag.user_id == user_id).order_by(Tag.name))
    return list(rows.all())


async def create_tag(db: AsyncSession, user_id: uuid.UUID, data: TagIn) -> Tag:
    await _ensure_unique_name(db, Tag, user_id, data.name)
    tag = Tag(user_id=user_id, name=data.name.strip(), color=data.color)
    db.add(tag)
    await _flush_unique(db, "tag")
    return tag


async def delete_tag(db: AsyncSession, user_id: uuid.UUID, tag_id: uuid.UUID) -> None:
    tag = await db.get(Tag, tag_id)
    if tag is None or tag.user_id != user_id:
        raise NotFound("Tag not found.", code="tag_not_found")
    await db.delete(tag)
    await db.flush()


async def get_tags(db: AsyncSession, user_id: uuid.UUID, tag_ids: list[uuid.UUID]) -> list[Tag]:
    if not tag_ids:
        return []
    rows = list(
        (await db.scalars(sa.select(Tag).where(Tag.user_id == user_id, Tag.id.in_(tag_ids)))).all()
    )
    if len(rows) != len(set(tag_ids)):
        raise Unprocessable("One or more tags do not exist.", code="tag_not_found")
    return rows
