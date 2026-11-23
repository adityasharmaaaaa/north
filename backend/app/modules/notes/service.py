"""Notes (P4.2). Markdown notes in a folder tree, with tags, kinds, pinning, `[[Title]]`
links (backlinks and related notes come from them and from shared tags) and Postgres
full-text search (`websearch_to_tsquery` + `ts_headline`).

Links are stored as the titles a note mentions and resolved by title on read, so a link
to a note that doesn't exist yet starts working as soon as it is created (ADR 0017).
The engineering journal is the notes of kind `engineering` on a project."""

import re
import uuid
from collections import defaultdict
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import Conflict, NotFound, Unprocessable
from app.core.time import to_local_naive, utcnow
from app.modules.activity import service as activity
from app.modules.goals.schemas import ProjectRef
from app.modules.notes.models import Note, NoteFolder, NoteLink, NoteTag
from app.modules.notes.schemas import (
    MARK_START,
    MARK_STOP,
    FolderIn,
    FolderOut,
    FolderPatch,
    NoteCreate,
    NoteDetail,
    NoteOut,
    NotePatch,
    NoteRef,
    OutLink,
    RelatedNote,
)
from app.modules.projects import service as projects
from app.modules.projects.models import Project
from app.modules.users import service as users
from app.modules.users.schemas import TagOut
from app.shared import indexing
from app.shared import quickfind as qf
from app.shared.enums import ActivityAction, Actor, NoteKind
from app.shared.indexing import IndexSource, SourceKind
from app.shared.quickfind import Found

__all__ = ["parse_links", "quick_title", "ref_hooks"]

NOTE_FIELDS = ["title", "kind", "url", "folder_id", "project_id", "pinned"]
SNIPPET_CHARS = 180
RELATED_LIMIT = 6
HEADLINE_OPTS = (
    f"StartSel={MARK_START}, StopSel={MARK_STOP}, MaxFragments=2, MinWords=6, MaxWords=24, "
    'FragmentDelimiter=" … "'
)


Similar = list[tuple[uuid.UUID, float]]


@dataclass
class RefHooks:
    # Notes nearest by meaning, as (note id, similarity), registered by `knowledge`.
    similar_notes: (
        Callable[[AsyncSession, uuid.UUID, uuid.UUID, int], Awaitable[Similar]] | None
    ) = None


ref_hooks = RefHooks()

_CODE = re.compile(r"```.*?(?:```|\Z)|`[^`\n]*`", re.S)
_LINK = re.compile(r"\[\[([^\[\]\n|]{1,200})(?:\|[^\[\]\n]*)?\]\]")


# --- pure helpers ----------------------------------------------------------------------


def parse_links(body: str) -> list[str]:
    """The distinct `[[Title]]` / `[[Title|label]]` targets in a body, ignoring code.
    Case-insensitive; the first spelling wins."""
    seen: dict[str, str] = {}
    for m in _LINK.finditer(_CODE.sub(" ", body)):
        title = " ".join(m.group(1).split())
        if title:
            seen.setdefault(title.lower(), title)
    return list(seen.values())


def quick_title(body: str, now_local: datetime) -> str:
    """A title for quick capture: the first line of the body without markdown markers,
    or the capture time."""
    for line in body.splitlines():
        text = re.sub(r"^\s*(#{1,6}\s+|[-*+]\s+|>\s*|\d+[.)]\s+)", "", line)
        text = " ".join(text.replace("[[", "").replace("]]", "").split())
        if text:
            return text if len(text) <= 80 else text[:79].rstrip() + "…"
    return f"Quick note {now_local:%d %b %Y %H:%M}"


def _plain_snippet(body: str) -> str:
    text = _CODE.sub(" ", body)
    text = re.sub(r"[#>*_`$]|\[\[|\]\]", "", text)
    text = " ".join(text.split())
    return text if len(text) <= SNIPPET_CHARS else text[: SNIPPET_CHARS - 1].rstrip() + "…"


