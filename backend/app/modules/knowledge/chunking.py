"""Chunking and rank fusion. Pure.

Chunks are about `CHUNK_WORDS` words (~400 tokens): bge-small reads at most 512 tokens, so
the ~800 tokens the plan first named would be cut off unseen (ADR 0021). Markdown is split at
headings first, and every chunk remembers the heading it sits under, which is also embedded
with it. Long sections are cut into overlapping windows, preferring paragraph breaks. PDF
pages are chunked in order and each chunk keeps the page it starts on."""

import hashlib
import re
import uuid
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

CHUNK_WORDS = 300
OVERLAP_WORDS = 50
RRF_K = 60

_HEADING = re.compile(r"^(#{1,6})\s+(.+?)\s*#*\s*$")
_FENCE = re.compile(r"^\s*(```|~~~)")


@dataclass(frozen=True)
class Chunk:
    index: int
    content: str
    heading: str | None
    page: int | None

    @property
    def embed_text(self) -> str:
        return f"{self.heading}\n{self.content}" if self.heading else self.content

    @property
    def hash(self) -> str:
        return content_hash(self.embed_text)


def content_hash(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def _sections(text: str) -> list[tuple[str | None, str]]:
    """Split markdown at headings (not inside code fences). The heading path is kept as
    "Parent / Child", so a chunk deep in a note still says what it is about."""
    path: list[tuple[int, str]] = []
    sections: list[tuple[str | None, list[str]]] = [(None, [])]
    fenced = False
    for line in text.splitlines():
        if _FENCE.match(line):
            fenced = not fenced
        m = None if fenced else _HEADING.match(line)
        if m:
            level, title = len(m.group(1)), m.group(2).strip()
            path = [p for p in path if p[0] < level] + [(level, title)]
            sections.append((" / ".join(t for _, t in path), []))
        else:
            sections[-1][1].append(line)
    return [(h, "\n".join(lines).strip()) for h, lines in sections if "\n".join(lines).strip()]


def _windows(text: str, size: int, overlap: int) -> list[str]:
    """Cut text into windows of about `size` words, overlapping by `overlap`, ending at a
    paragraph break when one falls in the last third of a window."""
    words = re.findall(r"\S+|\n\s*\n", text)
    if sum(1 for w in words if not w.isspace()) <= size:
        return [text.strip()]
    out: list[str] = []
    start = 0
    while start < len(words):
        end, count, last_break = start, 0, None
        while end < len(words) and count < size:
            if words[end].isspace():
                if count >= size * 2 // 3:
                    last_break = end
            else:
                count += 1
            end += 1
        if end < len(words) and last_break is not None:
            end = last_break
        piece = " ".join(w if not w.isspace() else "\n\n" for w in words[start:end])
        out.append(re.sub(r" ?\n\n ?", "\n\n", piece).strip())
        if end >= len(words):
            break
        # Step back `overlap` words for the next window.
        back, i = 0, end
        while i > start + 1 and back < overlap:
            i -= 1
            if not words[i].isspace():
                back += 1
        start = i
    return [p for p in out if p]


def chunk_markdown(text: str, size: int = CHUNK_WORDS, overlap: int = OVERLAP_WORDS) -> list[Chunk]:
    chunks: list[Chunk] = []
    for heading, body in _sections(text):
        for piece in _windows(body, size, overlap):
            chunks.append(Chunk(len(chunks), piece, heading, None))
    return chunks


def chunk_pages(
    pages: Sequence[tuple[int, str]], size: int = CHUNK_WORDS, overlap: int = OVERLAP_WORDS
) -> list[Chunk]:
    chunks: list[Chunk] = []
    for page, text in pages:
        text = re.sub(r"[ \t]+", " ", text).strip()
        if not text:
            continue
        for piece in _windows(text, size, overlap):
            chunks.append(Chunk(len(chunks), piece, None, page))
    return chunks


def rrf_merge(*rankings: Iterable[uuid.UUID], k: int = RRF_K) -> list[tuple[uuid.UUID, float]]:
    """Reciprocal rank fusion: each list adds 1 / (k + rank) for every id it ranks.
    Ties keep the order in which ids were first seen."""
    scores: dict[uuid.UUID, float] = {}
    for ranking in rankings:
        for rank, item in enumerate(ranking, start=1):
            scores[item] = scores.get(item, 0.0) + 1.0 / (k + rank)
    return sorted(scores.items(), key=lambda kv: -kv[1])
