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
    ".tif": "image/tiff",
    ".tiff": "image/tiff",
}


_FALLBACK_VISION_MODEL = "qwen3.5:9b"
_DEFAULT_VISION_MAX_TOKENS = 2048
_DEFAULT_VISION_TEMPERATURE = 0.2
_DEFAULT_VISION_SYSTEM_PROMPT = (
    "You are a technical visual inspection assistant. "
    "Examine the image carefully and report only clearly visible details: "
    "exact text, labels, tags, equipment identifiers, diagram connections, "
    "instrument readings, anomalies, or defects. "
    "Do not fabricate illegible text; explicitly note anything unclear or obscured."
)


def _resolve_vision_config(
    model_override: str | None = None,
) -> tuple[str, int | None, float | None]:
    """Resolve vision model ID, num_ctx, and temperature from the model router."""
    try:
        from app.modules.router.schemas.router_schema import RouteRequest
        from app.modules.router.service.router_service import get_router_service

        router = get_router_service()
        if model_override:
            info = router.get_model_info(model_override)
            if info is not None:
                return (
                    info.id,
                    info.num_ctx,
                    info.temperature,
                )
            return model_override, None, None

        decision = router.select_model(
            RouteRequest(
                prompt="Analyze image for technical inspection",
                task_hint="vision",
                has_image=True,
            )
        )
        return (
            decision.model_id or _FALLBACK_VISION_MODEL,
            getattr(decision, "num_ctx", None),
            getattr(decision, "temperature", None),
        )
    except Exception as exc:
        logger.debug("Falling back to default vision config: %s", exc)
        return model_override or _FALLBACK_VISION_MODEL, None, None


def _get_vision_system_prompt() -> str:
    """Load the vision system prompt lazily from planner prompt_builder with inline fallback."""
    try:
        from app.modules.planner.service.prompt_builder import build_vision_system_prompt

        return build_vision_system_prompt()
    except Exception:
        return _DEFAULT_VISION_SYSTEM_PROMPT


class VisionService:
    """Async vision-language client for local Ollama (`qwen3.5:9b` / `qwen2.5vl:3b`)."""

    def __init__(
        self,
        default_model: str | None = None,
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

        requested_model = model or self._default_model
        selected_model, num_ctx, temperature = _resolve_vision_config(requested_model)
        if not selected_model:
            selected_model = _FALLBACK_VISION_MODEL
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
                    "role": "system",
                    "content": _get_vision_system_prompt(),
                },
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": cleaned_prompt},
                        {"type": "image_url", "image_url": {"url": data_url}},
                    ],
                },
            ],
            "stream": False,
            "temperature": float(temperature)
            if temperature is not None
            else _DEFAULT_VISION_TEMPERATURE,
            "max_tokens": _DEFAULT_VISION_MAX_TOKENS,
        }
        if num_ctx:
            payload["options"] = {"num_ctx": int(num_ctx)}
        if selected_model.startswith("qwen3"):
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
        try:
            from app.modules.audit.service.audit_service import get_audit_service

            get_audit_service().record_event(
                action="vision_analyzed",
                module="vision_ocr",
                status="success",
                details={
                    "model": resolved_model,
                    "filename": filename,
                    "prompt_length": len(cleaned_prompt),
                    "response_length": len(analysis),
                },
            )
        except Exception as exc:
            logger.debug("Skipped vision audit event: %s", exc)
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
                    content = message["content"].strip()
                    if not content:
                        raise ValueError("Vision model returned an empty analysis")
                    return content

        message = data.get("message")
        if isinstance(message, dict) and isinstance(message.get("content"), str):
            content = message["content"].strip()
            if not content:
                raise ValueError("Vision model returned an empty analysis")
            return content

        raise ValueError("Unexpected vision response format from local Ollama")


@lru_cache(maxsize=1)
def get_vision_service() -> VisionService:
    """Return a singleton VisionService instance."""
    return VisionService()
