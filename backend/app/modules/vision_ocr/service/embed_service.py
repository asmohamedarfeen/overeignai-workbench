"""Local embedding service communicating strictly with local Ollama."""

from __future__ import annotations

import logging
from functools import lru_cache
from typing import Any

import httpx

from app.core.config import get_settings
from app.core.egress_monitor import get_egress_monitor
from app.modules.vision_ocr.schemas.ocr_schema import EmbedResponse

logger = logging.getLogger(__name__)


class EmbeddingService:
    """Async embedding client for local Ollama (`nomic-embed-text`)."""

    def __init__(self, timeout_seconds: float = 30.0) -> None:
        self._timeout_seconds = timeout_seconds

    async def embed(
        self,
        texts: list[str],
        model: str = "nomic-embed-text",
    ) -> EmbedResponse:
        """Generate embeddings for a list of texts via local Ollama."""
        if not texts:
            return EmbedResponse(model=model, dimensions=0, embeddings=[])

        settings = get_settings()
        url = f"{settings.ollama_base_url.rstrip('/')}/embeddings"

        egress_monitor = get_egress_monitor()
        egress_monitor.assert_local_url(url)
        egress_monitor.record_local_call(url)

        payload: dict[str, Any] = {"model": model, "input": texts}
        async with httpx.AsyncClient(timeout=self._timeout_seconds) as client:
            response = await client.post(url, json=payload)
            response.raise_for_status()
            data = response.json()

        embeddings = self._extract_embeddings(data)
        dimensions = len(embeddings[0]) if embeddings else 0
        logger.info(
            "Generated %d embeddings via %s (dim=%d)",
            len(embeddings),
            model,
            dimensions,
        )
        return EmbedResponse(
            model=str(data.get("model") or model),
            dimensions=dimensions,
            embeddings=embeddings,
        )

    @staticmethod
    def _extract_embeddings(data: dict[str, Any]) -> list[list[float]]:
        """Parse OpenAI-compatible `/v1/embeddings` or native Ollama responses."""
        if "data" in data and isinstance(data["data"], list):
            items = sorted(
                data["data"],
                key=lambda item: int(item.get("index", 0)),
            )
            return [
                [float(v) for v in item["embedding"]]
                for item in items
                if isinstance(item, dict) and "embedding" in item
            ]

        if "embedding" in data and isinstance(data["embedding"], list):
            return [[float(v) for v in data["embedding"]]]

        raise ValueError("Unexpected embedding response format from local Ollama")


@lru_cache(maxsize=1)
def get_embedding_service() -> EmbeddingService:
    """Return a singleton EmbeddingService instance."""
    return EmbeddingService()
