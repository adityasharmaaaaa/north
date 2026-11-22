"""P5.2: the knowledge index. Chunking (headings, windows, pages), rank fusion, type
sniffing, re-index on save that skips unchanged chunks, hybrid/semantic/keyword search over
notes, documents and the journal, uploads (PDF text by page, duplicates, size and type
limits), related notes by meaning, the backfill, and privacy. Uses the deterministic hash
embedder (conftest)."""

import uuid
import zlib
from collections.abc import Callable, Sequence
from datetime import date
from typing import Any

import pytest
import sqlalchemy as sa
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.errors import AppError
from app.modules.activity.models import ActivityLog
from app.modules.knowledge import embedder as embedder_mod
from app.modules.knowledge import service as knowledge
from app.modules.knowledge.chunking import chunk_markdown, chunk_pages, rrf_merge
from app.modules.knowledge.embedder import HashEmbedder
from app.modules.knowledge.extract import extract, sniff
from app.modules.knowledge.models import DocumentKind, Embedding
from app.modules.users.models import User

Make = Callable[..., Any]


# --- pure --------------------------------------------------------------------------------


def test_chunk_markdown_keeps_heading_path_and_ignores_fenced_hashes() -> None:
    text = (
        "Intro line.\n\n# Graphs\n\nVertices and edges.\n\n## Shortest paths\n\n"
        "Dijkstra uses a heap.\n\n```\n# not a heading\n```\n\n# Trees\n\nA tree is acyclic."
    )
    chunks = chunk_markdown(text)
    assert [c.heading for c in chunks] == [None, "Graphs", "Graphs / Shortest paths", "Trees"]
    assert "# not a heading" in chunks[2].content
    assert chunks[2].embed_text.startswith("Graphs / Shortest paths\n")
    assert [c.index for c in chunks] == [0, 1, 2, 3]


def test_long_sections_split_into_overlapping_windows() -> None:
    words = [f"w{i}" for i in range(700)]
    chunks = chunk_markdown(" ".join(words), size=300, overlap=50)
    assert len(chunks) == 3
    first, second = chunks[0].content.split(), chunks[1].content.split()
    assert len(first) == 300 and first[0] == "w0"
    assert second[0] == "w250"  # 50 words of overlap
    assert chunks[-1].content.split()[-1] == "w699"


def test_windows_prefer_paragraph_breaks() -> None:
    para1 = " ".join(f"a{i}" for i in range(250))
    para2 = " ".join(f"b{i}" for i in range(250))
    chunks = chunk_markdown(f"{para1}\n\n{para2}", size=300, overlap=20)
    assert chunks[0].content.split()[-1] == "a249"


def test_chunk_pages_keeps_page_numbers_and_skips_blank_pages() -> None:
    chunks = chunk_pages([(1, "alpha beta"), (2, "   "), (3, "gamma")])
    assert [(c.page, c.content) for c in chunks] == [(1, "alpha beta"), (3, "gamma")]


def test_rrf_merge() -> None:
    a, b, c = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    merged = rrf_merge([a, b], [b, c], k=60)
    assert [i for i, _ in merged] == [b, a, c]
    assert merged[0][1] == pytest.approx(1 / 62 + 1 / 61)
    assert rrf_merge() == []


def test_sniff() -> None:
    assert sniff(b"%PDF-1.4 ...", "x.bin").kind == DocumentKind.pdf
    assert sniff(b"# Title", "notes.md").kind == DocumentKind.markdown
    assert sniff("héllo".encode(), "a.txt").kind == DocumentKind.text
    for bad in (b"\x89PNG\r\n\x1a\n\x00\x00", b"\xff\xfe\xfa"):
        with pytest.raises(AppError) as err:
            sniff(bad, "x.pdf")
        assert err.value.code == "unsupported_file_type"


async def test_hash_embedder_is_normalised_and_lexical() -> None:
    e = HashEmbedder()
    [v1, v2, v3] = await e.embed_documents(
        ["graph shortest paths", "shortest path in a graph", "banana bread recipe"]
    )
    assert sum(x * x for x in v1) == pytest.approx(1.0)
    dot = lambda a, b: sum(x * y for x, y in zip(a, b, strict=True))  # noqa: E731
    assert dot(v1, v2) > 0.4 > dot(v1, v3)


