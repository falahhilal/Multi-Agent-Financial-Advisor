"""Embedding providers. Concrete providers that need model downloads
(``sentence``, ``finbert``) import their heavy dependencies lazily, so
importing this package never loads a model."""

from .base import EmbeddingProvider
from .fake import FakeEmbeddingProvider

__all__ = ["EmbeddingProvider", "FakeEmbeddingProvider"]
