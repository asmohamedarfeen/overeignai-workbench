"""Request and response schemas for intelligent model routing."""

from typing import Literal

from pydantic import BaseModel, Field

TaskType = Literal[
    "routing",
    "summarization",
    "planning",
    "coding",
    "vision",
    "ocr",
    "embeddings",
]


class ModelInfo(BaseModel):
    """Metadata describing a locally registered AI model."""

    id: str = Field(..., description="Unique model identifier (e.g. qwen3.5:4b).")
    role: str = Field(..., description="Primary operational role of the model.")
    capabilities: list[str] = Field(
        default_factory=list,
        description="Supported task capabilities.",
    )
    ram_gb: float = Field(..., ge=0.0, description="Estimated RAM footprint in GB.")
    num_ctx: int = Field(default=8192, ge=1, description="Context window size in tokens.")
    resident: bool = Field(
        default=False,
        description="Whether the model stays resident in unified memory.",
    )
    supports_tools: bool = Field(
        default=True,
        description="Whether the model supports native tool/function calling.",
    )
    prompt_template: str | None = Field(
        default=None,
        description="Optional system prompt template identifier for the model.",
    )
    temperature: float | None = Field(
        default=None,
        description="Optional default sampling temperature for the model.",
    )


class RouteRequest(BaseModel):
    """Input payload for selecting the optimal local model."""

    prompt: str = Field(..., description="User prompt or task description to route.")
    task_hint: TaskType | None = Field(
        default=None,
        description="Optional explicit task type override.",
    )
    has_image: bool = Field(
        default=False,
        description="Whether the request includes an image or scanned document.",
    )


class RouteDecision(BaseModel):
    """Routing decision returned by the Model Router."""

    model_id: str = Field(..., description="Selected local model identifier.")
    role: str = Field(..., description="Role of the selected model.")
    task_type: TaskType = Field(..., description="Classified task type.")
    rationale: str = Field(..., description="Human-readable explanation for the selection.")
    estimated_ram_gb: float = Field(..., ge=0.0, description="Estimated model RAM in GB.")
    num_ctx: int = Field(..., ge=1, description="Context window size in tokens.")
    supports_tools: bool = Field(
        default=True,
        description="Whether the selected model supports native tool/function calling.",
    )
    prompt_template: str | None = Field(
        default=None,
        description="Optional system prompt template identifier for the selected model.",
    )
    temperature: float | None = Field(
        default=None,
        description="Optional default sampling temperature for the selected model.",
    )
