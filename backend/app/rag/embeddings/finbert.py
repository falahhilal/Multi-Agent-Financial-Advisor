"""FinBERT embedding provider: mean-pooled last hidden state of ProsusAI/finbert.

FinBERT is a sentiment classifier, not a trained sentence encoder; it is here
as a candidate for the ADR-0002 retrieval comparison, not as a default.
The model is loaded lazily on first use and pinned to a revision (the same
revision the news sentiment job pins). Vectors are mean-pooled over
non-padding tokens and L2-normalised. Model licence: CC BY-NC-SA 4.0.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from .base import EmbeddingProvider

if TYPE_CHECKING:
    from transformers import PreTrainedModel, PreTrainedTokenizerBase

MODEL_NAME = "ProsusAI/finbert"
MODEL_REVISION = "0bc2ac10dda6929bcb1f77ccc43c7ec5c424f031"
MAX_TOKENS = 512


class FinBertProvider(EmbeddingProvider):
    def __init__(self, device: str | None = None, batch_size: int = 16) -> None:
        self._device = device or "cpu"
        self._batch_size = batch_size
        self._tokenizer: PreTrainedTokenizerBase | None = None
        self._model: PreTrainedModel | None = None

    def _load(self) -> tuple[PreTrainedTokenizerBase, PreTrainedModel]:
        if self._tokenizer is None or self._model is None:
            from transformers import AutoModel, AutoTokenizer

            self._tokenizer = AutoTokenizer.from_pretrained(
                MODEL_NAME, revision=MODEL_REVISION
            )
            model = AutoModel.from_pretrained(MODEL_NAME, revision=MODEL_REVISION)
            model.eval()
            model.to(self._device)
            self._model = model
        return self._tokenizer, self._model

    @property
    def name(self) -> str:
        return f"finbert-meanpool:{MODEL_NAME}@{MODEL_REVISION[:8]}"

    @property
    def dimension(self) -> int:
        _, model = self._load()
        return int(model.config.hidden_size)

    def _embed_batch(self, texts: list[str]) -> list[list[float]]:
        import torch

        tokenizer, model = self._load()
        encoded: Any = tokenizer(
            texts,
            padding=True,
            truncation=True,
            max_length=MAX_TOKENS,
            return_tensors="pt",
        )
        encoded = {key: value.to(self._device) for key, value in encoded.items()}
        with torch.no_grad():
            hidden = model(**encoded).last_hidden_state
        mask = encoded["attention_mask"].unsqueeze(-1).to(hidden.dtype)
        pooled = (hidden * mask).sum(dim=1) / mask.sum(dim=1).clamp(min=1e-9)
        normalised = torch.nn.functional.normalize(pooled, p=2, dim=1)
        return [[float(v) for v in row] for row in normalised.cpu().tolist()]

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        vectors: list[list[float]] = []
        for start in range(0, len(texts), self._batch_size):
            vectors.extend(self._embed_batch(texts[start : start + self._batch_size]))
        return vectors

    def embed_query(self, text: str) -> list[float]:
        return self._embed_batch([text])[0]
