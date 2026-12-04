"""Retrieval-augmented generation over committed document chunks.

Layout:
- ``embeddings/``: the ``EmbeddingProvider`` interface and its implementations.
  Embedding model names appear only in that package (ADR-0002 decides the
  model; the current defaults are provisional).
- ``ingest/``: readers that turn processed chunk files into typed records and
  source citations. Nothing here re-chunks a document.
- ``store.py``: the ChromaDB persistent store, one collection per namespace.
- ``retrievers.py``: point-in-time, namespace-bound retrieval (Rule 6).

This package handles market documents only. It has no knowledge of any
investor and imports nothing from the agent or orchestration packages.
"""
