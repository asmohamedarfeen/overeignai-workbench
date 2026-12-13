"""Business logic for classifying requests and selecting local models."""

from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

from app.core.config import get_settings
from app.modules.router.schemas.router_schema import (
    ModelInfo,
    RouteDecision,
    RouteRequest,
    TaskType,
)

_DEFAULT_NUM_CTX_BY_ROLE: dict[str, int] = {
    "embeddings": 2048,
    "ocr": 4096,
}
_DEFAULT_NUM_CTX = 8192

# Ordered model ID preferences per classified TaskType.
_TASK_MODEL_PREFERENCES: dict[TaskType, tuple[str, ...]] = {
    "routing": ("qwen3:4b",),
    "summarization": ("qwen3:4b", "qwen3:8b"),
    "planning": ("qwen3:8b", "qwen3:4b"),
    "coding": ("qwen2.5-coder:14b", "qwen2.5-coder:7b"),
    "ocr": ("paddleocr",),
    "vision": ("qwen2.5-vl:7b", "paddleocr", "qwen3:8b"),
    "embeddings": ("nomic-embed-text",),
}

# Keyword rules evaluated in priority order when task_hint is absent.
_TASK_KEYWORDS: tuple[tuple[TaskType, tuple[str, ...]], ...] = (
    (
        "embeddings",
        ("embed", "embedding", "vector", "similarity", "semantic search", "rag index"),
    ),
    (
        "ocr",
        ("ocr", "extract text", "read text", "scanned", "handwriting", "receipt", "invoice"),
    ),
    (
        "vision",
        ("image", "screenshot", "diagram", "photo", "picture", "chart", "visual"),
    ),
    (
        "coding",
        (
            "code",
            "python",
            "typescript",
            "javascript",
            "fastapi",
            "react",
            "sql",
            "debug",
            "refactor",
            "function",
            "stack trace",
            "traceback",
            "unit test",
            "pytest",
            "dockerfile",
            "algorithm",
        ),
    ),
    (
        "summarization",
        ("summarize", "summary", "tl;dr", "tldr", "condense", "key points", "takeaways", "recap"),
    ),
    (
        "planning",
        ("plan", "roadmap", "architecture", "strategy", "step-by-step", "workflow", "milestone"),
    ),
)

_OCR_IMAGE_KEYWORDS: tuple[str, ...] = (
    "ocr",
    "extract text",
    "read text",
    "scan",
    "receipt",
    "invoice",
    "handwriting",
    "transcribe",
)


class ModelRouterService:
    """Selects the optimal local model from the SovereignAI model registry."""

    def __init__(self, registry_path: Path | str | None = None) -> None:
        """Initialize the router service and load models from the YAML registry.

        Args:
            registry_path: Optional override path to ``models.yaml``.
        """
        resolved_path = Path(registry_path or get_settings().models_registry_path)
        self._registry_path = resolved_path
        self._models: list[ModelInfo] = self._load_registry(resolved_path)

    @staticmethod
    def _load_registry(path: Path) -> list[ModelInfo]:
        """Load and validate model entries from ``models.yaml``."""
        if not path.exists():
            raise FileNotFoundError(f"Model registry not found at: {path}")

        with path.open("r", encoding="utf-8") as handle:
            raw_data: dict[str, Any] = yaml.safe_load(handle) or {}

        raw_models = raw_data.get("models", [])
        if not raw_models:
            raise ValueError(f"No models defined in registry: {path}")

        models: list[ModelInfo] = []
        for entry in raw_models:
            role = str(entry.get("role", "general"))
            default_ctx = _DEFAULT_NUM_CTX_BY_ROLE.get(role, _DEFAULT_NUM_CTX)
            models.append(
                ModelInfo(
                    id=str(entry["id"]),
                    role=role,
                    capabilities=[str(cap) for cap in entry.get("capabilities", [])],
                    ram_gb=float(entry.get("ram_gb", 0.0)),
                    num_ctx=int(entry.get("num_ctx", default_ctx)),
                    resident=bool(entry.get("resident", False)),
                )
            )
        return models

    def list_models(self) -> list[ModelInfo]:
        """Return all locally registered models."""
        return list(self._models)

    def classify_task(self, request: RouteRequest) -> tuple[TaskType, str]:
        """Classify a route request into a ``TaskType`` with an explanation.

        Args:
            request: Incoming routing request.

        Returns:
            A tuple of ``(task_type, classification_reason)``.
        """
        if request.task_hint is not None:
            return request.task_hint, f"explicit task_hint='{request.task_hint}'"

        normalized = request.prompt.lower()

        if request.has_image:
            if any(kw in normalized for kw in _OCR_IMAGE_KEYWORDS):
                return "ocr", "image input paired with OCR/text-extraction intent"
            return "vision", "image input detected (has_image=True)"

        for task_type, keywords in _TASK_KEYWORDS:
            matched = next((kw for kw in keywords if kw in normalized), None)
            if matched is not None:
                return task_type, f"matched keyword '{matched}' for {task_type}"

        return "routing", "general prompt routed to lightweight resident model"

    def _pick_model(self, task_type: TaskType) -> tuple[ModelInfo, str]:
        """Select the best matching model from the registry for a ``TaskType``."""
        by_id = {model.id: model for model in self._models}

        for preferred_id in _TASK_MODEL_PREFERENCES.get(task_type, ()):
            if preferred_id in by_id:
                model = by_id[preferred_id]
                residency = "resident" if model.resident else "on-demand"
                return model, f"preferred {residency} model '{model.id}' for {task_type}"

        capable = [m for m in self._models if task_type in m.capabilities]
        if capable:
            capable.sort(key=lambda m: (not m.resident, m.ram_gb))
            model = capable[0]
            return model, f"capability match '{model.id}' supporting {task_type}"

        if task_type == "coding":
            coder_models = [m for m in self._models if "coder" in m.id.lower()]
            if coder_models:
                model = coder_models[0]
                return model, f"coder specialist '{model.id}' selected"

        resident_models = [m for m in self._models if m.resident]
        fallback = resident_models[0] if resident_models else self._models[0]
        return fallback, f"fallback to '{fallback.id}' (no dedicated {task_type} model registered)"

    def select_model(self, request: RouteRequest) -> RouteDecision:
        """Classify the request and return a complete ``RouteDecision``.

        Args:
            request: Incoming routing request.

        Returns:
            ``RouteDecision`` with selected model, rationale, and resource estimates.
        """
        task_type, classification_reason = self.classify_task(request)
        model, selection_reason = self._pick_model(task_type)
        rationale = (
            f"Classified as '{task_type}' ({classification_reason}); "
            f"selected {selection_reason} (~{model.ram_gb:.1f} GB RAM, ctx={model.num_ctx})."
        )
        return RouteDecision(
            model_id=model.id,
            role=model.role,
            task_type=task_type,
            rationale=rationale,
            estimated_ram_gb=model.ram_gb,
            num_ctx=model.num_ctx,
        )


@lru_cache(maxsize=1)
def get_router_service() -> ModelRouterService:
    """Return a cached ``ModelRouterService`` instance."""
    return ModelRouterService()