def make_pdf(pages: list[str]) -> bytes:
    """A minimal valid PDF with one line of Helvetica text per page."""
    objs: list[bytes] = []
    kids = " ".join(f"{3 + 2 * i} 0 R" for i in range(len(pages)))
    objs.append(b"<< /Type /Catalog /Pages 2 0 R >>")
    objs.append(f"<< /Type /Pages /Kids [{kids}] /Count {len(pages)} >>".encode())
    font = 3 + 2 * len(pages)
    for i, text in enumerate(pages):
        content = zlib.compress(f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET".encode())
        objs.append(
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            f"/Resources << /Font << /F1 {font} 0 R >> >> /Contents {4 + 2 * i} 0 R >>".encode()
        )
        objs.append(
            f"<< /Length {len(content)} /Filter /FlateDecode >>\nstream\n".encode()
            + content
            + b"\nendstream"
        )
    objs.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
    out, offsets = bytearray(b"%PDF-1.4\n"), []
    for n, body in enumerate(objs, start=1):
        offsets.append(len(out))
        out += f"{n} 0 obj\n".encode() + body + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode()
    out += b"".join(f"{o:010d} 00000 n \n".encode() for o in offsets)
    out += f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF".encode()
    return bytes(out)


def test_extract_pdf_by_page() -> None:
    got = extract(make_pdf(["Hello page one", "Second page here"]), DocumentKind.pdf)
    assert got.page_count == 2
    assert [p for p, _ in got.pages] == [1, 2]
    assert "Second page" in got.pages[1][1] and "\f" in got.text
    with pytest.raises(ValueError):
        extract(b"%PDF-1.4 garbage", DocumentKind.pdf)


# --- indexing on save ----------------------------------------------------------------------


class CountingEmbedder(HashEmbedder):
    def __init__(self) -> None:
        self.embedded: list[str] = []

    async def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        self.embedded.extend(texts)
        return await super().embed_documents(texts)


@pytest.fixture
def counting() -> Any:
    e = CountingEmbedder()
    embedder_mod.set_embedder(e)
    yield e
    embedder_mod.set_embedder(None)


async def _chunks(db: AsyncSession, source_id: str) -> list[Embedding]:
    rows = await db.scalars(
        sa.select(Embedding)
        .where(Embedding.source_id == uuid.UUID(source_id))
        .order_by(Embedding.chunk_index)
    )
    return list(rows.all())


async def test_note_save_indexes_and_skips_unchanged_chunks(
    client: AsyncClient, make: Make, db: AsyncSession, counting: CountingEmbedder
) -> None:
    body = "# Heaps\n\nA binary heap keeps the minimum on top.\n\n# Graphs\n\nBFS uses a queue."
    n = await make("notes", title="Data structures", body=body)
    chunks = await _chunks(db, n["id"])
    # The note's title is its top heading; the body's own H1s sit beside it.
    assert [c.heading for c in chunks] == ["Heaps", "Graphs"]
    first_count = len(counting.embedded)
    assert first_count == len(chunks) >= 2
    assert all(c.title == "Data structures" and c.model == "hash-384" for c in chunks)

    # Changing one section re-embeds only that chunk.
    counting.embedded.clear()
    new_body = body.replace("BFS uses a queue.", "DFS uses a stack.")
    r = await client.patch(f"/notes/{n['id']}", json={"body": new_body})
    assert r.status_code == 200
    assert len(counting.embedded) == 1 and "DFS uses a stack" in counting.embedded[0]
    assert len(await _chunks(db, n["id"])) == len(chunks)

    # Pinning doesn't touch the index; archiving removes it; restoring brings it back.
    counting.embedded.clear()
    await client.patch(f"/notes/{n['id']}", json={"pinned": True})
    assert counting.embedded == []
    await client.patch(f"/notes/{n['id']}", json={"archived": True})
    assert await _chunks(db, n["id"]) == []
    await client.patch(f"/notes/{n['id']}", json={"archived": False})
    assert len(await _chunks(db, n["id"])) == len(chunks)

    assert (await client.delete(f"/notes/{n['id']}")).status_code == 204
    assert await _chunks(db, n["id"]) == []


async def test_index_failure_never_blocks_a_save(
    client: AsyncClient, make: Make, db: AsyncSession
) -> None:
    class Broken(HashEmbedder):
        async def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
            raise RuntimeError("model download failed")

    embedder_mod.set_embedder(Broken())
    try:
        n = await make("notes", title="Still saved", body="Body")
    finally:
        embedder_mod.set_embedder(None)
    assert n["title"] == "Still saved"
    assert await _chunks(db, n["id"]) == []


async def test_journal_entries_are_indexed(client: AsyncClient, db: AsyncSession) -> None:
    r = await client.put(
        "/journal/2026-11-20",
        json={"learned": "Segment trees answer range queries.", "mood": 4},
    )
    assert r.status_code == 200, r.text
    hits = (await client.get("/knowledge/search", params={"q": "segment trees"})).json()["hits"]
    assert hits[0]["source_kind"] == "journal"
    assert hits[0]["day"] == "2026-11-20" and hits[0]["heading"] == "Learned"
    assert hits[0]["title"] == "Journal 20 Nov 2026"

    # Mood alone doesn't re-index; clearing the text removes it.
    await client.put("/journal/2026-11-20", json={"mood": 4})
    assert (await client.get("/knowledge/search", params={"q": "segment"})).json()["hits"] == []


# --- search ------------------------------------------------------------------------------


async def test_hybrid_semantic_and_keyword_search(client: AsyncClient, make: Make) -> None:
    await make("notes", title="Dijkstra", body="Shortest paths in a weighted graph with a heap.")
    await make("notes", title="Sourdough", body="Feed the starter, then bake the bread hot.")
    await make("notes", title="Graph basics", body="A graph has vertices and edges.")

    async def search(**params: Any) -> list[dict[str, Any]]:
        r = await client.get("/knowledge/search", params=params)
        assert r.status_code == 200, r.text
        return r.json()["hits"]  # type: ignore[no-any-return]

    hits = await search(q="shortest path graph")
    assert hits[0]["title"] == "Dijkstra"
    assert "Sourdough" not in [h["title"] for h in hits]
    assert hits[0]["similarity"] is not None and hits[0]["score"] > 0
    assert "⟪" in hits[0]["snippet"]

    keyword = await search(q="vertices", mode="keyword")
    assert [h["title"] for h in keyword] == ["Graph basics"] and keyword[0]["similarity"] is None
    semantic = await search(q="weighted graphs", mode="semantic")
    assert semantic[0]["title"] == "Dijkstra"

    assert await search(q="graph", kind="journal") == []
    assert len(await search(q="graph", limit=1)) == 1
    r = await client.get("/knowledge/search", params={"q": ""})
    assert r.status_code == 422


# --- documents ---------------------------------------------------------------------------


async def _upload(
    client: AsyncClient, name: str, data: bytes, **form: str
) -> tuple[int, dict[str, Any]]:
    r = await client.post("/documents", files={"file": (name, data)}, data=form)
    return r.status_code, r.json()


async def test_upload_pdf_and_search_by_page(
    client: AsyncClient, make: Make, db: AsyncSession
) -> None:
    project = await make("projects", name="Thesis")
    pdf = make_pdf(["Introduction to compilers", "Register allocation by graph colouring"])
    status, doc = await _upload(client, "Compilers_notes.pdf", pdf, project_id=project["id"])
    assert status == 201, doc
    assert doc["title"] == "Compilers notes" and doc["kind"] == "pdf"
    assert doc["status"] == "indexed" and doc["page_count"] == 2 and doc["chunk_count"] == 2
    assert doc["project_id"] == project["id"] and doc["mime_type"] == "application/pdf"

    hits = (await client.get("/knowledge/search", params={"q": "register allocation"})).json()
    assert hits["hits"][0]["source_kind"] == "document"
    assert hits["hits"][0]["page"] == 2

    r = await client.get(f"/documents/{doc['id']}/file")
    assert r.status_code == 200 and r.content == pdf
    assert r.headers["content-type"] == "application/pdf"
    assert r.headers["content-disposition"].startswith("inline")

    listed = (await client.get("/documents", params={"project_id": project["id"]})).json()
    assert [d["id"] for d in listed] == [doc["id"]]

    # Same bytes again: refused, pointing at the existing document.
    status, dup = await _upload(client, "copy.pdf", pdf)
    assert status == 409 and dup["code"] == "document_duplicate"
    assert dup["document_id"] == doc["id"]

    r = await client.patch(f"/documents/{doc['id']}", json={"title": "Compilers"})
    assert r.status_code == 200 and r.json()["title"] == "Compilers"
    hits = (await client.get("/knowledge/search", params={"q": "colouring"})).json()["hits"]
    assert hits[0]["title"] == "Compilers"

    user = await db.scalar(sa.select(User).where(User.email == "me@example.com"))
    assert user is not None
    path = knowledge.file_path(await knowledge.get_document(db, user.id, uuid.UUID(doc["id"])))
    assert path.exists()
    assert (await client.delete(f"/documents/{doc['id']}")).status_code == 204
    assert not path.exists()
    assert (await client.get(f"/documents/{doc['id']}")).status_code == 404
    assert await _chunks(db, doc["id"]) == []
    actions = (
        await db.scalars(
            sa.select(ActivityLog.action).where(ActivityLog.entity_id == uuid.UUID(doc["id"]))
        )
    ).all()
    assert sorted(actions) == ["created", "deleted", "updated"]


async def test_upload_limits(client: AsyncClient, make: Make, monkeypatch: Any) -> None:
    status, body = await _upload(client, "img.png", b"\x89PNG\r\n\x1a\n\x00\x00\x00")
    assert status == 415 and body["code"] == "unsupported_file_type"
    status, body = await _upload(client, "empty.txt", b"")
    assert status == 422 and body["code"] == "empty_file"

    monkeypatch.setenv("MAX_UPLOAD_MB", "1")
    get_settings.cache_clear()
    status, body = await _upload(client, "big.txt", b"a" * (1024 * 1024 + 1))
    assert status == 413 and body["code"] == "file_too_large"
    monkeypatch.delenv("MAX_UPLOAD_MB")
    get_settings.cache_clear()

    # A PDF without a text layer is kept but marked failed, with the reason.
    status, body = await _upload(client, "scan.pdf", make_pdf([""]))
    assert status == 201 and body["status"] == "failed" and "OCR" in body["error"]

    status, body = await _upload(
        client, "notes.md", b"# Title\n\nSome text", topic_id=str(uuid.uuid4())
    )
    assert status == 404 and body["code"] == "topic_not_found"

    status, body = await _upload(client, "notes.md", b"# Kafka\n\nPartitions and offsets.")
    assert status == 201 and body["kind"] == "markdown" and body["status"] == "indexed"
    r = await client.post(f"/documents/{body['id']}/reindex")
    assert r.status_code == 200 and r.json()["status"] == "indexed"


async def test_documents_and_search_are_private(
    client: AsyncClient, other: AsyncClient, make: Make
) -> None:
    await make("notes", title="Secret plan", body="Quarterly revenue targets.")
    status, doc = await _upload(client, "mine.txt", b"Private document text")
    assert status == 201

    assert (await other.get(f"/documents/{doc['id']}")).status_code == 404
    assert (await other.get(f"/documents/{doc['id']}/file")).status_code == 404
    assert (await other.delete(f"/documents/{doc['id']}")).status_code == 404
    assert (await other.get("/documents")).json() == []
    hits = (await other.get("/knowledge/search", params={"q": "revenue targets"})).json()
    assert hits["hits"] == []
    # The same file is a separate document for another user.
    status, _ = await _upload(other, "theirs.txt", b"Private document text")
    assert status == 201
    # Linking to another user's note is refused.
    mine = await make("notes", title="Mine")
    status, body = await _upload(other, "x.txt", b"x", note_id=mine["id"])
    assert status == 404 and body["code"] == "note_not_found"


# --- related notes and backfill ----------------------------------------------------------


async def test_related_notes_include_neighbours_by_meaning(client: AsyncClient, make: Make) -> None:
    a = await make("notes", title="Binary heaps", body="A priority queue built on a binary heap.")
    await make("notes", title="Heap sort", body="Sort with a binary heap priority queue.")
    await make("notes", title="Gardening", body="Water tomatoes in the morning.")
    detail = (await client.get(f"/notes/{a['id']}")).json()
    related = {r["title"]: r for r in detail["related"]}
    assert related["Heap sort"]["similar"] is True and related["Heap sort"]["linked"] is False
    assert "Gardening" not in related


async def test_reindex_user_rebuilds_and_drops_orphans(
    client: AsyncClient, make: Make, db: AsyncSession
) -> None:
    n = await make("notes", title="Rust", body="Ownership and borrowing.")
    await client.put(f"/journal/{date(2026, 11, 21).isoformat()}", json={"thoughts": "Calm day."})
    user = await db.scalar(sa.select(User).where(User.email == "me@example.com"))
    assert user is not None
    await db.execute(sa.delete(Embedding).where(Embedding.source_id == uuid.UUID(n["id"])))
    orphan = Embedding(
        user_id=user.id,
        source_kind="note",
        source_id=uuid.uuid4(),
        chunk_index=0,
        title="Gone",
        content="gone",
        content_hash="x",
        embedding=[0.0] * 383 + [1.0],
        model="hash-384",
    )
    db.add(orphan)
    await db.flush()

    stats = await knowledge.reindex_user(db, user)
    assert stats.sources == 2 and stats.removed >= 1
    assert len(await _chunks(db, n["id"])) == 1
    assert await _chunks(db, str(orphan.source_id)) == []
