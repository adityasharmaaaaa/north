"""Knowledge index (P5.2): documents on disk, chunk embeddings, and hybrid search.

Search merges two rankings of chunks by reciprocal rank fusion: Postgres full-text rank and
pgvector cosine similarity. The best chunk of each source is the hit. Notes and journal
entries are re-indexed on save through `app.shared.indexing` (they can't import this
module); chunks whose text hasn't changed keep their vectors, so a small edit embeds only
what changed (ADR 0021)."""

import asyncio
import hashlib
import re
import uuid
from collections.abc import Sequence
from pathlib import Path

import sqlalchemy as sa
import structlog
from pgvector.sqlalchemy import Vector
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.errors import AppError, Conflict, NotFound
from app.modules.activity import service as activity
from app.modules.journal import service as journal
from app.modules.knowledge.chunking import Chunk, chunk_markdown, chunk_pages, rrf_merge
from app.modules.knowledge.embedder import get_embedder
from app.modules.knowledge.extract import extract, pages_from_text, sniff
from app.modules.knowledge.models import DIMENSIONS, Document, DocumentStatus, Embedding
from app.modules.knowledge.schemas import (
    MARK_START,
    MARK_STOP,
    DocumentOut,
    DocumentPatch,
    IndexStats,
    SearchHit,
    SearchMode,
    SearchResults,
)
from app.modules.learning import service as learning
from app.modules.notes import service as notes
from app.modules.projects import service as projects
from app.modules.users import service as users
from app.shared import indexing
from app.shared.enums import ActivityAction, Actor
from app.shared.indexing import IndexSource, SourceKind

log = structlog.get_logger()

__all__ = ["register_hooks", "search", "similar_notes"]

CANDIDATES = 40
# A vector neighbour counts only when it is close to the best one; bge-small rates even
# unrelated text around 0.6, so a fixed threshold would not mean much.
SIMILARITY_BAND = 0.15
SNIPPET_CHARS = 220
HEADLINE_OPTS = (
    f"StartSel={MARK_START}, StopSel={MARK_STOP}, MaxFragments=2, MinWords=6, MaxWords=24, "
    'FragmentDelimiter=" … "'
)


class FileTooLarge(AppError):
    status = 413
    code = "file_too_large"
    title = "File too large"


class UnsupportedFileEmpty(AppError):
    status = 422
    code = "empty_file"
    title = "Empty file"

    def __init__(self) -> None:
        super().__init__("The file is empty.")


# --- indexing ----------------------------------------------------------------------------


def _chunks(source: IndexSource) -> list[Chunk]:
    if source.pages:
        return chunk_pages(source.pages)
    return chunk_markdown(source.text)


async def remove_source(
    db: AsyncSession, user_id: uuid.UUID, kind: SourceKind, source_id: uuid.UUID
) -> int:
    result = await db.execute(
        sa.delete(Embedding).where(
            Embedding.user_id == user_id,
            Embedding.source_kind == kind,
            Embedding.source_id == source_id,
        )
    )
    return int(result.rowcount or 0)  # type: ignore[attr-defined]


async def index_source(db: AsyncSession, source: IndexSource) -> IndexStats:
    """Bring a source's chunks up to date. A chunk whose text (with its heading) and model are
    unchanged keeps its vector; only new or changed chunks are embedded."""
    if not source.active:
        removed = await remove_source(db, source.user_id, source.kind, source.id)
        return IndexStats(sources=1, chunks=0, embedded=0, skipped=0, removed=removed)

    embedder = get_embedder()
    chunks = _chunks(source)
    rows = (
        await db.execute(
            sa.select(Embedding.content_hash, Embedding.embedding, Embedding.model).where(
                Embedding.user_id == source.user_id,
                Embedding.source_kind == source.kind,
                Embedding.source_id == source.id,
            )
        )
    ).all()
    known = {h: list(v) for h, v, m in rows if m == embedder.model}
    todo = [c for c in chunks if c.hash not in known]
    vectors = dict(
        zip(
            [c.hash for c in todo],
            await embedder.embed_documents([c.embed_text for c in todo]),
            strict=True,
        )
    )
    await remove_source(db, source.user_id, source.kind, source.id)
    for c in chunks:
        db.add(
            Embedding(
                user_id=source.user_id,
                source_kind=source.kind,
                source_id=source.id,
                chunk_index=c.index,
                title=source.title,
                heading=c.heading,
                page=c.page,
                day=source.day,
                content=c.content,
                content_hash=c.hash,
                embedding=known.get(c.hash) or vectors[c.hash],
                model=embedder.model,
            )
        )
    await db.flush()
    return IndexStats(
        sources=1,
        chunks=len(chunks),
        embedded=len(todo),
        skipped=len(chunks) - len(todo),
        removed=len(rows),
    )


