"""Deterministic, download-free embedding provider for tests.

Each lower-cased alphanumeric token is hashed with SHA-256 to one coordinate
and a sign; the vector is the L2-normalised sum. Texts that share words
therefore score higher against each other, which lets tests assert rankings
without any model. Not for production or experiments.
"""

from __future__ import annotations

import hashlib
import math
import re

from .base import EmbeddingProvider

FAKE_PROVIDER_NAME = "fake-hash-v1"
_TOKEN = re.compile(r"[a-z0-9]+")


class FakeEmbeddingProvider(EmbeddingProvider):
    def __init__(self, dimension: int = 32, name: str = FAKE_PROVIDER_NAME) -> None:
        if dimension < 1:
            raise ValueError("dimension must be at least 1")
        self._dimension = dimension
        self._name = name

    @property
    def name(self) -> str:
        return self._name

    @property
    def dimension(self) -> int:
        return self._dimension

    def _embed(self, text: str) -> list[float]:
        vector = [0.0] * self._dimension
        for token in _TOKEN.findall(text.lower()):
            digest = hashlib.sha256(token.encode("utf-8")).digest()
            index = int.from_bytes(digest[:4], "big") % self._dimension
            vector[index] += 1.0 if digest[4] & 1 else -1.0
        norm = math.sqrt(sum(v * v for v in vector))
        if norm == 0.0:
            vector[0] = 1.0
            return vector
        return [v / norm for v in vector]

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [self._embed(text) for text in texts]

    def embed_query(self, text: str) -> list[float]:
        return self._embed(text)
