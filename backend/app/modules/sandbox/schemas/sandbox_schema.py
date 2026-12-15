"""Pydantic request and response schemas for sandbox code execution."""

from typing import Literal

from pydantic import BaseModel, Field


class SandboxExecRequest(BaseModel):
    """Request payload for executing code inside an isolated Docker container."""

    code: str = Field(
        ...,
        min_length=1,
        description="Source code or shell script to execute inside the sandbox.",
    )
    language: Literal["python", "bash"] = Field(
        default="python",
        description="Target execution runtime.",
    )
    timeout_seconds: int = Field(
        default=15,
        ge=1,
        le=300,
        description="Hard execution timeout in seconds.",
    )
    memory_limit: str = Field(
        default="512m",
        pattern=r"^\d+[bBkKmMgG]?$",
        description="Container memory limit (e.g., '512m', '1g').",
    )
    cleanup_image: bool = Field(
        default=False,
        description="If true, also remove the sandbox base image after container cleanup.",
    )


class SandboxExecResult(BaseModel):
    """Result returned from an isolated sandbox execution."""

    status: Literal["completed", "failed", "unavailable"]
    exit_code: int
    stdout: str
    stderr: str
    network_mode: str = "none"
    duration_ms: int = 0
    image_cleaned: bool = False
    duration_ms: int