async def _on_changed(db: AsyncSession, source: IndexSource) -> None:
    # Saving a note must never fail because the index can't keep up (say, the model can't
    # be downloaded). The index then lags until the next save or `make reindex`.
    try:
        async with db.begin_nested():
            await index_source(db, source)
    except Exception:
        log.exception("knowledge.index_failed", kind=source.kind, source_id=str(source.id))


async def _on_removed(
    db: AsyncSession, user_id: uuid.UUID, kind: SourceKind, source_id: uuid.UUID
) -> None:
    await remove_source(db, user_id, kind, source_id)


async def similar_notes(
    db: AsyncSession, user_id: uuid.UUID, note_id: uuid.UUID, limit: int
) -> list[tuple[uuid.UUID, float]]:
    """Other notes nearest to this one by meaning: the note's mean chunk vector against each
    chunk, best chunk per note."""
    centroid = await db.scalar(
        sa.select(sa.func.avg(Embedding.embedding, type_=Vector(DIMENSIONS))).where(
            Embedding.user_id == user_id,
            Embedding.source_kind == SourceKind.note,
            Embedding.source_id == note_id,
        )
    )
    if centroid is None:
        return []
    distance = Embedding.embedding.cosine_distance([float(x) for x in centroid])
    rows = (
        await db.execute(
            sa.select(Embedding.source_id, distance)
            .where(
                Embedding.user_id == user_id,
                Embedding.source_kind == SourceKind.note,
                Embedding.source_id != note_id,
            )
            .order_by(distance)
            .limit(CANDIDATES)
        )
    ).all()
    best: dict[uuid.UUID, float] = {}
    for sid, dist in rows:
        best.setdefault(sid, 1.0 - float(dist))
    if not best:
        return []
    top = max(best.values())
    return [(sid, s) for sid, s in best.items() if s >= top - SIMILARITY_BAND][:limit]


def register_hooks() -> None:
    indexing.hooks.changed = _on_changed
    indexing.hooks.removed = _on_removed
    notes.ref_hooks.similar_notes = similar_notes


# --- search ------------------------------------------------------------------------------


def _plain(text: str) -> str:
    text = re.sub(r"```.*?(?:```|\Z)", " ", text, flags=re.S)
    text = re.sub(r"[#>*_`$]|\[\[|\]\]", "", text)
    text = " ".join(text.split())
    return text if len(text) <= SNIPPET_CHARS else text[: SNIPPET_CHARS - 1].rstrip() + "…"


