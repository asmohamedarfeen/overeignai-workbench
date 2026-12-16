"""Local vision-language analysis service communicating strictly with Ollama."""

from __future__ import annotations

import base64
import logging
from functools import lru_cache
from pathlib import Path
from typing import Any

import httpx

from app.core.config import get_settings
from app.core.egress_monitor import get_egress_monitor
from app.modules.vision_ocr.schemas.ocr_schema import VisionAnalyzeResponse

logger = logging.getLogger(__name__)

_EXTENSION_MIME_MAP: dict[str, str] = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".gif": "image/gif",
    ".bmp": "image/bmp",
}


class VisionService:
    """Async vision-language client for local Ollama (`qwen3.5:9b`)."""

    def __init__(
        self,
        default_model: str = "qwen3.5:9b",
        timeout_seconds: float = 120.0,
    ) -> None:
        self._default_model = default_model
        self._timeout_seconds = timeout_seconds

    async def analyze_image(
        self,
        image_bytes: bytes,
        prompt: str,
        filename: str = "upload.png",
        content_type: str | None = None,
        model: str | None = None,
    ) -> VisionAnalyzeResponse:
        """Analyze an image with a text prompt using the local vision model."""
        if not image_bytes:
            raise ValueError("Image payload is empty")
        cleaned_prompt = prompt.strip()
        if not cleaned_prompt:
            raise ValueError("Prompt must not be empty")

        selected_model = model or self._default_model
        mime_type = self._resolve_mime_type(filename, content_type)
        encoded_image = base64.b64encode(image_bytes).decode("ascii")
        data_url = f"data:{mime_type};base64,{encoded_image}"

        settings = get_settings()
        url = f"{settings.ollama_base_url.rstrip('/')}/chat/completions"

        egress_monitor = get_egress_monitor()
        egress_monitor.assert_local_url(url)
        egress_monitor.record_local_call(url)

        payload: dict[str, Any] = {
            "model": selected_model,
            "messages": [
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": cleaned_prompt},
                        {"type": "image_url", "image_url": {"url": data_url}},
                    ],
                }
            ],
            "stream": False,
        }
        if selected_model.startswith("qwen3.5"):
            payload["reasoning_effort"] = "none"

        async with httpx.AsyncClient(timeout=self._timeout_seconds) as client:
            response = await client.post(url, json=payload)
            response.raise_for_status()
            data = response.json()

        analysis = self._extract_analysis(data)
        resolved_model = str(data.get("model") or selected_model)
        logger.info(
            "Analyzed image '%s' via %s (%d chars)",
            filename,
            resolved_model,
            len(analysis),
        )
        return VisionAnalyzeResponse(
            model=resolved_model,
            analysis=analysis,
            image_filename=filename,
        )

    @staticmethod
    def _resolve_mime_type(filename: str, content_type: str | None) -> str:
        """Determine a valid image MIME type from content_type or filename."""
        if content_type and content_type.startswith("image/"):
            return content_type
        ext = Path(filename).suffix.lower()
        return _EXTENSION_MIME_MAP.get(ext, "image/png")

    @staticmethod
    def _extract_analysis(data: dict[str, Any]) -> str:
        """Extract assistant text from OpenAI-compatible or native Ollama chat responses."""
        choices = data.get("choices")
        if isinstance(choices, list) and choices:
            first = choices[0]
            if isinstance(first, dict):
                message = first.get("message")
                if isinstance(message, dict) and isinstance(message.get("content"), str):
                    return message["content"]

        message = data.get("message")
        if isinstance(message, dict) and isinstance(message.get("content"), str):
            return message["content"]

        raise ValueError("Unexpected vision response format from local Ollama")


@lru_cache(maxsize=1)
def get_vision_service() -> VisionService:
    """Return a singleton VisionService instance."""
    return VisionService()
