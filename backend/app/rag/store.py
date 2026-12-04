"""ChromaDB persistent vector store, one collection per namespace.

Each collection's metadata records the embedding provider name, the vector
dimension and the chunk_config_hash of the corpus it was built from. Opening a
collection for querying with a provider whose name or dimension differs is
refused: vectors from two models are not comparable.

Records carry point-in-time metadata: ``has_published_at`` and
``published_at_ts`` (UTC epoch seconds, -1 when unknown). Records with no
publication time are indexed (so the count is visible) but are never
retrievable; see ``retrievers.py``.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import TYPE_CHECKING, Union

from .embeddings.base import EmbeddingProvider

if TYPE_CHECKING:
    from chromadb.api import ClientAPI
    from chromadb.api.models.Collection import Collection

REPO_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_PERSIST_DIR = REPO_ROOT / "data" / "rag" / "chroma"
DEFAULT_NAMESPACES: tuple[str, ...] = ("macro_sbp",)
NULL_TIMESTAMP = -1

MetadataValue = Union[str, int, float, bool]


class StoreError(RuntimeError):
    """Base class for vector store errors."""


class UnknownNamespaceError(StoreError):
    """The namespace is not registered with this store."""


class CollectionNotBuiltError(StoreError):
    """No collection has been built for the namespace yet."""


class ProviderMismatchError(StoreError):
    """The collection was built with a different provider or dimension."""


@dataclass(frozen=True)
class IndexRecord:
    """One passage to index. ``record_id`` becomes the passage id."""

    record_id: str
    text: str
    source_name: str
    published_at: datetime | None
    url: str | None = None
    extra: Mapping[str, MetadataValue] = field(default_factory=dict)


@dataclass(frozen=True)
class BuildReport:
    namespace: str
    provider: str
    dimension: int
    chunk_config_hash: str
    indexed: int
    not_retrievable_null_published_at: int


@dataclass(frozen=True)
class StoredPassage:
    record_id: str
    text: str
    embedding: tuple[float, ...]
    metadata: Mapping[str, MetadataValue]


def _utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        raise ValueError("published_at must be timezone-aware (UTC)")
    return value.astimezone(timezone.utc)


def _record_metadata(namespace: str, record: IndexRecord) -> dict[str, MetadataValue]:
    reserved = {"namespace", "source_id", "source_name", "url", "published_at_iso",
                "published_at_ts", "has_published_at"}
    clash = reserved.intersection(record.extra)
    if clash:
        raise ValueError(f"extra metadata uses reserved keys: {sorted(clash)}")
    published = _utc(record.published_at) if record.published_at is not None else None
    metadata: dict[str, MetadataValue] = {
        "namespace": namespace,
        "source_id": record.record_id,
        "source_name": record.source_name,
        "url": record.url or "",
        "has_published_at": published is not None,
        "published_at_iso": published.isoformat() if published else "",
        "published_at_ts": int(published.timestamp()) if published else NULL_TIMESTAMP,
    }
    metadata.update(record.extra)
    return metadata


class NamespaceCollection:
    """Read-only handle on exactly one namespace's collection."""

    def __init__(self, namespace: str, collection: Collection) -> None:
        self._namespace = namespace
        self._collection = collection

    @property
    def namespace(self) -> str:
        return self._namespace

    def fetch_published_before(self, cutoff_ts: int) -> list[StoredPassage]:
        """All passages of this namespace with a known publication time
        strictly earlier than ``cutoff_ts`` (UTC epoch seconds)."""
        result = self._collection.get(
            where={
                "$and": [
                    {"namespace": {"$eq": self._namespace}},
                    {"has_published_at": {"$eq": True}},
                    {"published_at_ts": {"$lt": cutoff_ts}},
                ]
            },
            include=["embeddings", "documents", "metadatas"],
        )
        ids = list(result["ids"])
        documents = result.get("documents")
        metadatas = result.get("metadatas")
        embeddings = result.get("embeddings")
        if not ids:
            return []
        if documents is None or metadatas is None or embeddings is None:
            raise StoreError("collection returned incomplete records")
        return [
            StoredPassage(
                record_id=record_id,
                text=str(text),
                embedding=tuple(float(v) for v in vector),
                metadata=dict(metadata),
            )
            for record_id, text, metadata, vector in zip(
                ids, documents, metadatas, embeddings
            )
        ]


