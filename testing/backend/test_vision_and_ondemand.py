"""Tests for local VisionService (Qwen2.5-VL) and on-demand ModelRouterService selection."""

from __future__ import annotations

import io
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from app.core.egress_monitor import get_egress_monitor
from app.modules.router.schemas.router_schema import RouteRequest
from app.modules.router.service.router_service import ModelRouterService
from app.modules.vision_ocr.service.vision_service import VisionService
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw, ImageFont


def _make_synthetic_png(text: str = "VALVE PV-104B SOP-42") -> bytes:
    """Create a synthetic PNG image containing industrial label text."""
    image = Image.new("RGB", (640, 160), color="white")
    draw = ImageDraw.Draw(image)
    try:
        font: Any = ImageFont.load_default(size=28)
    except TypeError:
        font = ImageFont.load_default()
    draw.text((24, 56), text, fill="black", font=font)

    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


@pytest.mark.asyncio
async def test_vision_service_unit_mocked() -> None:
    """VisionService sends base64 image payload to local Ollama and parses analysis."""
    png_bytes = _make_synthetic_png("VALVE PV-104B")

    mock_response = MagicMock()
    mock_response.raise_for_status.return_value = None
    mock_response.json.return_value = {
        "model": "qwen2.5vl:7b",
        "choices": [
            {
                "message": {
                    "content": "The image displays industrial tag VALVE PV-104B.",
                }
            }
        ],
    }

    mock_client = AsyncMock()
    mock_client.post.return_value = mock_response
    mock_client.__aenter__.return_value = mock_client
    mock_client.__aexit__.return_value = None

    monitor = get_egress_monitor()
    before_external = monitor.get_stats()["external_calls"]

    service = VisionService()
    patch_target = "app.modules.vision_ocr.service.vision_service.httpx.AsyncClient"
    with patch(patch_target, return_value=mock_client):
        result = await service.analyze_image(
            image_bytes=png_bytes,
            prompt="Read the valve tag shown in the image.",
            filename="valve.png",
        )

    assert result.model == "qwen2.5vl:7b"
    assert "PV-104B" in result.analysis
    assert result.image_filename == "valve.png"
    assert monitor.get_stats()["external_calls"] == before_external == 0


def test_vision_analyze_endpoint(client: TestClient) -> None:
    """POST /api/v1/ocr/analyze returns VisionAnalyzeResponse for an uploaded PNG."""
    png_bytes = _make_synthetic_png("SOP-42 LOCKOUT")

    mock_response = MagicMock()
    mock_response.raise_for_status.return_value = None
    mock_response.json.return_value = {
        "model": "qwen2.5vl:7b",
        "choices": [{"message": {"content": "Label reads SOP-42 LOCKOUT."}}],
    }

    mock_client = AsyncMock()
    mock_client.post.return_value = mock_response
    mock_client.__aenter__.return_value = mock_client
    mock_client.__aexit__.return_value = None

    patch_target = "app.modules.vision_ocr.service.vision_service.httpx.AsyncClient"
    with patch(patch_target, return_value=mock_client):
        response = client.post(
            "/api/v1/ocr/analyze",
            files={"file": ("sop.png", png_bytes, "image/png")},
            data={"prompt": "Read the label."},
        )

    assert response.status_code == 200
    payload = response.json()
    assert payload["model"] == "qwen2.5vl:7b"
    assert "SOP-42" in payload["analysis"]
    assert payload["image_filename"] == "sop.png"


@pytest.mark.integration
@pytest.mark.asyncio
async def test_vision_service_live_ollama() -> None:
    """Integration test hitting live local Ollama qwen2.5vl:7b on a synthetic PNG."""
    png_bytes = _make_synthetic_png("VALVE PV-104B")
    service = VisionService(default_model="qwen2.5vl:7b", timeout_seconds=120.0)
    result = await service.analyze_image(
        image_bytes=png_bytes,
        prompt="What text is written in this image?",
        filename="synthetic_valve.png",
    )

    assert result.analysis.strip()
    assert get_egress_monitor().get_stats()["external_calls"] == 0


def test_router_selects_all_ondemand_models() -> None:
    """ModelRouterService selects qwen3:8b, qwen2.5-coder:14b, and qwen2.5vl:7b."""
    service = ModelRouterService()

    planning_decision = service.select_model(
        RouteRequest(prompt="Create a step-by-step architecture plan for air-gapped deployment.")
    )
    assert planning_decision.model_id == "qwen3:8b"
    assert planning_decision.task_type == "planning"

    coding_decision = service.select_model(
        RouteRequest(prompt="Write a Python FastAPI service and pytest suite.")
    )
    assert coding_decision.model_id == "qwen2.5-coder:14b"
    assert coding_decision.task_type == "coding"

    vision_decision = service.select_model(
        RouteRequest(prompt="Inspect this piping diagram for valve labels.", has_image=True)
    )
    assert vision_decision.model_id == "qwen2.5vl:7b"
    assert vision_decision.task_type == "vision"
