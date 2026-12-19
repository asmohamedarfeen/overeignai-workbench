"""Request, event, session, and result schemas for the Workbench planner harness."""

from typing import Any, Literal

from pydantic import BaseModel, Field

AgentMode = Literal["auto", "chat", "build", "plan"]
IntentKind = Literal["chat", "agent"]


class ChatMessage(BaseModel):
    """Single conversation turn in multi-turn planner history."""

    role: Literal["user", "assistant"] = Field(..., description="Message speaker role.")
    content: str = Field(..., description="Message text content.")


class TaskRequest(BaseModel):
    """Input payload for executing a local chat or agentic task."""

    prompt: str = Field(..., min_length=1, description="User instruction or task prompt.")
    session_id: str | None = Field(
        default=None,
        description="Optional session ID to continue an existing conversation.",
    )
    mode: AgentMode = Field(
        default="auto",
        description="Execution mode: auto, chat, build, or plan.",
    )
    file_path: str | None = Field(
        default=None,
        description="Optional local file path for OCR or document processing.",
    )
    workspace_path: str | None = Field(
        default=None,
        description="Optional local folder path for workspace file operations.",
    )
    max_steps: int = Field(
        default=6,
        ge=1,
        le=20,
        description="Maximum number of agent steps allowed.",
    )
    thinking: bool = Field(
        default=False,
        description="Enable extended model thinking/reasoning when supported.",
    )
    history: list[ChatMessage] = Field(
        default_factory=list,
        description="Optional prior conversation turns for multi-turn context.",
    )


class ToolCallRecord(BaseModel):
    """Structured record of a single tool invocation during a session."""

    call_id: str = Field(..., description="Unique identifier for the tool call.")
    tool_name: str = Field(..., description="Name of the invoked local tool.")
    args: dict[str, Any] = Field(
        default_factory=dict,
        description="Arguments passed to the tool.",
    )
    status: str = Field(
        default="completed",
        description="Execution status (completed, failed, blocked).",
    )
    output_summary: str = Field(default="", description="Concise summary of the tool output.")
    model_id: str | None = Field(
        default=None,
        description="Local model ID that executed this tool or delegated call.",
    )
    duration_ms: int | None = Field(
        default=None,
        ge=0,
        description="Tool execution duration in milliseconds.",
    )
    phase: str | None = Field(
        default=None,
        description="Harness phase (research, build, verify, specialist).",
    )


class StepEvent(BaseModel):
    """Server-Sent Event payload emitted during task streaming."""

    event: str = Field(
        ...,
        description="Event name (e.g. session_started, tool_call, task_completed).",
    )
    data: dict[str, Any] = Field(
        default_factory=dict,
        description="Structured event payload.",
    )


class TaskResult(BaseModel):
    """Final aggregated result returned after SessionLoop completion."""

    task_id: str = Field(..., description="Unique identifier for the task run.")
    session_id: str = Field(..., description="Session identifier associated with the task.")
    status: str = Field(..., description="Final task status (completed or failed).")
    mode: AgentMode = Field(..., description="Requested execution mode.")
    intent: IntentKind = Field(..., description="Classified execution intent (chat or agent).")
    final_output: str = Field(..., description="Final synthesized output for the user.")
    tool_calls: list[ToolCallRecord] = Field(
        default_factory=list,
        description="Ordered list of executed ToolCallRecord items.",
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


class SessionInfo(BaseModel):
    """Metadata summary for a persisted workbench session."""

    id: str = Field(..., description="Unique session identifier.")
    title: str = Field(..., description="Human-readable session title.")
    mode: AgentMode = Field(..., description="Default agent mode for the session.")
    created_at: str = Field(..., description="ISO-8601 UTC creation timestamp.")
    updated_at: str = Field(..., description="ISO-8601 UTC last-updated timestamp.")


class SessionMessageRecord(BaseModel):
    """Persisted message turn within a workbench session."""

    id: str = Field(..., description="Unique message identifier.")
    session_id: str = Field(..., description="Parent session identifier.")
    role: Literal["user", "assistant"] = Field(..., description="Message speaker role.")
    content: str = Field(..., description="Message text content.")
    model_id: str | None = Field(default=None, description="Model ID used for assistant messages.")
    intent: IntentKind | None = Field(default=None, description="Classified intent for the turn.")
    tool_calls: list[ToolCallRecord] = Field(
        default_factory=list,
        description="Tool calls executed while producing this message.",
    )
    mode: AgentMode | None = Field(default=None, description="Agent mode used for the turn.")
    models_used: list[str] = Field(
        default_factory=list,
        description="Ordered local models invoked during this turn.",
    )
    status: str | None = Field(default=None, description="Execution status for the turn.")
    created_at: str = Field(..., description="ISO-8601 UTC creation timestamp.")


class SessionDetail(SessionInfo):
    """Full session metadata including ordered conversation history."""

    messages: list[SessionMessageRecord] = Field(
        default_factory=list,
        description="Ordered list of persisted messages in this session.",
    )


class CreateSessionRequest(BaseModel):
    """Payload for explicitly creating a new workbench session."""

    title: str = Field(default="New Session", description="Initial session title.")
    mode: AgentMode = Field(default="auto", description="Initial session mode.")