async def search(
    db: AsyncSession,
    user_id: uuid.UUID,
    q: str,
    *,
    mode: SearchMode = SearchMode.hybrid,
    kinds: Sequence[SourceKind] | None = None,
    limit: int = 10,
) -> SearchResults:
    q = " ".join(q.split())
    if not q:
        return SearchResults(query=q, mode=mode, hits=[])
    base = [Embedding.user_id == user_id]
    if kinds:
        base.append(Embedding.source_kind.in_(list(kinds)))

    keyword: list[uuid.UUID] = []
    if mode != SearchMode.semantic:
        tsq = sa.func.websearch_to_tsquery("english", q)
        rank = sa.func.ts_rank_cd(Embedding.search, tsq)
        keyword = list(
            (
                await db.scalars(
                    sa.select(Embedding.id)
                    .where(*base, Embedding.search.op("@@")(tsq))
                    .order_by(rank.desc(), Embedding.id)
                    .limit(CANDIDATES)
                )
            ).all()
        )

    semantic: list[uuid.UUID] = []
    similarity: dict[uuid.UUID, float] = {}
    if mode != SearchMode.keyword:
        vector = await get_embedder().embed_query(q)
        distance = Embedding.embedding.cosine_distance(vector)
        rows = (
            await db.execute(
                sa.select(Embedding.id, distance).where(*base).order_by(distance).limit(CANDIDATES)
            )
        ).all()
        if rows:
            top = 1.0 - float(rows[0][1])
            for cid, dist in rows:
                s = 1.0 - float(dist)
                if s >= top - SIMILARITY_BAND and s > 0:
                    semantic.append(cid)
                    similarity[cid] = s

    merged = rrf_merge(keyword, semantic)
    if not merged:
        return SearchResults(query=q, mode=mode, hits=[])
    chunks = {
        c.id: c
        for c in (
            await db.scalars(sa.select(Embedding).where(Embedding.id.in_([i for i, _ in merged])))
        ).all()
    }
    # The best chunk of each source stands for it.
    picked: list[tuple[Embedding, float]] = []
    seen: set[tuple[SourceKind, uuid.UUID]] = set()
    for cid, score in merged:
        c = chunks[cid]
        key = (c.source_kind, c.source_id)
        if key not in seen:
            seen.add(key)
            picked.append((c, score))
        if len(picked) >= limit:
            break

    headlines: dict[uuid.UUID, str] = {}
    if keyword:
        tsq = sa.func.websearch_to_tsquery("english", q)
        rows2 = await db.execute(
            sa.select(
                Embedding.id, sa.func.ts_headline("english", Embedding.content, tsq, HEADLINE_OPTS)
            ).where(Embedding.id.in_([c.id for c, _ in picked]))
        )
        headlines = {i: h for i, h in rows2 if MARK_START in (h or "")}
    hits = [
        SearchHit(
            source_kind=c.source_kind,
            source_id=c.source_id,
            title=c.title,
            heading=c.heading,
            snippet=headlines.get(c.id) or _plain(c.content),
            page=c.page,
            day=c.day,
            score=round(score, 5),
            similarity=round(similarity[c.id], 3) if c.id in similarity else None,
        )
        for c, score in picked
    ]
    return SearchResults(query=q, mode=mode, hits=hits)


# --- documents ---------------------------------------------------------------------------


def documents_dir() -> Path:
    return get_settings().data_dir / "documents"


def _file_path(doc: Document) -> Path:
    return documents_dir() / doc.storage_path


async def get_document(db: AsyncSession, user_id: uuid.UUID, doc_id: uuid.UUID) -> Document:
    d = await db.get(Document, doc_id)
    if d is None or d.user_id != user_id:
        raise NotFound("Document not found.", code="document_not_found")
    return d


async def _decorate(db: AsyncSession, docs: list[Document]) -> list[DocumentOut]:
    if not docs:
        return []
    counts = dict(
        (
            await db.execute(
                sa.select(Embedding.source_id, sa.func.count())
                .where(
                    Embedding.source_kind == SourceKind.document,
                    Embedding.source_id.in_([d.id for d in docs]),
                )
                .group_by(Embedding.source_id)
            )
        ).all()
    )
    out = []
    for d in docs:
        item = DocumentOut.model_validate(d)
        item.chunk_count = int(counts.get(d.id, 0))
        out.append(item)
    return out


async def document_out(db: AsyncSession, user_id: uuid.UUID, doc_id: uuid.UUID) -> DocumentOut:
    return (await _decorate(db, [await get_document(db, user_id, doc_id)]))[0]