class VectorStore:
    """Persistent ChromaDB store. Namespaces must be registered up front."""

    def __init__(
        self,
        persist_dir: Path | None = None,
        namespaces: Iterable[str] = DEFAULT_NAMESPACES,
    ) -> None:
        import chromadb
        from chromadb.config import Settings

        self._persist_dir = Path(persist_dir) if persist_dir else DEFAULT_PERSIST_DIR
        self._persist_dir.mkdir(parents=True, exist_ok=True)
        self._namespaces = frozenset(namespaces)
        self._client: ClientAPI = chromadb.PersistentClient(
            path=str(self._persist_dir),
            settings=Settings(anonymized_telemetry=False),
        )

    @property
    def persist_dir(self) -> Path:
        return self._persist_dir

    @property
    def namespaces(self) -> frozenset[str]:
        return self._namespaces

    def _check_namespace(self, namespace: str) -> None:
        if namespace not in self._namespaces:
            raise UnknownNamespaceError(
                f"namespace {namespace!r} is not registered; "
                f"known: {sorted(self._namespaces)}"
            )

    def _existing(self) -> set[str]:
        return {getattr(c, "name", c) for c in self._client.list_collections()}

    def build(
        self,
        namespace: str,
        provider: EmbeddingProvider,
        records: Sequence[IndexRecord],
        chunk_config_hash: str,
        batch_size: int = 128,
    ) -> BuildReport:
        """Drop and rebuild the namespace's collection from ``records``."""
        self._check_namespace(namespace)
        ids = [r.record_id for r in records]
        if len(set(ids)) != len(ids):
            raise ValueError("record ids must be unique")
        if any(not r.text.strip() for r in records):
            raise ValueError("records must have non-empty text")

        dimension = provider.dimension
        if namespace in self._existing():
            self._client.delete_collection(namespace)
        collection = self._client.create_collection(
            name=namespace,
            metadata={
                "namespace": namespace,
                "provider": provider.name,
                "dimension": dimension,
                "chunk_config_hash": chunk_config_hash,
            },
            embedding_function=None,
        )
        for start in range(0, len(records), batch_size):
            batch = records[start : start + batch_size]
            vectors = provider.embed_documents([r.text for r in batch])
            if len(vectors) != len(batch):
                raise StoreError("provider returned the wrong number of vectors")
            if any(len(v) != dimension for v in vectors):
                raise ProviderMismatchError(
                    f"provider {provider.name} returned a vector whose length "
                    f"is not {dimension}"
                )
            collection.add(
                ids=[r.record_id for r in batch],
                documents=[r.text for r in batch],
                embeddings=vectors,
                metadatas=[_record_metadata(namespace, r) for r in batch],
            )
        return BuildReport(
            namespace=namespace,
            provider=provider.name,
            dimension=dimension,
            chunk_config_hash=chunk_config_hash,
            indexed=collection.count(),
            not_retrievable_null_published_at=sum(
                1 for r in records if r.published_at is None
            ),
        )

    def collection_metadata(self, namespace: str) -> dict[str, MetadataValue]:
        self._check_namespace(namespace)
        if namespace not in self._existing():
            raise CollectionNotBuiltError(f"namespace {namespace!r} has not been built")
        collection = self._client.get_collection(namespace, embedding_function=None)
        return dict(collection.metadata or {})

    def open(self, namespace: str, provider: EmbeddingProvider) -> NamespaceCollection:
        """Open a namespace for querying with ``provider``; refuse a mismatch."""
        metadata = self.collection_metadata(namespace)
        built_with = metadata.get("provider")
        built_dimension = metadata.get("dimension")
        if built_with != provider.name:
            raise ProviderMismatchError(
                f"namespace {namespace!r} was built with provider {built_with!r}, "
                f"not {provider.name!r}"
            )
        if built_dimension != provider.dimension:
            raise ProviderMismatchError(
                f"namespace {namespace!r} was built with dimension "
                f"{built_dimension!r}, not {provider.dimension}"
            )
        collection = self._client.get_collection(namespace, embedding_function=None)
        return NamespaceCollection(namespace, collection)
