"""Tests for local Hybrid RAG (FAISS + BM25) service and API endpoints."""

from __future__ import annotations

import math
from unittest.mock import AsyncMock, patch

import pytest
from app.modules.rag.schemas.rag_schema import IngestRequest, SearchRequest
from app.modules.rag.service.rag_service import HybridRAGService
from app.modules.vision_ocr.schemas.ocr_schema import EmbedResponse
from app.modules.vision_ocr.service.embed_service import EmbeddingService
from fastapi.testclient import TestClient


def _normalize(vec: list[float]) -> list[float]:
    """Return an L2-normalized copy of a vector."""
    norm = math.sqrt(sum(v * v for v in vec))
    return [v / norm for v in vec] if norm > 0 else vec


def _deterministic_embed(texts: list[str], model: str = "nomic-embed-text") -> EmbedResponse:
    """Return deterministic normalized embeddings based on industrial text content."""
    vectors: list[list[float]] = []
    for text in texts:
        lower = text.lower()
        if "pv-104b" in lower or "valve" in lower or "gasket" in lower or "pressure" in lower:
            vectors.append(_normalize([0.95, 0.25, 0.1, 0.05]))
        elif "sop-42" in lower or "lockout" in lower or "breaker" in lower:
            vectors.append(_normalize([0.1, 0.95, 0.25, 0.05]))
        else:
            vectors.append(_normalize([0.5, 0.5, 0.5, 0.5]))
    return EmbedResponse(model=model, dimensions=4, embeddings=vectors)


@pytest.mark.asyncio
async def test_hybrid_rag_ingest_and_search_exact_and_semantic() -> None:
    """HybridRAGService ingests industrial docs and retrieves exact tags and semantic hits."""
    mock_embed = AsyncMock(side_effect=_deterministic_embed)

    with patch.object(EmbeddingService, "embed", mock_embed):
        service = HybridRAGService()
        valve_doc = await service.ingest_text(
            IngestRequest(
                title="Valve PV-104B Maintenance Log",
                source="maintenance/pv104b_log.txt",
                content=(
                    "Inspect control valve PV-104B quarterly. "
                    "Replace seat gasket and pressure test assembly to 150 psi."
                ),
                metadata={"facility": "Plant-A", "asset": "PV-104B"},
            )
        )
        sop_doc = await service.ingest_text(
            IngestRequest(
                title="SOP-42 Lockout Tagout",
                source="sops/sop_42.txt",
                content=(
                    "SOP-42 mandates isolating the upstream electrical breaker "
                    "and verifying zero energy before servicing transfer pumps."
                ),
                metadata={"facility": "Plant-A", "sop": "SOP-42"},
            )
        )

        # Exact tag search (BM25 + FAISS RRF)
        exact_result = await service.search(SearchRequest(query="PV-104B", top_k=2))
        assert exact_result.hits
        top_exact = exact_result.hits[0]
        assert top_exact.doc_id == valve_doc.doc_id
        assert top_exact.source == "maintenance/pv104b_log.txt"
        assert "PV-104B" in top_exact.content
        assert top_exact.score > 0

        # Exact SOP code search
        sop_result = await service.search(SearchRequest(query="SOP-42", top_k=2))
        assert sop_result.hits
        assert sop_result.hits[0].doc_id == sop_doc.doc_id
        assert sop_result.hits[0].source == "sops/sop_42.txt"
        assert "SOP-42" in sop_result.hits[0].content

        # Semantic query without exact tag
        semantic_result = await service.search(
            SearchRequest(query="seat gasket pressure test", top_k=2)
        )
        assert semantic_result.hits
        assert semantic_result.hits[0].doc_id == valve_doc.doc_id
        assert semantic_result.hits[0].title == "Valve PV-104B Maintenance Log"


def test_rag_ingest_and_search_endpoints(client: TestClient) -> None:
    """POST /api/v1/rag/ingest and /api/v1/rag/search return valid payloads."""
    mock_embed = AsyncMock(side_effect=_deterministic_embed)

    with patch.object(EmbeddingService, "embed", mock_embed):
        ingest_resp = client.post(
            "/api/v1/rag/ingest",
            json={
                "title": "Field Note PV-104B",
                "source": "field_logs/pv104b.txt",
                "content": "Valve PV-104B passed leak check under SOP-42.",
                "metadata": {"source": "field_log"},
            },
        )
        assert ingest_resp.status_code == 200
        ingest_payload = ingest_resp.json()
        assert ingest_payload["title"] == "Field Note PV-104B"
        assert ingest_payload["doc_id"]
        assert ingest_payload["chunks_indexed"] >= 1

        search_resp = client.post(
            "/api/v1/rag/search",
            json={"query": "PV-104B", "top_k": 3},
        )
        assert search_resp.status_code == 200
        search_payload = search_resp.json()
        assert search_payload["hits"]
        assert any("PV-104B" in hit["content"] for hit in search_payload["hits"])
        assert all(hit.get("source") and hit.get("doc_id") for hit in search_payload["hits"])
