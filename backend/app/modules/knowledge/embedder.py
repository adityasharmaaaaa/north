"""Embedders behind one Protocol (Phase 5 decision 1).

`FastEmbedder` runs bge-small-en-v1.5 locally on the CPU: no key, nothing leaves the
machine. The model (~70 MB) downloads on first use into fastembed's cache. `HashEmbedder` is
deterministic and lexical (hashed word and bigram counts): tests use it, and it keeps the
index working where the model can't be downloaded. Vectors are L2-normalised, so cosine
distance is what pgvector compares."""

import asyncio
import hashlib
import math
import re
from collections.abc import Sequence
from functools import lru_cache
from itertools import pairwise
from typing import Any, Protocol

from app.core.config import get_settings
from app.modules.knowledge.models import DIMENSIONS


class Embedder(Protocol):
    model: str

    async def embed_documents(self, texts: Sequence[str]) -> list[list[float]]: ...

    async def embed_query(self, text: str) -> list[float]: ...


def _normalise(v: list[float]) -> list[float]:
    norm = math.sqrt(sum(x * x for x in v))
    return [x / norm for x in v] if norm else v


_WORD = re.compile(r"[a-z0-9]+")


def _stem(w: str) -> str:
    for suffix in ("ing", "es", "s", "ed"):
        if len(w) > len(suffix) + 2 and w.endswith(suffix):
            return w[: -len(suffix)]
    return w


class HashEmbedder:
    model = "hash-384"

    def _vector(self, text: str) -> list[float]:
        words = [_stem(w) for w in _WORD.findall(text.lower())]
        v = [0.0] * DIMENSIONS
        for term in words + [f"{a} {b}" for a, b in pairwise(words)]:
            h = int.from_bytes(hashlib.blake2b(term.encode(), digest_size=8).digest(), "big")
            v[h % DIMENSIONS] += 1.0 if (h >> 32) & 1 else -1.0
        return _normalise(v)

    async def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        return [self._vector(t) for t in texts]

    async def embed_query(self, text: str) -> list[float]:
        return self._vector(text)


class FastEmbedder:
    def __init__(self, model: str) -> None:
        self.model = model
        self._model: Any = None

    def _load(self) -> Any:
        if self._model is None:
            from fastembed import TextEmbedding  # heavy import, deferred to first use

            self._model = TextEmbedding(model_name=self.model)
        return self._model

    def _embed(self, texts: list[str], query: bool) -> list[list[float]]:
        m = self._load()
        vectors = m.query_embed(texts) if query else m.embed(texts, batch_size=32)
        return [_normalise([float(x) for x in v]) for v in vectors]

    async def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        if not texts:
            return []
        return await asyncio.to_thread(self._embed, list(texts), False)

    async def embed_query(self, text: str) -> list[float]:
        return (await asyncio.to_thread(self._embed, [text], True))[0]


_override: Embedder | None = None


def set_embedder(embedder: Embedder | None) -> None:
    global _override
    _override = embedder


def get_embedder() -> Embedder:
    if _override is not None:
        return _override
    s = get_settings()
    return _hash() if s.embedder == "hash" else _fast(s.embedding_model)


@lru_cache(maxsize=1)
def _hash() -> HashEmbedder:
    return HashEmbedder()


@lru_cache(maxsize=2)
def _fast(model: str) -> FastEmbedder:
    return FastEmbedder(model)