# --- lookups ---------------------------------------------------------------------------


async def get_note(db: AsyncSession, user_id: uuid.UUID, note_id: uuid.UUID) -> Note:
    n = await db.get(Note, note_id)
    if n is None or n.user_id != user_id:
        raise NotFound("Note not found.", code="note_not_found")
    return n


async def get_folder(db: AsyncSession, user_id: uuid.UUID, folder_id: uuid.UUID) -> NoteFolder:
    f = await db.get(NoteFolder, folder_id)
    if f is None or f.user_id != user_id:
        raise NotFound("Folder not found.", code="folder_not_found")
    return f


async def _notes_by_title(
    db: AsyncSession, user_id: uuid.UUID, titles: list[str]
) -> dict[str, Note]:
    if not titles:
        return {}
    rows = await db.scalars(
        sa.select(Note).where(
            Note.user_id == user_id, sa.func.lower(Note.title).in_([t.lower() for t in titles])
        )
    )
    return {n.title.lower(): n for n in rows.all()}


# --- read model ------------------------------------------------------------------------


async def _decorate(
    db: AsyncSession, notes: list[Note], snippets: dict[uuid.UUID, str] | None = None
) -> list[NoteOut]:
    if not notes:
        return []
    ids = [n.id for n in notes]
    tag_rows = await db.execute(
        sa.select(NoteTag.note_id, users.Tag)
        .join(users.Tag, users.Tag.id == NoteTag.tag_id)
        .where(NoteTag.note_id.in_(ids))
        .order_by(users.Tag.name)
    )
    tags: dict[uuid.UUID, list[TagOut]] = defaultdict(list)
    for note_id, tag in tag_rows:
        tags[note_id].append(TagOut.model_validate(tag))
    project_ids = {n.project_id for n in notes if n.project_id}
    refs: dict[uuid.UUID, ProjectRef] = {}
    if project_ids:
        rows = await db.scalars(sa.select(Project).where(Project.id.in_(project_ids)))
        refs = {p.id: ProjectRef.model_validate(p) for p in rows.all()}
    out = []
    for n in notes:
        item = NoteOut.model_validate(n)
        item.tags = tags.get(n.id, [])
        item.project = refs.get(n.project_id) if n.project_id else None
        item.snippet = (snippets or {}).get(n.id) or _plain_snippet(n.body)
        out.append(item)
    return out


async def list_notes(
    db: AsyncSession,
    user: users.User,
    *,
    q: str | None = None,
    kind: NoteKind | None = None,
    folder_id: uuid.UUID | None = None,
    tag_id: uuid.UUID | None = None,
    project_id: uuid.UUID | None = None,
    pinned: bool | None = None,
    archived: bool = False,
    limit: int = 100,
) -> list[NoteOut]:
    stmt = sa.select(Note).where(
        Note.user_id == user.id,
        Note.archived_at.is_not(None) if archived else Note.archived_at.is_(None),
    )
    if kind:
        stmt = stmt.where(Note.kind == kind)
    if folder_id:
        stmt = stmt.where(Note.folder_id == folder_id)
    if project_id:
        stmt = stmt.where(Note.project_id == project_id)
    if pinned is not None:
        stmt = stmt.where(Note.pinned.is_(pinned))
    if tag_id:
        stmt = stmt.where(Note.id.in_(sa.select(NoteTag.note_id).where(NoteTag.tag_id == tag_id)))

    q = (q or "").strip()
    if not q:
        rows = await db.scalars(
            stmt.order_by(Note.pinned.desc(), Note.updated_at.desc(), Note.id).limit(limit)
        )
        return await _decorate(db, list(rows.all()))

    query = sa.func.websearch_to_tsquery("english", q)
    escaped = q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    rank = sa.func.ts_rank(Note.search, query)
    headline = sa.func.ts_headline("english", Note.body, query, HEADLINE_OPTS)
    rows2 = await db.execute(
        stmt.add_columns(headline, rank)
        .where(sa.or_(Note.search.op("@@")(query), Note.title.ilike(f"%{escaped}%")))
        .order_by(rank.desc(), Note.updated_at.desc(), Note.id)
        .limit(limit)
    )
    found = rows2.all()
    snippets = {n.id: h if MARK_START in (h or "") else "" for n, h, _ in found}
    return await _decorate(db, [n for n, _, _ in found], snippets)


