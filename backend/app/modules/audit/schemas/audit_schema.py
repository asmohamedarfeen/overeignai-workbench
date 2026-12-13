"""Pydantic schemas for audit events and sovereignty telemetry."""

from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from pydantic import BaseModel, Field


class AuditEntry(BaseModel):
    """Single structured audit log entry."""

    id: str = Field(default_factory=lambda: str(uuid4()))
    timestamp: datetime = Field(default_factory=lambda: datetime.now(UTC))
    actor: str = Field(default="system")
    action: str
    module: str
    status: str = Field(default="success")
    details: dict[str, Any] = Field(default_factory=dict)


class SovereigntyStatus(BaseModel):
    """Real-time air-gap and local inference sovereignty status."""

    air_gapped: bool = Field(default=True)
    external_calls: int = Field(default=0, ge=0)
    blocked_attempts: int = Field(default=0, ge=0)
    local_calls: int = Field(default=0, ge=0)
    ollama_base_url: str
    recent_events: list[dict[str, Any]] = Field(default_factory=list)
