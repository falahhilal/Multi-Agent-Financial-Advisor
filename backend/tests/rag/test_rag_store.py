"""Store metadata, namespace isolation, provider/dimension mismatch, ingest."""

from __future__ import annotations

from datetime import date, datetime, timezone
from pathlib import Path

import pandas as pd
import pytest

from app.rag.embeddings.fake import FakeEmbeddingProvider
from app.rag.ingest.sbp_chunks import (
    NAMESPACE,
    SbpChunk,
    chunk_config_hash,
    citation_for_chunk,
    load_sbp_chunks,
    to_index_records,
)
from app.rag.retrievers import Retriever, retrieve
from app.rag.store import (
    CollectionNotBuiltError,
    IndexRecord,
    ProviderMismatchError,
    UnknownNamespaceError,
    VectorStore,
)
from app.schemas.common import SourceCitation

UTC = timezone.utc
LATE = date(2030, 1, 1)


def test_collection_metadata_records_provider_dimension_and_hash(
    built_store: VectorStore, chunks: list[SbpChunk], provider: FakeEmbeddingProvider
) -> None:
    meta = built_store.collection_metadata(NAMESPACE)
    assert meta["provider"] == provider.name
    assert meta["dimension"] == provider.dimension
    assert meta["chunk_config_hash"] == chunk_config_hash(chunks)


def test_build_report_counts_null_published_at(
    store: VectorStore, chunks: list[SbpChunk], provider: FakeEmbeddingProvider
) -> None:
    report = store.build(NAMESPACE, provider, to_index_records(chunks), "h")
    assert report.indexed == 6
    assert report.not_retrievable_null_published_at == 1


def test_rebuild_is_idempotent(
    built_store: VectorStore, chunks: list[SbpChunk], provider: FakeEmbeddingProvider
) -> None:
    report = built_store.build(
        NAMESPACE, provider, to_index_records(chunks), chunk_config_hash(chunks)
    )
    assert report.indexed == len(chunks)


def test_different_dimension_is_refused(built_store: VectorStore) -> None:
    with pytest.raises(ProviderMismatchError, match="dimension"):
        Retriever(built_store, NAMESPACE, FakeEmbeddingProvider(dimension=16))


def test_different_provider_is_refused(built_store: VectorStore) -> None:
    other = FakeEmbeddingProvider(dimension=32, name="another-model")
    with pytest.raises(ProviderMismatchError, match="provider"):
        retrieve(NAMESPACE, "rate", 3, LATE, store=built_store, provider=other)


def test_unbuilt_and_unknown_namespaces_are_refused(
    built_store: VectorStore, provider: FakeEmbeddingProvider
) -> None:
    with pytest.raises(CollectionNotBuiltError):
        Retriever(built_store, "other_ns", provider)
    with pytest.raises(UnknownNamespaceError):
        Retriever(built_store, "sector_news", provider)


def test_namespaces_are_isolated(
    built_store: VectorStore, provider: FakeEmbeddingProvider
) -> None:
    other_records = [
        IndexRecord(
            record_id="other-1",
            text="The policy rate and inflation were discussed in other news.",
            source_name="Other source",
            published_at=datetime(2019, 1, 1, tzinfo=UTC),
        )
    ]
    built_store.build("other_ns", provider, other_records, "other-hash")

    macro = retrieve(NAMESPACE, "policy rate inflation", 50, LATE,
                     store=built_store, provider=provider)
    other = retrieve("other_ns", "policy rate inflation", 50, LATE,
                     store=built_store, provider=provider)
    assert "other-1" not in {p.passage_id for p in macro.passages}
    assert {p.passage_id for p in other.passages} == {"other-1"}
    assert macro.namespace == NAMESPACE and other.namespace == "other_ns"
    # The macro collection's metadata is untouched by building another namespace.
    assert built_store.collection_metadata(NAMESPACE)["chunk_config_hash"] != "other-hash"


def test_retriever_is_bound_to_its_namespace(
    built_store: VectorStore, provider: FakeEmbeddingProvider
) -> None:
    retriever = Retriever(built_store, NAMESPACE, provider)
    assert retriever.namespace == NAMESPACE
    assert not hasattr(retriever, "_store")
    assert not hasattr(retriever, "_client")


def test_ingest_keeps_chunks_as_they_are(chunks_path: Path, chunks: list[SbpChunk]) -> None:
    frame = pd.read_parquet(chunks_path)
    assert [c.chunk_id for c in chunks] == list(frame["chunk_id"])
    assert [c.text for c in chunks] == list(frame["text"])
    null = [c for c in chunks if c.published_at is None]
    assert [c.chunk_id for c in null] == ["mpc-2020-01-12-p1-c0"]
    assert all(c.published_at.tzinfo is not None for c in chunks if c.published_at)


def test_ingest_rejects_missing_columns(tmp_path: Path) -> None:
    path = tmp_path / "bad.parquet"
    pd.DataFrame({"chunk_id": ["a"], "text": ["x"]}).to_parquet(path)
    with pytest.raises(ValueError, match="missing columns"):
        load_sbp_chunks(path)


def test_citation_for_chunk(chunks: list[SbpChunk]) -> None:
    retrieved_at = datetime(2026, 12, 4, tzinfo=UTC)
    chunk = chunks[0]
    citation = citation_for_chunk(chunk, retrieved_at)
    assert isinstance(citation, SourceCitation)
    assert citation.source_id == chunk.chunk_id
    assert citation.source_name == "SBP mps 2020-01-10"
    assert citation.published_at == chunk.published_at
    assert citation.retrieved_at == retrieved_at
    null_chunk = next(c for c in chunks if c.published_at is None)
    assert citation_for_chunk(null_chunk, retrieved_at).published_at is None


def test_chunk_config_hash_is_order_independent_and_content_sensitive(
    chunks: list[SbpChunk],
) -> None:
    assert chunk_config_hash(chunks) == chunk_config_hash(list(reversed(chunks)))
    changed = [chunks[0].model_copy(update={"text": "different"}), *chunks[1:]]
    assert chunk_config_hash(changed) != chunk_config_hash(chunks)


def test_fake_provider_is_deterministic() -> None:
    a = FakeEmbeddingProvider(dimension=32)
    b = FakeEmbeddingProvider(dimension=32)
    assert a.embed_query("policy rate") == b.embed_query("policy rate")
    assert a.embed_documents(["x", "y"]) == [a.embed_query("x"), a.embed_query("y")]
    assert len(a.embed_query("")) == 32