async def title_suggestions(
    db: AsyncSession, user_id: uuid.UUID, q: str, limit: int = 8
) -> list[NoteRef]:
    """For `[[` autocomplete: titles starting with `q` first, then containing it."""
    q = q.strip()
    escaped = q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    starts = sa.func.lower(Note.title).startswith(q.lower(), autoescape=True)
    rows = await db.scalars(
        sa.select(Note)
        .where(Note.user_id == user_id, Note.title.ilike(f"%{escaped}%"))
        .order_by(starts.desc(), Note.archived_at.is_not(None), Note.updated_at.desc())
        .limit(limit)
    )
    return [NoteRef.model_validate(n) for n in rows.all()]


async def _related(db: AsyncSession, note: Note, linked_ids: set[uuid.UUID]) -> list[RelatedNote]:
    """Notes that share tags, link either way, or (with the knowledge index) say similar
    things. Links count double a shared tag; a close neighbour by meaning counts like one."""
    mine = sa.select(NoteTag.tag_id).where(NoteTag.note_id == note.id).scalar_subquery()
    shared_rows = await db.execute(
        sa.select(NoteTag.note_id, sa.func.count())
        .where(NoteTag.tag_id.in_(mine), NoteTag.note_id != note.id)
        .group_by(NoteTag.note_id)
    )
    shared = {r[0]: int(r[1]) for r in shared_rows}
    similar: dict[uuid.UUID, float] = {}
    if ref_hooks.similar_notes is not None:
        similar = dict(await ref_hooks.similar_notes(db, note.user_id, note.id, RELATED_LIMIT))
    ids = set(shared) | linked_ids | set(similar)
    if not ids:
        return []
    rows = await db.scalars(
        sa.select(Note).where(
            Note.id.in_(ids), Note.user_id == note.user_id, Note.archived_at.is_(None)
        )
    )
    scored = sorted(
        rows.all(),
        key=lambda n: (
            -(shared.get(n.id, 0) + 2 * (n.id in linked_ids) + similar.get(n.id, 0.0)),
            -n.updated_at.timestamp(),
        ),
    )
    return [
        RelatedNote(
            id=n.id,
            title=n.title,
            kind=n.kind,
            shared_tags=shared.get(n.id, 0),
            linked=n.id in linked_ids,
            similar=n.id in similar,
        )
        for n in scored[:RELATED_LIMIT]
    ]


async def note_detail(db: AsyncSession, user: users.User, note_id: uuid.UUID) -> NoteDetail:
    n = await get_note(db, user.id, note_id)
    base = (await _decorate(db, [n]))[0]
    detail = NoteDetail.model_validate({**base.model_dump(), "body": n.body})

    titles = parse_links(n.body)
    targets = await _notes_by_title(db, user.id, titles)
    detail.links = [
        OutLink(
            title=t,
            note=NoteRef.model_validate(targets[t.lower()]) if t.lower() in targets else None,
        )
        for t in titles
    ]
    back = await db.scalars(
        sa.select(Note)
        .join(NoteLink, NoteLink.from_note_id == Note.id)
        .where(
            Note.user_id == user.id,
            Note.id != n.id,
            sa.func.lower(NoteLink.target_title) == n.title.lower(),
        )
        .order_by(Note.updated_at.desc())
    )
    detail.backlinks = [NoteRef.model_validate(b) for b in back.all()]
    linked = {t.id for t in targets.values() if t.id != n.id} | {b.id for b in detail.backlinks}
    detail.related = await _related(db, n, linked)
    return detail


