"""Business logic for classifying requests and selecting local models."""

import re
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
    "routing": ("qwen3.5:4b",),
    "summarization": ("qwen3.5:4b", "qwen3.5:9b"),
    "planning": ("qwen3.5:9b", "qwen3.5:4b"),
    "coding": ("qwen2.5-coder:7b",),
    "ocr": ("paddleocr",),
    "vision": ("qwen3.5:9b", "qwen2.5vl:3b", "qwen3.5:4b", "paddleocr"),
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
        (
            "image",
            "screenshot",
            "diagram",
            "photo",
            "picture",
            "chart",
            "visual",
            "schematic",
            "p&id",
            "blueprint",
            "inspection photo",
        ),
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
            "implement",
            "bug",
            "fix",
            "patch",
            "endpoint",
            "script",
            "bash",
            "execute",
            "compile",
            "coding",
            "class",
            "module",
        ),
    ),
    (
        "summarization",
        ("summarize", "summary", "tl;dr", "tldr", "condense", "key points", "takeaways", "recap"),
    ),
    (
        "planning",
        (
            "plan",
            "roadmap",
            "architecture",
            "strategy",
            "step-by-step",
            "workflow",
            "milestone",
            "research",
            "investigate",
            "deep dive",
            "audit",
            "review",
            "analyze",
            "analysis",
            "compare",
            "design",
            "evaluate",
            "benchmark",
            "report",
            "deliverable",
            "docx",
            "pptx",
            "xlsx",
            "pdf",
            ".docx",
            ".pptx",
            ".xlsx",
            ".pdf",
            "slide deck",
            "spreadsheet",
            "presentation",
            "sop",
            "knowledge base",
            "rag",
        ),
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

_ATTACHMENT_CONTEXT_HEADER_RE = re.compile(
    r"\[Attached\s+(?:OCR|Vision)\s+Context(?:\s*\([^)]*\))?:\s*[^\]]*\]",
    re.IGNORECASE,
)


def _strip_attachment_context_headers(prompt: str) -> str:
    """Remove synthetic attachment context bracket headers before keyword routing."""
    return _ATTACHMENT_CONTEXT_HEADER_RE.sub(" ", prompt)


@lru_cache(maxsize=256)
def _compile_keyword_pattern(keyword: str) -> re.Pattern[str]:
    """Compile a case-insensitive boundary-aware regex for *keyword*."""
    parts = re.split(r"\s+", keyword)
    pattern = r"\s+".join(re.escape(part) for part in parts)
    if keyword[0].isalnum() or keyword[0] == "_":
        pattern = r"(?<!\w)" + pattern
    if keyword[-1].isalnum() or keyword[-1] == "_":
        pattern = pattern + r"(?!\w)"
    return re.compile(pattern, re.IGNORECASE)


def matches_keyword(text: str, keyword: str) -> bool:
    """Return True when *keyword* appears in *text* respecting word boundaries.

    Handles plain words (so ``"rag"`` does not match ``"paragraph"``),
    multi-word phrases, and punctuation-bearing tokens (``.docx``, ``p&id``,
    ``tl;dr``, ``c++``).

    Args:
        text: Input text to search.
        keyword: Keyword or phrase to match.

    Returns:
        ``True`` if *keyword* matches as a standalone token or phrase in *text*.
    """
    normalized_kw = keyword.strip().lower()
    if not text or not normalized_kw:
        return False
    return _compile_keyword_pattern(normalized_kw).search(text) is not None


class ModelRouterService:
    """Selects the optimal local model from the SovereignAI model registry."""

    def __init__(self, registry_path: Path | str | None = None) -> None:
        """Initialize the router service and load models from the YAML registry.

        Args:
            registry_path: Optional override path to ``models.yaml``.
        """
        resolved_path = Path(registry_path or get_settings().models_registry_path)
        self._registry_path = resolved_path
        self._models, self._runtime = self._load_registry_data(resolved_path)
        self._models_by_id: dict[str, ModelInfo] = {model.id: model for model in self._models}

    @staticmethod
    def _load_registry_data(path: Path) -> tuple[list[ModelInfo], dict[str, Any]]:
        """Load and validate model entries and runtime settings from ``models.yaml``."""
        if not path.exists():
            raise FileNotFoundError(f"Model registry not found at: {path}")

        with path.open("r", encoding="utf-8") as handle:
            raw_data: dict[str, Any] = yaml.safe_load(handle) or {}

        raw_runtime = raw_data.get("runtime") or {}
        runtime: dict[str, Any] = {
            "provider": str(raw_runtime.get("provider", "ollama")),
            "base_url": str(raw_runtime.get("base_url", get_settings().ollama_base_url)),
            "max_loaded_models": int(raw_runtime.get("max_loaded_models", 2)),
            "memory_budget_gb": float(raw_runtime.get("memory_budget_gb", 16.0)),
        }

        raw_models = raw_data.get("models", [])
        if not raw_models:
            raise ValueError(f"No models defined in registry: {path}")

        models: list[ModelInfo] = []
        for entry in raw_models:
            role = str(entry.get("role", "general"))
            default_ctx = _DEFAULT_NUM_CTX_BY_ROLE.get(role, _DEFAULT_NUM_CTX)
            raw_num_ctx = entry.get("num_ctx")
            raw_template = entry.get("prompt_template")
            raw_temperature = entry.get("temperature")
            models.append(
                ModelInfo(
                    id=str(entry["id"]),
                    role=role,
                    capabilities=[str(cap) for cap in entry.get("capabilities", [])],
                    ram_gb=float(entry.get("ram_gb", 0.0)),
                    num_ctx=int(raw_num_ctx) if raw_num_ctx is not None else default_ctx,
                    resident=bool(entry.get("resident", False)),
                    supports_tools=bool(entry.get("supports_tools", True)),
                    prompt_template=str(raw_template) if raw_template is not None else None,
                    temperature=float(raw_temperature) if raw_temperature is not None else None,
                )
            )
        return models, runtime

    def list_models(self) -> list[ModelInfo]:
        """Return all locally registered models."""
        return list(self._models)

    def get_model_info(self, model_id: str) -> ModelInfo | None:
        """Return registry metadata for *model_id*, or ``None`` if unregistered."""
        return self._models_by_id.get(model_id)

    def get_runtime_config(self) -> dict[str, Any]:
        """Return a copy of the loaded runtime configuration from ``models.yaml``."""
        return dict(self._runtime)

    def get_preferred_model_id(self, task_type: TaskType) -> str:
        """Return the preferred registered model ID for *task_type*."""
        model, _ = self._pick_model(task_type)
        return model.id

    def get_fast_vision_model_id(self) -> str:
        """Return the lightweight vision specialist ID (``vision_fast``) if registered."""
        for model in self._models:
            if model.role == "vision_fast" and "vision" in model.capabilities:
                return model.id
        return self.get_preferred_model_id("vision")

    def classify_task(self, request: RouteRequest) -> tuple[TaskType, str]:
        """Classify a route request into a ``TaskType`` with an explanation.

        Args:
            request: Incoming routing request.

        Returns:
            A tuple of ``(task_type, classification_reason)``.
        """
        if request.task_hint is not None:
            return request.task_hint, f"explicit task_hint='{request.task_hint}'"

        prompt = _strip_attachment_context_headers(request.prompt)

        if request.has_image:
            if any(matches_keyword(prompt, kw) for kw in _OCR_IMAGE_KEYWORDS):
                return "ocr", "image input paired with OCR/text-extraction intent"
            return "vision", "image input detected (has_image=True)"

        for task_type, keywords in _TASK_KEYWORDS:
            matched = next((kw for kw in keywords if matches_keyword(prompt, kw)), None)
            if matched is not None:
                return task_type, f"matched keyword '{matched}' for {task_type}"

        return "routing", "general prompt routed to lightweight resident model"

    def _pick_model(self, task_type: TaskType) -> tuple[ModelInfo, str]:
        """Select the best matching model from the registry for a ``TaskType``."""
        for preferred_id in _TASK_MODEL_PREFERENCES.get(task_type, ()):
            if preferred_id in self._models_by_id:
                model = self._models_by_id[preferred_id]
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
            supports_tools=model.supports_tools,
            prompt_template=model.prompt_template,
            temperature=model.temperature,
        )


@lru_cache(maxsize=1)
def get_router_service() -> ModelRouterService:
    """Return a cached ``ModelRouterService`` instance."""
    return ModelRouterService()
