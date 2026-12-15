"""Request, step, event, and result schemas for the Workbench planner harness."""

from typing import Any, Literal

from pydantic import BaseModel, Field


class ChatMessage(BaseModel):
    """Single conversation turn in multi-turn planner history."""

    role: Literal["user", "assistant"] = Field(..., description="Message speaker role.")
    content: str = Field(..., description="Message text content.")


class TaskRequest(BaseModel):
    """Input payload for executing a multi-step local agent task."""

    prompt: str = Field(..., min_length=1, description="User instruction or task prompt.")
    file_path: str | None = Field(
        default=None,
        description="Optional local file path for OCR or document processing.",
    )
    max_steps: int = Field(
        default=5,
        ge=1,
        le=20,
        description="Maximum number of StateLoop iterations allowed.",
    )
    history: list[ChatMessage] = Field(
        default_factory=list,
        description="Optional prior conversation turns for multi-turn context.",
    )


class PlanStep(BaseModel):
    """Structured record of a single executed StateLoop step."""

    step_number: int = Field(..., ge=1, description="1-based step index.")
    action: str = Field(..., description="Planned action name for this step.")
    task_type: str = Field(..., description="Classified router task type.")
    model_id: str = Field(..., description="Local model identifier selected for this step.")
    status: str = Field(..., description="Execution status (e.g. completed, failed).")
    output_summary: str = Field(..., description="Concise summary of the step output.")


class StepEvent(BaseModel):
    """Server-Sent Event payload emitted during task streaming."""

    event: str = Field(..., description="Event name (e.g. step_routed, step_executed).")
    data: dict[str, Any] = Field(
        default_factory=dict,
        description="Structured event payload.",
    )


class TaskResult(BaseModel):
    """Final aggregated result returned after StateLoop completion."""

    task_id: str = Field(..., description="Unique identifier for the task run.")
    status: str = Field(..., description="Final task status (completed or failed).")
    final_output: str = Field(..., description="Final synthesized output for the user.")
    steps: list[PlanStep] = Field(
        default_factory=list,
        description="Ordered list of executed PlanStep records.",
    )
    models_used: list[str] = Field(
        default_factory=list,
        description="Unique local model IDs invoked during the task.",
    )
    external_calls: int = Field(
        default=0,
        ge=0,
        description="Number of external network calls (always 0 in air-gapped mode).",
    )