async def list_documents(
    db: AsyncSession,
    user_id: uuid.UUID,
    *,
    note_id: uuid.UUID | None = None,
    topic_id: uuid.UUID | None = None,
    project_id: uuid.UUID | None = None,
    limit: int = 100,
) -> list[DocumentOut]:
    stmt = sa.select(Document).where(Document.user_id == user_id)
    if note_id:
        stmt = stmt.where(Document.note_id == note_id)
    if topic_id:
        stmt = stmt.where(Document.topic_id == topic_id)
    if project_id:
        stmt = stmt.where(Document.project_id == project_id)
    rows = await db.scalars(stmt.order_by(Document.created_at.desc(), Document.id).limit(limit))
    return await _decorate(db, list(rows.all()))


async def _check_links(
    db: AsyncSession,
    user_id: uuid.UUID,
    note_id: uuid.UUID | None,
    topic_id: uuid.UUID | None,
    project_id: uuid.UUID | None,
) -> None:
    if note_id is not None:
        await notes.get_note(db, user_id, note_id)
    if topic_id is not None:
        await learning.get_topic(db, user_id, topic_id)
    if project_id is not None:
        await projects.get_project(db, user_id, project_id)


def _title_from(filename: str) -> str:
    stem = Path(filename).stem or filename
    title = " ".join(re.sub(r"[_]+", " ", stem).split())
    return (title or "Untitled document")[:200]


async def _index_document(db: AsyncSession, doc: Document, data: bytes | None = None) -> None:
    """Extract (when given the bytes) and index. Failures are kept on the row as `failed`
    with the reason; the upload itself still succeeds."""
    try:
        if data is not None:
            extracted = await asyncio.to_thread(extract, data, doc.kind)
            doc.text, doc.page_count = extracted.text, extracted.page_count
            pages = extracted.pages
        else:
            pages = pages_from_text(doc.text or "", doc.kind)
        if not any(t.strip() for _, t in pages):
            raise ValueError("No text found. A scanned PDF needs OCR first.")
        source = IndexSource(
            kind=SourceKind.document,
            id=doc.id,
            user_id=doc.user_id,
            title=doc.title,
            pages=pages if doc.page_count else [],
            text="" if doc.page_count else pages[0][1],
        )
        async with db.begin_nested():
            await index_source(db, source)
        doc.status, doc.error = DocumentStatus.indexed, None
    except Exception as exc:
        log.warning("knowledge.document_failed", document_id=str(doc.id), error=str(exc))
        doc.status, doc.error = DocumentStatus.failed, str(exc)[:500]
    await db.flush()


async def upload_document(
    db: AsyncSession,
    user: users.User,
    *,
    filename: str,
    data: bytes,
    title: str | None = None,
    note_id: uuid.UUID | None = None,
    topic_id: uuid.UUID | None = None,
    project_id: uuid.UUID | None = None,
    actor: Actor = Actor.user,
) -> Document:
    limit = get_settings().max_upload_mb * 1024 * 1024
    if len(data) > limit:
        raise FileTooLarge(f"Files can be at most {get_settings().max_upload_mb} MB.")
    if not data:
        raise UnsupportedFileEmpty()
    sniffed = sniff(data, filename)
    digest = hashlib.sha256(data).hexdigest()
    existing = await db.scalar(
        sa.select(Document).where(Document.user_id == user.id, Document.sha256 == digest)
    )
    if existing is not None:
        raise Conflict(
            f"You already uploaded this file as “{existing.title}”.",
            code="document_duplicate",
            extra={"document_id": str(existing.id)},
        )
    await _check_links(db, user.id, note_id, topic_id, project_id)

    ext = {"pdf": ".pdf", "markdown": ".md", "text": ".txt"}[sniffed.kind.value]
    storage = f"{user.id}/{digest}{ext}"
    doc = Document(
        user_id=user.id,
        title=(title or "").strip()[:200] or _title_from(filename),
        filename=Path(filename).name[:255] or f"upload{ext}",
        kind=sniffed.kind,
        mime_type=sniffed.mime_type,
        byte_size=len(data),
        sha256=digest,
        storage_path=storage,
        note_id=note_id,
        topic_id=topic_id,
        project_id=project_id,
    )
    db.add(doc)
    await db.flush()
    path = _file_path(doc)
    await asyncio.to_thread(path.parent.mkdir, parents=True, exist_ok=True)
    await asyncio.to_thread(path.write_bytes, data)
    await activity.record(
        db,
        user_id=user.id,
        entity_type="document",
        entity_id=doc.id,
        action=ActivityAction.created,
        actor=actor,
        changes={"title": [None, doc.title], "byte_size": [None, doc.byte_size]},
    )
    await _index_document(db, doc, data)
    return doc


