"""Embedding provider abstraction.

Default = local sentence-transformers (free, private, ~470MB model loaded vào RAM).
Override = OpenAI text-embedding-3-small (cần OPENAI_API_KEY, truncate về 384d).

Cả 2 đều output `embedding_dim` = 384 → schema không đổi khi swap.
"""

from __future__ import annotations

import asyncio
from typing import Protocol

import structlog

from app.config import settings

log = structlog.get_logger()


class EmbeddingProvider(Protocol):
    @property
    def dim(self) -> int: ...

    async def embed(self, text: str) -> list[float]: ...


class LocalEmbedding:
    """sentence-transformers paraphrase-multilingual-MiniLM-L12-v2 — 384d."""

    _model = None

    def __init__(self) -> None:
        # Lazy load — model ~470MB, để startup nhanh, load lần đầu khi cần
        pass

    @classmethod
    def _ensure_loaded(cls):
        if cls._model is None:
            from sentence_transformers import SentenceTransformer

            log.info("loading_embedding_model", model=settings.embedding_model)
            cls._model = SentenceTransformer(settings.embedding_model)
            log.info("embedding_model_loaded")
        return cls._model

    @property
    def dim(self) -> int:
        return settings.embedding_dim

    async def embed(self, text: str) -> list[float]:
        model = self._ensure_loaded()
        vec = await asyncio.to_thread(
            lambda: model.encode([text], normalize_embeddings=True)[0]
        )
        return vec.tolist()


class OpenAIEmbedding:
    """OpenAI text-embedding-3-small với dimensions=384 (truncate)."""

    def __init__(self) -> None:
        from openai import AsyncOpenAI

        if not settings.openai_api_key:
            raise RuntimeError("EMBEDDING_PROVIDER=openai cần OPENAI_API_KEY")
        self._client = AsyncOpenAI(api_key=settings.openai_api_key)
        self._model = "text-embedding-3-small"

    @property
    def dim(self) -> int:
        return settings.embedding_dim

    async def embed(self, text: str) -> list[float]:
        resp = await self._client.embeddings.create(
            model=self._model,
            input=text,
            dimensions=settings.embedding_dim,
        )
        return resp.data[0].embedding


_provider: EmbeddingProvider | None = None


def get_embedder() -> EmbeddingProvider:
    global _provider
    if _provider is None:
        kind = settings.embedding_provider.lower()
        if kind == "openai":
            _provider = OpenAIEmbedding()
        elif kind == "local":
            _provider = LocalEmbedding()
        else:
            raise ValueError(f"Unknown EMBEDDING_PROVIDER={kind}")
    return _provider
