"""Keys instead of ids, and minimal tool results. Pure.

The model never sees a UUID. Every record a tool returns gets a short key per conversation
(T3 for a task, G1 for a goal, N2 for a note…), kept in `assistant_conversations.refs`. The
model refers to records by key, cites notes, documents and journal entries as [N2], and P5.4's
actions name their targets by key. A key the model invents simply fails to resolve.

`minimal` turns a service's output into compact JSON: ids become keys (the kind comes from
the field name: `goal_id`, `goal: {id}`, `goals: [{id}]`), bookkeeping fields go, empty
values go, long lists and strings are capped, and instants are shown in the user's local
time."""

import uuid
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from enum import Enum
from typing import Any
from zoneinfo import ZoneInfo

from pydantic import BaseModel

# Key prefix per kind. Longer prefixes first where one starts with another.
PREFIX = {
    "task": "T",
    "goal": "G",
    "milestone": "M",
    "project": "P",
    "topic": "K",
    "subject": "S",
    "habit": "H",
    "event": "E",
    "note": "N",
    "document": "D",
    "journal": "J",
    "session": "W",
    "account": "A",
    "category": "C",
    "workout": "X",
    "run": "R",
}
KIND_OF_PREFIX = {v: k for k, v in PREFIX.items()}
# Field names that name a kind differently.
ALIAS = {
    "parent_task": "task",
    "subtask": "task",
    "subtasks": "task",
    "dependency": None,
    "parent_goal": "goal",
    "depends_on_goal": "goal",
    "calendar_event": "event",
    "recurrence_parent": None,
    "parent_topic": "topic",
    "source": None,
    "user": None,
    "area": None,
    "tag": None,
    "tags": None,
    "folder": None,
    "revision": None,
    "ai_run": None,
}
# Bookkeeping the model doesn't need.
DROP = {
    "user_id",
    "created_at",
    "updated_at",
    "sort_key",
    "position",
    "source",
    "recurrence_parent_id",
    "color",
    "icon",
    "deleted_at",
    "archived_at",
    "ai_run_id",
}
MAX_LIST = 25
MAX_STR = 600


@dataclass
class Refs:
    """key -> {"kind", "id", optional display hints}, both ways."""

    data: dict[str, dict[str, Any]] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self._by_id = {(v["kind"], v["id"]): k for k, v in self.data.items()}
        self.changed = False

    def key(self, kind: str, id_: uuid.UUID | str, **hints: Any) -> str:
        sid = str(id_)
        existing = self._by_id.get((kind, sid))
        if existing:
            if hints and any(self.data[existing].get(k) != v for k, v in hints.items()):
                self.data[existing].update(hints)
                self.changed = True
            return existing
        prefix = PREFIX[kind]
        n = 1 + sum(
            1 for k in self.data if k[: len(prefix)] == prefix and k[len(prefix) :].isdigit()
        )
        key = f"{prefix}{n}"
        self.data[key] = {"kind": kind, "id": sid, **hints}
        self._by_id[(kind, sid)] = key
        self.changed = True
        return key

    def resolve(self, key: str, kind: str | None = None) -> uuid.UUID | None:
        ref = self.data.get(key.strip().strip("[]").upper())
        if ref is None or (kind is not None and ref["kind"] != kind):
            return None
        return uuid.UUID(ref["id"])


def _kind_for(name: str) -> str | None:
    base = name[:-4] if name.endswith("_ids") else name[:-3] if name.endswith("_id") else name
    if base in ALIAS:
        return ALIAS[base]
    if base in PREFIX:
        return base
    if base.endswith("s") and base[:-1] in PREFIX:
        return base[:-1]
    return None


def _empty(v: Any) -> bool:
    return v is None or v == [] or v == {} or v == ""


def minimal(value: Any, refs: Refs, tz: str, kind: str | None = None) -> Any:
    """`value` (a model, dict, list or scalar) as compact keyed JSON. `kind` is the kind of
    the record `value` is (so its `id` can be keyed)."""
    zone = ZoneInfo(tz)

    def walk(v: Any, kind: str | None) -> Any:
        if isinstance(v, BaseModel):
            v = v.model_dump()
        if isinstance(v, dict):
            out: dict[str, Any] = {}
            for name, item in v.items():
                if name in DROP or _empty(item):
                    continue
                if name == "id":
                    if kind:
                        label = v.get("title") or v.get("name")
                        hints = {"title": label} if isinstance(label, str) else {}
                        out["key"] = refs.key(kind, item, **hints)
                    continue
                if isinstance(item, uuid.UUID) or (
                    name.endswith("_ids") and isinstance(item, list)
                ):
                    target = _kind_for(name)
                    if target is None:
                        continue
                    ids = item if isinstance(item, list) else [item]
                    keys = [refs.key(target, i) for i in ids if isinstance(i, uuid.UUID)]
                    out[name[:-4] + "s" if name.endswith("_ids") else name[:-3]] = (
                        keys if isinstance(item, list) else keys[0]
                    )
                    continue
                child = walk(item, _kind_for(name))
                if not _empty(child):
                    out[name] = child
            return out
        if isinstance(v, list | tuple):
            items = [walk(i, kind) for i in v[:MAX_LIST]]
            if len(v) > MAX_LIST:
                items.append(f"… {len(v) - MAX_LIST} more")
            return items
        if isinstance(v, datetime):
            return v.astimezone(zone).strftime("%Y-%m-%d %H:%M")
        if isinstance(v, date):
            return v.isoformat()
        if isinstance(v, Enum):
            return v.value
        if isinstance(v, Decimal):
            return float(v)
        if isinstance(v, uuid.UUID):
            return None
        if isinstance(v, str) and len(v) > MAX_STR:
            return v[: MAX_STR - 1] + "…"
        return v

    return walk(value, kind)
