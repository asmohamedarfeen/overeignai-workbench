"""Tests for intelligent local model routing service and API endpoints."""

from __future__ import annotations

from app.modules.router.schemas.router_schema import RouteRequest
from app.modules.router.service.router_service import ModelRouterService
from fastapi.testclient import TestClient


def test_router_selects_expected_models_with_rationale() -> None:
    """ModelRouterService routes each task type to its designated local model."""
    service = ModelRouterService()

    routing_decision = service.select_model(
        RouteRequest(prompt="Classify this incoming request and route it.")
    )
    assert routing_decision.model_id == "qwen3.5:4b"
    assert routing_decision.rationale.strip()

    summary_decision = service.select_model(
        RouteRequest(prompt="Summarize the Q4 financial report into key takeaways.")
    )
    assert summary_decision.model_id == "qwen3.5:4b"
    assert summary_decision.rationale.strip()

    coding_decision = service.select_model(
        RouteRequest(prompt="Write a Python FastAPI endpoint and unit test.")
    )
    assert coding_decision.model_id == "qwen2.5-coder:7b"
    assert coding_decision.rationale.strip()

    ocr_decision = service.select_model(
        RouteRequest(prompt="Extract text from this scanned invoice.", has_image=True)
    )
    assert ocr_decision.model_id == "paddleocr"
    assert ocr_decision.rationale.strip()

    embed_decision = service.select_model(
        RouteRequest(prompt="Generate vector embeddings for semantic search.")
    )
    assert embed_decision.model_id == "nomic-embed-text"
    assert embed_decision.rationale.strip()


def test_router_select_endpoint(client: TestClient) -> None:
    """POST /api/v1/router/select returns a valid RouteDecision payload."""
    response = client.post(
        "/api/v1/router/select",
        json={"prompt": "Refactor this Python function for better performance."},
    )
    assert response.status_code == 200

    payload = response.json()
    assert payload["model_id"] == "qwen2.5-coder:7b"
    assert payload["task_type"] == "coding"
    assert payload["rationale"].strip()
    assert payload["estimated_ram_gb"] > 0
    assert payload["num_ctx"] >= 1


def test_router_models_endpoint(client: TestClient) -> None:
    """GET /api/v1/router/models lists all registered local models."""
    response = client.get("/api/v1/router/models")
    assert response.status_code == 200

    models = response.json()
    model_ids = {item["id"] for item in models}
    assert {"qwen3.5:4b", "qwen2.5-coder:7b", "paddleocr", "nomic-embed-text"} <= model_ids
