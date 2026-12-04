"""Offline fixtures: a tiny synthetic chunk parquet and a store built with the
fake provider. No model download, no real SBP data."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
import pytest

from app.rag.embeddings.fake import FakeEmbeddingProvider
from app.rag.ingest.sbp_chunks import (
    NAMESPACE,
    SbpChunk,
    chunk_config_hash,
    load_sbp_chunks,
    to_index_records,
)
from app.rag.store import VectorStore

UTC = timezone.utc

# chunk_id, doc_type, event_date, published_at (UTC or None), text
ROWS = [
    ("mps-2020-01-10-p1-c0", "mps", "2020-01-10",
     datetime(2020, 1, 10, 10, 0, tzinfo=UTC),
     "The policy rate was kept unchanged as inflation eased."),
    ("mps-2020-01-15-p1-c0", "mps", "2020-01-15",
     datetime(2020, 1, 15, 0, 0, 0, tzinfo=UTC),
     "Inflation expectations remain elevated and the policy rate stays."),
    ("mps-2020-01-15-p2-c0", "mps", "2020-01-15",
     datetime(2020, 1, 15, 23, 59, 59, tzinfo=UTC),
     "Current account deficit narrowed and reserves improved."),
    ("mps-2020-01-16-p1-c0", "mps", "2020-01-16",
     datetime(2020, 1, 16, 0, 0, 0, tzinfo=UTC),
     "The policy rate was raised to contain inflation."),
    ("mpc-2020-01-12-p1-c0", "mpc_minutes", "2020-01-12", None,
     "Members discussed the policy rate and inflation outlook."),
    ("mps-2019-12-01-p1-c0", "mps", "2019-12-01",
     datetime(2019, 12, 1, 9, 30, tzinfo=UTC),
     "Fiscal consolidation continued and the exchange rate stabilised."),
]


def write_chunks(path: Path, rows: list[tuple] = ROWS) -> Path:
    frame = pd.DataFrame(
        {
            "chunk_id": [r[0] for r in rows],
            "doc_id": [r[0].rsplit("-p", 1)[0] for r in rows],
            "doc_type": [r[1] for r in rows],
            "event_date": pd.to_datetime([r[2] for r in rows]).date,
            "published_at": pd.to_datetime([r[3] for r in rows], utc=True),
            "published_at_basis": ["synthetic" if r[3] else None for r in rows],
            "pdf_page": [1 for _ in rows],
            "section_heading": ["Synthetic" for _ in rows],
            "text": [r[4] for r in rows],
            "source_file": [f"{r[0]}.pdf" for r in rows],
            "file_sha256": ["0" * 64 for _ in rows],
            "extra_column": ["ignored" for _ in rows],
        }
    )
    frame.to_parquet(path, index=False)
    return path


@pytest.fixture
def chunks_path(tmp_path: Path) -> Path:
    return write_chunks(tmp_path / "chunks.parquet")


@pytest.fixture
def chunks(chunks_path: Path) -> list[SbpChunk]:
    return load_sbp_chunks(chunks_path)


@pytest.fixture
def provider() -> FakeEmbeddingProvider:
    return FakeEmbeddingProvider(dimension=32)


@pytest.fixture
def store(tmp_path: Path) -> VectorStore:
    return VectorStore(persist_dir=tmp_path / "chroma", namespaces=(NAMESPACE, "other_ns"))


@pytest.fixture
def built_store(
    store: VectorStore, chunks: list[SbpChunk], provider: FakeEmbeddingProvider
) -> VectorStore:
    store.build(NAMESPACE, provider, to_index_records(chunks), chunk_config_hash(chunks))
    return store
