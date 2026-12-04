"""Point-in-time, namespace-bound retrieval.

Rule 6: ``as_of`` is required. A passage is returned only if its
``published_at`` is known and falls on or before the end of the ``as_of`` day
in UTC (strictly before 00:00 UTC of the next day). A passage with no
``published_at`` is never returned; its date is never guessed.

Ranking is an exact cosine scan over the passages visible at ``as_of``, ties
broken by passage id, so results are deterministic. A ``Retriever`` holds a
handle on one namespace only and cannot reach another.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone

from app.schemas.common import RetrievedPassage, SourceCitation

from .embeddings.base import EmbeddingProvider
from .store import NamespaceCollection, StoreError, StoredPassage, VectorStore


@dataclass(frozen=True)
class RetrievalResult:
    """Passages in rank order, with one citation and score per passage.
    ``passages[i].source_citation_id == citations[i].source_id``."""

    namespace: str
    as_of: date
    passages: list[RetrievedPassage]
    citations: list[SourceCitation]
    scores: list[float]


def as_of_cutoff(as_of: date) -> datetime:
    """Exclusive upper bound: 00:00 UTC on the day after ``as_of``."""
    if isinstance(as_of, datetime) or not isinstance(as_of, date):
        raise TypeError("as_of must be a datetime.date (not a datetime)")
    return datetime.combine(as_of + timedelta(days=1), time.min, tzinfo=timezone.utc)


def _normalise(vector: list[float] | tuple[float, ...]) -> list[float]:
    norm = math.sqrt(sum(v * v for v in vector))
    if norm == 0.0:
        return [0.0 for _ in vector]
    return [v / norm for v in vector]


def _citation(stored: StoredPassage, retrieved_at: datetime) -> SourceCitation:
    meta = stored.metadata
    url = str(meta.get("url") or "") or None
    return SourceCitation(
        source_id=str(meta["source_id"]),
        source_name=str(meta["source_name"]),
        url=url,
        published_at=datetime.fromisoformat(str(meta["published_at_iso"])),
        retrieved_at=retrieved_at,
    )


class Retriever:
    """Retriever bound to a single namespace."""

    def __init__(
        self, store: VectorStore, namespace: str, provider: EmbeddingProvider
    ) -> None:
        self._collection: NamespaceCollection = store.open(namespace, provider)
        self._provider = provider

    @property
    def namespace(self) -> str:
        return self._collection.namespace

    def retrieve(
        self,
        query: str,
        k: int,
        as_of: date,
        retrieved_at: datetime | None = None,
    ) -> RetrievalResult:
        if not isinstance(query, str) or not query.strip():
            raise ValueError("query must be a non-empty string")
        if isinstance(k, bool) or not isinstance(k, int) or k < 1:
            raise ValueError("k must be a positive integer")
        cutoff = as_of_cutoff(as_of)
        if retrieved_at is None:
            retrieved_at = datetime.now(timezone.utc)
        elif retrieved_at.tzinfo is None:
            raise ValueError("retrieved_at must be timezone-aware")

        visible = self._collection.fetch_published_before(int(cutoff.timestamp()))
        for stored in visible:
            if stored.metadata.get("namespace") != self.namespace:
                raise StoreError(f"passage {stored.record_id} is not in {self.namespace}")
            published = datetime.fromisoformat(str(stored.metadata["published_at_iso"]))
            if published >= cutoff:
                raise StoreError(f"passage {stored.record_id} is after as_of")

        query_vector = _normalise(self._provider.embed_query(query))
        scored = []
        for stored in visible:
            doc_vector = _normalise(stored.embedding)
            if len(doc_vector) != len(query_vector):
                raise StoreError("stored vector dimension differs from the query")
            score = sum(a * b for a, b in zip(query_vector, doc_vector))
            scored.append((round(score, 12), stored))
        scored.sort(key=lambda pair: (-pair[0], pair[1].record_id))
        top = scored[:k]

        return RetrievalResult(
            namespace=self.namespace,
            as_of=as_of,
            passages=[
                RetrievedPassage(
                    passage_id=stored.record_id,
                    text=stored.text,
                    source_citation_id=str(stored.metadata["source_id"]),
                )
                for _, stored in top
            ],
            citations=[_citation(stored, retrieved_at) for _, stored in top],
            scores=[score for score, _ in top],
        )


def retrieve(
    namespace: str,
    query: str,
    k: int,
    as_of: date,
    *,
    store: VectorStore,
    provider: EmbeddingProvider,
    retrieved_at: datetime | None = None,
) -> RetrievalResult:
    """Retrieve the top ``k`` passages of ``namespace`` visible at ``as_of``."""
    return Retriever(store, namespace, provider).retrieve(
        query, k, as_of, retrieved_at=retrieved_at
    )