async def update_document(
    db: AsyncSession,
    user: users.User,
    doc_id: uuid.UUID,
    patch: DocumentPatch,
    actor: Actor = Actor.user,
) -> Document:
    doc = await get_document(db, user.id, doc_id)
    data = patch.model_dump(exclude_unset=True)
    if "title" in data and data["title"] is None:
        data.pop("title")
    await _check_links(
        db, user.id, data.get("note_id"), data.get("topic_id"), data.get("project_id")
    )
    changes = activity.diff(doc, data)
    for key, value in data.items():
        setattr(doc, key, value)
    await db.flush()
    if "title" in changes:
        await db.execute(
            sa.update(Embedding)
            .where(Embedding.source_kind == SourceKind.document, Embedding.source_id == doc.id)
            .values(title=doc.title)
        )
    if changes:
        await activity.record(
            db,
            user_id=user.id,
            entity_type="document",
            entity_id=doc.id,
            action=ActivityAction.updated,
            actor=actor,
            changes=changes,
        )
    return doc


async def reindex_document(db: AsyncSession, user: users.User, doc_id: uuid.UUID) -> Document:
    doc = await get_document(db, user.id, doc_id)
    path = _file_path(doc)
    data = await asyncio.to_thread(path.read_bytes) if path.exists() else None
    await _index_document(db, doc, data)
    return doc


async def document_file(db: AsyncSession, user_id: uuid.UUID, doc_id: uuid.UUID) -> Document:
    doc = await get_document(db, user_id, doc_id)
    if not _file_path(doc).exists():
        raise NotFound("The file is missing from the server.", code="document_file_missing")
    return doc


def file_path(doc: Document) -> Path:
    return _file_path(doc)


async def delete_document(
    db: AsyncSession, user: users.User, doc_id: uuid.UUID, actor: Actor = Actor.user
) -> None:
    doc = await get_document(db, user.id, doc_id)
    await remove_source(db, user.id, SourceKind.document, doc.id)
    await activity.record(
        db,
        user_id=user.id,
        entity_type="document",
        entity_id=doc.id,
        action=ActivityAction.deleted,
        actor=actor,
        changes={"title": [doc.title, None]},
    )
    path = _file_path(doc)
    await db.delete(doc)
    await db.flush()
    # The same bytes can't belong to another document of this user (sha256 is unique per
    # user and in the path), so the file can go.
    await asyncio.to_thread(path.unlink, missing_ok=True)


# --- backfill ----------------------------------------------------------------------------


async def reindex_user(db: AsyncSession, user: users.User) -> IndexStats:
    """Rebuild everything of one user's from the sources (`make reindex`)."""
    total = IndexStats(sources=0, chunks=0, embedded=0, skipped=0, removed=0)

    def add(s: IndexStats) -> None:
        for f in ("sources", "chunks", "embedded", "skipped", "removed"):
            setattr(total, f, getattr(total, f) + getattr(s, f))

    sources = [*await notes.index_sources(db, user.id), *await journal.index_sources(db, user.id)]
    live = {(s.kind, s.id) for s in sources if s.active}
    for s in sources:
        add(await index_source(db, s))
    docs = (await db.scalars(sa.select(Document).where(Document.user_id == user.id))).all()
    for d in docs:
        live.add((SourceKind.document, d.id))
        await _index_document(db, d)
        total.sources += 1
    # Chunks whose source is gone (deleted while the hooks weren't registered).
    stale = (
        await db.execute(
            sa.select(Embedding.source_kind, Embedding.source_id)
            .where(Embedding.user_id == user.id)
            .distinct()
        )
    ).all()
    for kind, sid in stale:
        if (kind, sid) not in live:
            total.removed += await remove_source(db, user.id, kind, sid)
    return total
