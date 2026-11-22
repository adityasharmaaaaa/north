import base64
import json
from typing import Any

from pydantic import BaseModel, ConfigDict

from app.core.errors import Unprocessable


class Schema(BaseModel):
    # Response schemas list defaulted fields as required (they are always present), so the
    # generated TypeScript types are exact; request schemas keep them optional.
    model_config = ConfigDict(
        from_attributes=True, json_schema_serialization_defaults_required=True
    )


class Page[T](BaseModel):
    items: list[T]
    next_cursor: str | None = None


def encode_cursor(data: dict[str, Any]) -> str:
    return base64.urlsafe_b64encode(json.dumps(data).encode()).decode().rstrip("=")


def decode_cursor(cursor: str | None) -> dict[str, Any]:
    if not cursor:
        return {}
    try:
        padded = cursor + "=" * (-len(cursor) % 4)
        value = json.loads(base64.urlsafe_b64decode(padded))
        if not isinstance(value, dict):
            raise ValueError
        return value
    except (ValueError, json.JSONDecodeError) as exc:
        raise Unprocessable("Invalid cursor.", code="invalid_cursor") from exc


def offset_page[T](rows: list[T], offset: int, limit: int) -> tuple[list[T], str | None]:
    """Given rows fetched with LIMIT limit+1, split off the extra row into a next cursor."""
    if len(rows) > limit:
        return rows[:limit], encode_cursor({"o": offset + limit})
    return rows, None