# --- knowledge index -------------------------------------------------------------------


def _index_source(n: Note) -> IndexSource:
    return IndexSource(
        kind=SourceKind.note,
        id=n.id,
        user_id=n.user_id,
        title=n.title,
        text=f"# {n.title}\n\n{n.body}" if n.body.strip() else f"# {n.title}",
        active=n.archived_at is None,
    )


async def index_sources(db: AsyncSession, user_id: uuid.UUID) -> list[IndexSource]:
    """Every note as the knowledge index sees it (for `make reindex`)."""
    rows = await db.scalars(sa.select(Note).where(Note.user_id == user_id))
    return [_index_source(n) for n in rows.all()]


# --- writes ----------------------------------------------------------------------------


async def _record(
    db: AsyncSession,
    user_id: uuid.UUID,
    entity_type: str,
    entity_id: uuid.UUID,
    action: ActivityAction,
    changes: dict[str, list[object]] | None,
    actor: Actor,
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


async def _title_taken(
    db: AsyncSession, user_id: uuid.UUID, title: str, exclude: uuid.UUID | None = None
) -> bool:
    stmt = sa.select(Note.id).where(
        Note.user_id == user_id, sa.func.lower(Note.title) == title.lower()
    )
    if exclude is not None:
        stmt = stmt.where(Note.id != exclude)
    with db.no_autoflush:
        return (await db.scalar(stmt.limit(1))) is not None


async def _unique_title(
    db: AsyncSession, user_id: uuid.UUID, title: str, exclude: uuid.UUID | None = None
) -> None:
    if await _title_taken(db, user_id, title, exclude):
        raise Conflict("You already have a note with that title.", code="note_title_taken")


async def _free_title(db: AsyncSession, user_id: uuid.UUID, title: str) -> str:
    """`title`, or `title (2)`, `title (3)`… for a derived quick-capture title."""
    candidate, n = title, 1
    while await _title_taken(db, user_id, candidate):
        n += 1
        candidate = f"{title} ({n})"
    return candidate


async def _check_refs(
    db: AsyncSession,
    user_id: uuid.UUID,
    folder_id: uuid.UUID | None,
    project_id: uuid.UUID | None,
) -> None:
    if folder_id is not None:
        await get_folder(db, user_id, folder_id)
    if project_id is not None:
        await projects.get_project(db, user_id, project_id)


def _check_kind(kind: NoteKind, project_id: uuid.UUID | None) -> None:
    if kind == NoteKind.engineering and project_id is None:
        raise Unprocessable(
            "An engineering note belongs to a project.", code="engineering_needs_project"
        )


async def _set_tags(
    db: AsyncSession, user_id: uuid.UUID, note_id: uuid.UUID, tag_ids: list[uuid.UUID]
) -> None:
    tags = await users.get_tags(db, user_id, tag_ids)
    await db.execute(sa.delete(NoteTag).where(NoteTag.note_id == note_id))
    for tag in tags:
        db.add(NoteTag(note_id=note_id, tag_id=tag.id))


async def _set_links(db: AsyncSession, note: Note) -> None:
    await db.execute(sa.delete(NoteLink).where(NoteLink.from_note_id == note.id))
    for title in parse_links(note.body):
        if title.lower() != note.title.lower():
            db.add(NoteLink(from_note_id=note.id, target_title=title))


async def create_note(
    db: AsyncSession, user: users.User, data: NoteCreate, actor: Actor = Actor.user
) -> Note:
    if data.title:
        title = data.title
        await _unique_title(db, user.id, title)
    else:
        now_local = to_local_naive(utcnow(), user.timezone)
        title = await _free_title(db, user.id, quick_title(data.body, now_local))
    await _check_refs(db, user.id, data.folder_id, data.project_id)
    _check_kind(data.kind, data.project_id)
    n = Note(
        user_id=user.id,
        title=title,
        **data.model_dump(exclude={"title", "tag_ids"}),
    )
    db.add(n)
    await db.flush()
    if data.tag_ids:
        await _set_tags(db, user.id, n.id, data.tag_ids)
    await _set_links(db, n)
    await db.flush()
    await indexing.changed(db, _index_source(n))
    await _record(
        db,
        user.id,
        "note",
        n.id,
        ActivityAction.created,
        activity.snapshot(n, NOTE_FIELDS),
        actor,
    )
    return n


async def update_note(
    db: AsyncSession,
    user: users.User,
    note_id: uuid.UUID,
    patch: NotePatch,
    actor: Actor = Actor.user,
) -> Note:
    n = await get_note(db, user.id, note_id)
    data = patch.model_dump(exclude_unset=True)
    for required in ("title", "body", "kind", "pinned", "archived"):
        if required in data and data[required] is None:
            raise Unprocessable(f"{required} cannot be null.", code="null_not_allowed")
    tag_ids = data.pop("tag_ids", None)
    if "archived" in data:
        archived = data.pop("archived")
        if archived != (n.archived_at is not None):
            data["archived_at"] = utcnow() if archived else None
    if "title" in data:
        await _unique_title(db, user.id, data["title"], exclude=n.id)
    await _check_refs(db, user.id, data.get("folder_id"), data.get("project_id"))
    if "kind" in data or "project_id" in data:
        _check_kind(data.get("kind", n.kind), data.get("project_id", n.project_id))

    changes = activity.diff(n, {k: v for k, v in data.items() if k != "body"})
    if "body" in data and data["body"] != n.body:
        changes["body"] = [None, None]  # changed; not copied into the log
    for key, value in data.items():
        setattr(n, key, value)
    if tag_ids is not None:
        await _set_tags(db, user.id, n.id, tag_ids)
        changes["tags"] = [None, [str(t) for t in tag_ids]]
    if "body" in data or "title" in data:
        await _set_links(db, n)
    await db.flush()
    if {"body", "title", "archived_at"} & data.keys():
        await indexing.changed(db, _index_source(n))
    if changes:
        await _record(db, user.id, "note", n.id, ActivityAction.updated, changes, actor)
    return n


async def delete_note(
    db: AsyncSession, user: users.User, note_id: uuid.UUID, actor: Actor = Actor.user
) -> None:
    n = await get_note(db, user.id, note_id)
    await _record(
        db, user.id, "note", n.id, ActivityAction.deleted, {"title": [n.title, None]}, actor
    )
    await indexing.removed(db, user.id, SourceKind.note, n.id)
    await db.delete(n)
    await db.flush()


# --- folders ---------------------------------------------------------------------------


async def list_folders(db: AsyncSession, user_id: uuid.UUID) -> list[FolderOut]:
    counts = sa.select(sa.func.count()).where(
        Note.folder_id == NoteFolder.id, Note.archived_at.is_(None)
    )
    rows = await db.execute(
        sa.select(NoteFolder, counts.scalar_subquery())
        .where(NoteFolder.user_id == user_id)
        .order_by(sa.func.lower(NoteFolder.name), NoteFolder.id)
    )
    out = []
    for f, count in rows:
        item = FolderOut.model_validate(f)
        item.note_count = int(count or 0)
        out.append(item)
    return out


async def folder_out(db: AsyncSession, user_id: uuid.UUID, folder_id: uuid.UUID) -> FolderOut:
    return next(f for f in await list_folders(db, user_id) if f.id == folder_id)


async def _unique_folder_name(
    db: AsyncSession,
    user_id: uuid.UUID,
    parent_id: uuid.UUID | None,
    name: str,
    exclude: uuid.UUID | None = None,
) -> None:
    stmt = sa.select(NoteFolder.id).where(
        NoteFolder.user_id == user_id,
        NoteFolder.parent_id.is_(None) if parent_id is None else NoteFolder.parent_id == parent_id,
        sa.func.lower(NoteFolder.name) == name.lower(),
    )
    if exclude is not None:
        stmt = stmt.where(NoteFolder.id != exclude)
    if await db.scalar(stmt.limit(1)):
        raise Conflict("That folder already has a folder with this name.", code="folder_exists")


async def create_folder(
    db: AsyncSession, user: users.User, data: FolderIn, actor: Actor = Actor.user
) -> NoteFolder:
    name = data.name.strip()
    if data.parent_id is not None:
        await get_folder(db, user.id, data.parent_id)
    await _unique_folder_name(db, user.id, data.parent_id, name)
    f = NoteFolder(user_id=user.id, name=name, parent_id=data.parent_id)
    db.add(f)
    await db.flush()
    await _record(
        db, user.id, "note_folder", f.id, ActivityAction.created, {"name": [None, name]}, actor
    )
    return f


async def update_folder(
    db: AsyncSession,
    user: users.User,
    folder_id: uuid.UUID,
    patch: FolderPatch,
    actor: Actor = Actor.user,
) -> NoteFolder:
    f = await get_folder(db, user.id, folder_id)
    data = patch.model_dump(exclude_unset=True)
    if "name" in data:
        if data["name"] is None:
            raise Unprocessable("name cannot be null.", code="null_not_allowed")
        data["name"] = data["name"].strip()
    parent_id = data.get("parent_id", f.parent_id)
    if "parent_id" in data and parent_id is not None:
        # Walk up from the new parent: reaching this folder would make a cycle.
        cursor: uuid.UUID | None = parent_id
        while cursor is not None:
            if cursor == f.id:
                raise Unprocessable("A folder can't go inside itself.", code="folder_cycle")
            cursor = (await get_folder(db, user.id, cursor)).parent_id
    await _unique_folder_name(db, user.id, parent_id, data.get("name", f.name), exclude=f.id)
    changes = activity.diff(f, data)
    for key, value in data.items():
        setattr(f, key, value)
    await db.flush()
    if changes:
        await _record(db, user.id, "note_folder", f.id, ActivityAction.updated, changes, actor)
    return f


async def delete_folder(
    db: AsyncSession, user: users.User, folder_id: uuid.UUID, actor: Actor = Actor.user
) -> None:
    """Deletes the folder; its notes and subfolders move up to its parent."""
    f = await get_folder(db, user.id, folder_id)
    await db.execute(sa.update(Note).where(Note.folder_id == f.id).values(folder_id=f.parent_id))
    children = await db.scalars(sa.select(NoteFolder).where(NoteFolder.parent_id == f.id))
    for child in children.all():
        # A clash with a sibling of the parent gets a suffix rather than failing.
        name, n = child.name, 1
        while True:
            try:
                await _unique_folder_name(db, user.id, f.parent_id, name, exclude=child.id)
                break
            except Conflict:
                n += 1
                name = f"{child.name} ({n})"
        child.name, child.parent_id = name, f.parent_id
    await db.flush()
    await _record(
        db, user.id, "note_folder", f.id, ActivityAction.deleted, {"name": [f.name, None]}, actor
    )
    await db.delete(f)
    await db.flush()


# --- read helpers for the dashboard and projects ---------------------------------------


async def recent_notes(db: AsyncSession, user: users.User, limit: int = 5) -> list[NoteOut]:
    return await list_notes(db, user, limit=limit)


async def quick_find(db: AsyncSession, user_id: uuid.UUID, q: str, limit: int) -> list[Found]:
    s = qf.score(Note.title, q)
    stmt = sa.select(Note, s).where(Note.user_id == user_id, Note.archived_at.is_(None))
    if q:
        stmt = stmt.where(qf.matches(Note.title, q))
    rows = await db.execute(stmt.order_by(s.desc(), Note.updated_at.desc()).limit(limit))
    return [
        Found("note", n.id, n.title, n.kind.value, f"/notes/{n.id}", int(sc), n.updated_at)
        for n, sc in rows.all()
    ]
