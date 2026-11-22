import uuid
from datetime import datetime

from pydantic import Field, field_validator

from app.modules.goals.schemas import ProjectRef
from app.modules.users.schemas import TagOut
from app.shared.enums import NoteKind
from app.shared.schemas import Schema

# Search snippets mark matches with these, so the UI can highlight them without HTML.
MARK_START = "⟪"  # ⟪
MARK_STOP = "⟫"  # ⟫
MAX_BODY = 200_000


def _clean_url(v: str | None) -> str | None:
    if v is None:
        return None
    v = v.strip()
    if not v:
        return None
    if not v.startswith(("https://", "http://")):
        raise ValueError("links start with https:// or http://")
    return v


def _clean_title(v: str | None) -> str | None:
    if v is None:
        return None
    v = " ".join(v.split())
    if "[[" in v or "]]" in v:
        raise ValueError("titles can't contain [[ or ]]")
    return v


class _NoteFields(Schema):
    url: str | None = Field(default=None, max_length=1000)

    @field_validator("url")
    @classmethod
    def _url(cls, v: str | None) -> str | None:
        return _clean_url(v)


class NoteCreate(_NoteFields):
    # Optional for quick capture: the title then comes from the first line of the body.
    title: str | None = Field(default=None, max_length=200)
    body: str = Field(default="", max_length=MAX_BODY)
    kind: NoteKind = NoteKind.quick
    folder_id: uuid.UUID | None = None
    project_id: uuid.UUID | None = None
    pinned: bool = False
    tag_ids: list[uuid.UUID] = Field(default_factory=list, max_length=20)

    @field_validator("title")
    @classmethod
    def _title(cls, v: str | None) -> str | None:
        return _clean_title(v) or None


class NotePatch(_NoteFields):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    body: str | None = Field(default=None, max_length=MAX_BODY)
    kind: NoteKind | None = None
    folder_id: uuid.UUID | None = None
    project_id: uuid.UUID | None = None
    pinned: bool | None = None
    archived: bool | None = None
    tag_ids: list[uuid.UUID] | None = Field(default=None, max_length=20)

    @field_validator("title")
    @classmethod
    def _title(cls, v: str | None) -> str | None:
        return _clean_title(v)


class NoteRef(Schema):
    id: uuid.UUID
    title: str
    kind: NoteKind


class NoteOut(Schema):
    id: uuid.UUID
    title: str
    kind: NoteKind
    url: str | None
    folder_id: uuid.UUID | None
    project_id: uuid.UUID | None
    pinned: bool
    archived_at: datetime | None
    created_at: datetime
    updated_at: datetime
    tags: list[TagOut] = []
    project: ProjectRef | None = None
    # The start of the body, or with a search the matching fragments marked ⟪…⟫.
    snippet: str = ""


class OutLink(Schema):
    """A `[[Title]]` in the body. `note` is null when no note has that title yet."""

    title: str
    note: NoteRef | None = None


class RelatedNote(NoteRef):
    shared_tags: int
    linked: bool
    # A close neighbour by meaning (knowledge index).
    similar: bool = False


class NoteDetail(NoteOut):
    body: str
    links: list[OutLink] = []
    backlinks: list[NoteRef] = []
    related: list[RelatedNote] = []


class FolderIn(Schema):
    name: str = Field(min_length=1, max_length=80)
    parent_id: uuid.UUID | None = None


class FolderPatch(Schema):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    parent_id: uuid.UUID | None = None


class FolderOut(Schema):
    id: uuid.UUID
    name: str
    parent_id: uuid.UUID | None
    note_count: int = 0
