"""Local embedding service communicating strictly with local Ollama."""

from __future__ import annotations

import logging
from functools import lru_cache
from typing import Any, Literal

import httpx

from app.core.config import get_settings
from app.core.egress_monitor import get_egress_monitor
from app.modules.vision_ocr.schemas.ocr_schema import EmbedResponse

logger = logging.getLogger(__name__)

_FALLBACK_EMBED_MODEL = "nomic-embed-text"
_NOMIC_DOCUMENT_PREFIX = "search_document: "
_NOMIC_QUERY_PREFIX = "search_query: "


def _resolve_embedding_config(model: str | None) -> tuple[str, int | None]:
    """Resolve embedding model ID and context window from the model router."""
    router_model: str | None = None
    num_ctx: int | None = None
    try:
        from app.modules.router.schemas.router_schema import RouteRequest
        from app.modules.router.service.router_service import get_router_service

        decision = get_router_service().select_model(
            RouteRequest(prompt="Generate text embeddings", task_hint="embeddings")
        )
        router_model = decision.model_id
        num_ctx = getattr(decision, "num_ctx", None)
    except Exception as exc:
        logger.debug("Falling back to default embedding config: %s", exc)

    resolved_model = model or router_model or _FALLBACK_EMBED_MODEL
    return resolved_model, num_ctx


def _apply_input_prefix(
    texts: list[str],
    model: str,
    input_type: Literal["document", "query"] | None,
) -> list[str]:
    """Apply nomic-embed-text task prefixes when input_type is specified."""
    if input_type is None or not model.startswith("nomic-embed-text"):
        return texts
    prefix = _NOMIC_DOCUMENT_PREFIX if input_type == "document" else _NOMIC_QUERY_PREFIX
    return [
        text
        if text.startswith((_NOMIC_DOCUMENT_PREFIX, _NOMIC_QUERY_PREFIX))
        else f"{prefix}{text}"
        for text in texts
    ]


class EmbeddingService:
    """Async embedding client for local Ollama (`nomic-embed-text`)."""

    def __init__(self, timeout_seconds: float = 30.0) -> None:
        self._timeout_seconds = timeout_seconds

    async def embed(
        self,
        texts: list[str],
        model: str | None = None,
        input_type: Literal["document", "query"] | None = None,
    ) -> EmbedResponse:
        """Generate embeddings for a list of texts via local Ollama."""
        resolved_model, num_ctx = _resolve_embedding_config(model)
        if not texts:
            return EmbedResponse(model=resolved_model, dimensions=0, embeddings=[])

        prepared_texts = _apply_input_prefix(texts, resolved_model, input_type)

        settings = get_settings()
        url = f"{settings.ollama_base_url.rstrip('/')}/embeddings"

        egress_monitor = get_egress_monitor()
        egress_monitor.assert_local_url(url)
        egress_monitor.record_local_call(url)

        payload: dict[str, Any] = {"model": resolved_model, "input": prepared_texts}
        if num_ctx:
            payload["options"] = {"num_ctx": int(num_ctx)}

        try:
            async with httpx.AsyncClient(timeout=self._timeout_seconds) as client:
                response = await client.post(url, json=payload)
                response.raise_for_status()
                data = response.json()

            embeddings = self._extract_embeddings(data)
        except Exception as exc:
            self._record_audit(
                status="error",
                model=resolved_model,
                texts_count=len(texts),
                dimensions=0,
                error=str(exc)[:200],
            )
            raise

        dimensions = len(embeddings[0]) if embeddings else 0
        output_model = str(data.get("model") or resolved_model)
        logger.info(
            "Generated %d embeddings via %s (dim=%d)",
            len(embeddings),
            resolved_model,
            dimensions,
        )
        self._record_audit(
            status="success",
            model=output_model,
            texts_count=len(texts),
            dimensions=dimensions,
        )
        return EmbedResponse(
            model=output_model,
            dimensions=dimensions,
            embeddings=embeddings,
        )

    @staticmethod
    def _record_audit(
        *,
        status: str,
        model: str,
        texts_count: int,
        dimensions: int,
        error: str | None = None,
    ) -> None:
        """Record a best-effort local audit event for embedding generation."""
        try:
            from app.modules.audit.service.audit_service import get_audit_service

            details: dict[str, Any] = {
                "model": model,
                "texts_count": texts_count,
                "dimensions": dimensions,
            }
            if error is not None:
                details["error"] = error
            get_audit_service().record_event(
                action="embeddings_generated",
                module="vision_ocr",
                status=status,
                details=details,
            )
        except Exception as exc:
            logger.debug("Skipped embeddings audit event: %s", exc)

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
