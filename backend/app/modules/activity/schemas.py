import uuid
from datetime import datetime
from typing import Any

from app.shared.enums import ActivityAction, Actor
from app.shared.schemas import Schema


class ActivityOut(Schema):
    id: int
    entity_type: str
    entity_id: uuid.UUID
    action: ActivityAction
    actor: Actor
    changes: dict[str, Any] | None
    created_at: datetime
