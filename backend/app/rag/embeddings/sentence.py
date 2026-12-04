"""sentence-transformers embedding provider.

The model is loaded lazily on first use, so constructing the provider (or
reading ``name``) never downloads anything. Vectors are L2-normalised.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from .base import EmbeddingProvider

if TYPE_CHECKING:
    from sentence_transformers import SentenceTransformer

# Provisional default, ADR-0002 decides. Chosen only as a small, widely used
# baseline; the retrieval evaluation (recall@k, MRR) replaces it.
MODEL_NAME = "sentence-transformers/all-MiniLM-L6-v2"


class SentenceTransformerProvider(EmbeddingProvider):
    def __init__(
        self,
        model_name: str = MODEL_NAME,
        device: str | None = None,
        batch_size: int = 32,
    ) -> None:
        self._model_name = model_name
        self._device = device
        self._batch_size = batch_size
        self._model: SentenceTransformer | None = None

    def _load(self) -> SentenceTransformer:
        if self._model is None:
            from sentence_transformers import SentenceTransformer

            self._model = SentenceTransformer(self._model_name, device=self._device)
        return self._model

    @property
    def name(self) -> str:
        return f"sentence-transformers:{self._model_name}"

    @property
    def dimension(self) -> int:
        dimension = self._load().get_sentence_embedding_dimension()
        if dimension is None:
            raise RuntimeError(f"{self._model_name} does not report a dimension")
        return int(dimension)

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        vectors = self._load().encode(
            texts,
            batch_size=self._batch_size,
            normalize_embeddings=True,
            convert_to_numpy=True,
            show_progress_bar=False,
        )
        return [[float(v) for v in row] for row in vectors]

    def embed_query(self, text: str) -> list[float]:
        return self.embed_documents([text])[0]
