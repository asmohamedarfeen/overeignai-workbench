"""Tests for local PaddleOCR extraction and Ollama embedding services."""

from __future__ import annotations

import io
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from app.core.egress_monitor import get_egress_monitor
from app.modules.vision_ocr.service.embed_service import EmbeddingService
from app.modules.vision_ocr.service.ocr_service import OCRService
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw, ImageFont


def _make_synthetic_png(text: str = "INSPECTION REPORT PV-104B") -> bytes:
    """Create a synthetic PNG image containing the given text."""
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


def test_ocr_service_on_synthetic_png() -> None:
    """OCRService extracts text blocks from a synthetic PNG image."""
    png_bytes = _make_synthetic_png("INSPECTION REPORT PV-104B")

    fake_engine = MagicMock()
    fake_engine.ocr.return_value = [
        [
            [
                [[20, 50], [420, 50], [420, 90], [20, 90]],
                ("INSPECTION REPORT PV-104B", 0.98),
            ]
        ]
    ]

    service = OCRService()
    with patch.object(service, "_get_engine", return_value=fake_engine):
        result = service.extract_from_bytes(png_bytes, filename="synthetic.png")

    assert result.engine == "paddleocr"
    assert "INSPECTION REPORT PV-104B" in result.text
    assert len(result.blocks) == 1
    assert result.blocks[0].confidence == pytest.approx(0.98)


def test_ocr_extract_endpoint_on_synthetic_png(client: TestClient) -> None:
    """POST /api/v1/ocr/extract returns structured OCRResponse for an uploaded PNG."""
    from app.modules.vision_ocr.service.ocr_service import get_ocr_service

    png_bytes = _make_synthetic_png("INSPECTION REPORT PV-104B")
    fake_engine = MagicMock()
    fake_engine.ocr.return_value = [
        {"rec_texts": ["INSPECTION REPORT PV-104B"], "rec_scores": [0.97]}
    ]

    ocr_service = get_ocr_service()
    with patch.object(ocr_service, "_get_engine", return_value=fake_engine):
        response = client.post(
            "/api/v1/ocr/extract",
            files={"file": ("report.png", png_bytes, "image/png")},
        )

    assert response.status_code == 200
    payload = response.json()
    assert payload["engine"] == "paddleocr"
    assert "INSPECTION REPORT PV-104B" in payload["text"]
    assert len(payload["blocks"]) == 1


@pytest.mark.asyncio
async def test_embedding_service_unit_mocked() -> None:
    """EmbeddingService parses OpenAI-compatible /v1/embeddings responses locally."""
    mock_response = MagicMock()
    mock_response.raise_for_status.return_value = None
    mock_response.json.return_value = {
        "model": "nomic-embed-text",
        "data": [
            {"index": 0, "embedding": [0.1, 0.2, 0.3, 0.4]},
        ],
    }

    mock_client = AsyncMock()
    mock_client.post.return_value = mock_response
    mock_client.__aenter__.return_value = mock_client
    mock_client.__aexit__.return_value = None

    monitor = get_egress_monitor()
    before_external = monitor.get_stats()["external_calls"]

    service = EmbeddingService()
    patch_target = "app.modules.vision_ocr.service.embed_service.httpx.AsyncClient"
    with patch(patch_target, return_value=mock_client):
        result = await service.embed(["SovereignAI Workbench unit test"])

    assert result.model == "nomic-embed-text"
    assert result.dimensions == 4
    assert result.embeddings == [[0.1, 0.2, 0.3, 0.4]]
    assert monitor.get_stats()["external_calls"] == before_external == 0


@pytest.mark.integration
@pytest.mark.asyncio
async def test_embedding_service_live_ollama() -> None:
    """Integration test hitting live local Ollama nomic-embed-text."""
    service = EmbeddingService(timeout_seconds=30.0)
    result = await service.embed(
        ["SovereignAI Workbench air-gapped embedding integration test"],
        model="nomic-embed-text",
    )

    assert result.dimensions > 0
    assert len(result.embeddings) == 1
    assert len(result.embeddings[0]) == result.dimensions
    assert get_egress_monitor().get_stats()["external_calls"] == 0
