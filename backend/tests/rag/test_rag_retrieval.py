"""Rule 6 point-in-time retrieval, k, determinism, ids and citations."""

from __future__ import annotations

from datetime import date, datetime, timezone

import pytest

from app.rag.embeddings.fake import FakeEmbeddingProvider
from app.rag.ingest.sbp_chunks import NAMESPACE, SbpChunk
from app.rag.retrievers import Retriever, as_of_cutoff, retrieve
from app.rag.store import VectorStore
from app.schemas.common import RetrievedPassage, SourceCitation

RETRIEVED_AT = datetime(2026, 12, 4, 12, 0, tzinfo=timezone.utc)
QUERY = "policy rate inflation"


def _ids(store: VectorStore, provider: FakeEmbeddingProvider, as_of: date, k: int = 50) -> set[str]:
    result = retrieve(NAMESPACE, QUERY, k, as_of, store=store, provider=provider,
                      retrieved_at=RETRIEVED_AT)
    return {p.passage_id for p in result.passages}


def test_as_of_excludes_later_and_null_includes_same_day(
    built_store: VectorStore, provider: FakeEmbeddingProvider
) -> None:
    ids = _ids(built_store, provider, date(2020, 1, 15))
    assert ids == {
        "mps-2019-12-01-p1-c0",
        "mps-2020-01-10-p1-c0",
        "mps-2020-01-15-p1-c0",  # 00:00:00 UTC on the as_of day
        "mps-2020-01-15-p2-c0",  # 23:59:59 UTC on the as_of day
    }
    assert "mps-2020-01-16-p1-c0" not in ids  # published the next day
    assert "mpc-2020-01-12-p1-c0" not in ids  # null published_at


def test_null_published_at_is_never_returned_even_far_later(
    built_store: VectorStore, provider: FakeEmbeddingProvider
) -> None:
    ids = _ids(built_store, provider, date(2030, 1, 1))
    assert "mpc-2020-01-12-p1-c0" not in ids
    assert len(ids) == 5


def test_nothing_visible_before_first_publication(
    built_store: VectorStore, provider: FakeEmbeddingProvider
) -> None:
    assert _ids(built_store, provider, date(2019, 11, 30)) == set()


def test_as_of_is_required_and_must_be_a_date(
    built_store: VectorStore, provider: FakeEmbeddingProvider
) -> None:
    retriever = Retriever(built_store, NAMESPACE, provider)
    with pytest.raises(TypeError):
        retriever.retrieve(QUERY, 3)  # type: ignore[call-arg]
    with pytest.raises(TypeError):
        retriever.retrieve(QUERY, 3, None)  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        retriever.retrieve(QUERY, 3, datetime(2020, 1, 15, tzinfo=timezone.utc))


def test_cutoff_is_start_of_next_utc_day() -> None:
    assert as_of_cutoff(date(2020, 1, 15)) == datetime(2020, 1, 16, tzinfo=timezone.utc)


@pytest.mark.parametrize("k", [1, 2, 3])
def test_k_is_respected(
    built_store: VectorStore, provider: FakeEmbeddingProvider, k: int
) -> None:
    result = retrieve(NAMESPACE, QUERY, k, date(2030, 1, 1), store=built_store,
                      provider=provider, retrieved_at=RETRIEVED_AT)
    assert len(result.passages) == k
    assert len(result.citations) == k
    assert len(result.scores) == k


def test_k_larger_than_visible_returns_all_visible(
    built_store: VectorStore, provider: FakeEmbeddingProvider
) -> None:
    result = retrieve(NAMESPACE, QUERY, 100, date(2020, 1, 15), store=built_store,
                      provider=provider, retrieved_at=RETRIEVED_AT)
    assert len(result.passages) == 4


@pytest.mark.parametrize("k", [0, -1, True])
def test_invalid_k_rejected(
    built_store: VectorStore, provider: FakeEmbeddingProvider, k: int
) -> None:
    with pytest.raises(ValueError):
        retrieve(NAMESPACE, QUERY, k, date(2030, 1, 1), store=built_store, provider=provider)


def test_results_are_deterministic_and_ranked(
    built_store: VectorStore, provider: FakeEmbeddingProvider
) -> None:
    runs = [
        retrieve(NAMESPACE, QUERY, 5, date(2030, 1, 1), store=built_store,
                 provider=FakeEmbeddingProvider(dimension=32), retrieved_at=RETRIEVED_AT)
        for _ in range(3)
    ]
    assert all(r.passages == runs[0].passages for r in runs)
    assert all(r.citations == runs[0].citations for r in runs)
    assert all(r.scores == runs[0].scores for r in runs)
    assert runs[0].scores == sorted(runs[0].scores, reverse=True)
    # A passage sharing three query words outranks one sharing none.
    ids = [p.passage_id for p in runs[0].passages]
    assert ids.index("mps-2020-01-16-p1-c0") < ids.index("mps-2019-12-01-p1-c0")


def test_passage_ids_are_real_chunk_ids_with_their_text(
    built_store: VectorStore, provider: FakeEmbeddingProvider, chunks: list[SbpChunk]
) -> None:
    by_id = {c.chunk_id: c for c in chunks}
    result = retrieve(NAMESPACE, QUERY, 10, date(2030, 1, 1), store=built_store,
                      provider=provider, retrieved_at=RETRIEVED_AT)
    for passage in result.passages:
        assert isinstance(passage, RetrievedPassage)
        assert passage.passage_id in by_id
        assert passage.text == by_id[passage.passage_id].text
        assert passage.source_citation_id == passage.passage_id


def test_citations_are_valid_and_match_chunks(
    built_store: VectorStore, provider: FakeEmbeddingProvider, chunks: list[SbpChunk]
) -> None:
    by_id = {c.chunk_id: c for c in chunks}
    result = retrieve(NAMESPACE, QUERY, 10, date(2030, 1, 1), store=built_store,
                      provider=provider, retrieved_at=RETRIEVED_AT)
    for passage, citation in zip(result.passages, result.citations):
        assert isinstance(citation, SourceCitation)
        SourceCitation.model_validate(citation.model_dump())
        chunk = by_id[citation.source_id]
        assert citation.source_id == passage.source_citation_id
        assert citation.source_name == f"SBP {chunk.doc_type} {chunk.event_date}"
        assert citation.published_at == chunk.published_at
        assert citation.published_at is not None
        assert citation.published_at.tzinfo is not None
        assert citation.retrieved_at == RETRIEVED_AT
        assert citation.url is None
