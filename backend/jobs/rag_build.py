"""Build the ``macro_sbp`` vector collection from the processed SBP chunks.

Rerunnable: the namespace's collection is dropped and rebuilt each run, so a
second run with the same chunks and provider gives the same collection.
The chunks are indexed exactly as they are in the parquet (no re-chunking).

Chunks whose ``published_at`` is null are indexed but can never be retrieved
(Rule 6); the script reports how many there are, by document type.

Run from backend/:
    python -m jobs.rag_build --provider sentence
    python -m jobs.rag_build --provider finbert
    python -m jobs.rag_build --provider fake      # offline smoke build

The sentence and finbert providers download their model on first use.
"""

from __future__ import annotations

import argparse
from collections import Counter
from pathlib import Path

from app.rag.embeddings.base import EmbeddingProvider
from app.rag.embeddings.fake import FakeEmbeddingProvider
from app.rag.ingest.sbp_chunks import (
    DEFAULT_CHUNKS_PATH,
    NAMESPACE,
    chunk_config_hash,
    load_sbp_chunks,
    to_index_records,
)
from app.rag.store import DEFAULT_PERSIST_DIR, VectorStore

PROVIDERS = ("sentence", "finbert", "fake")


def make_provider(kind: str) -> EmbeddingProvider:
    if kind == "sentence":
        from app.rag.embeddings.sentence import SentenceTransformerProvider

        return SentenceTransformerProvider()
    if kind == "finbert":
        from app.rag.embeddings.finbert import FinBertProvider

        return FinBertProvider()
    if kind == "fake":
        return FakeEmbeddingProvider()
    raise ValueError(f"unknown provider {kind!r}; choose from {PROVIDERS}")


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--provider", choices=PROVIDERS, required=True)
    parser.add_argument("--chunks", type=Path, default=DEFAULT_CHUNKS_PATH)
    parser.add_argument("--persist-dir", type=Path, default=DEFAULT_PERSIST_DIR)
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    chunks = load_sbp_chunks(args.chunks)
    config_hash = chunk_config_hash(chunks)
    provider = make_provider(args.provider)
    store = VectorStore(persist_dir=args.persist_dir, namespaces=(NAMESPACE,))
    report = store.build(NAMESPACE, provider, to_index_records(chunks), config_hash)

    null_by_type = Counter(c.doc_type for c in chunks if c.published_at is None)
    print(f"chunks file:        {args.chunks}")
    print(f"store:              {store.persist_dir} (namespace {report.namespace})")
    print(f"provider:           {report.provider} (dimension {report.dimension})")
    print(f"chunk_config_hash:  {report.chunk_config_hash}")
    print(f"chunks read:        {len(chunks)}")
    print(f"chunks indexed:     {report.indexed}")
    print(
        "not retrievable (published_at is null): "
        f"{report.not_retrievable_null_published_at}"
    )
    for doc_type, count in sorted(null_by_type.items()):
        print(f"  {doc_type}: {count}")
    print(f"retrievable:        {report.indexed - report.not_retrievable_null_published_at}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
