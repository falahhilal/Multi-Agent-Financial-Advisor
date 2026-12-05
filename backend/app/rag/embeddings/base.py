"""The ``EmbeddingProvider`` interface.

Every embedding used by the store or a retriever goes through this interface,
so the model is swappable and recorded. ``name`` must identify the model (and
revision, where pinned) unambiguously: the store writes it into collection
metadata and refuses to query a collection built by a different provider.
"""

from __future__ import annotations

from abc import ABC, abstractmethod


class EmbeddingProvider(ABC):
    """Turns text into fixed-length float vectors."""

    @property
    @abstractmethod
    def name(self) -> str:
        """Stable identifier of the model behind this provider."""

    @property
    @abstractmethod
    def dimension(self) -> int:
        """Length of every vector this provider returns."""

    @abstractmethod
    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        """Embed passages for indexing. Returns one vector per input, in order."""

    @abstractmethod
    def embed_query(self, text: str) -> list[float]:
        """Embed a search query."""
