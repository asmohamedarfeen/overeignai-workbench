"""HTTP and SSE endpoints for multi-step agentic task execution."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import StreamingResponse

from app.modules.planner.schemas.planner_schema import TaskRequest, TaskResult
from app.modules.planner.service.harness_service import (
    WorkbenchHarness,
    get_workbench_harness,
)

router = APIRouter(prefix="/api/v1/tasks", tags=["tasks"])


@router.post("/run", response_model=TaskResult)
async def run_task(
    request: TaskRequest,
    harness: Annotated[WorkbenchHarness, Depends(get_workbench_harness)],
) -> TaskResult:
    """Execute a multi-step local agent task and return the aggregated result."""
    try:
        return await harness.run_task(request)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc


@router.post("/stream")
async def stream_task(
    request: TaskRequest,
    harness: Annotated[WorkbenchHarness, Depends(get_workbench_harness)],
) -> StreamingResponse:
    """Stream StateLoop execution events as Server-Sent Events (SSE)."""

    async def event_generator() -> AsyncIterator[str]:
        async for step_event in harness.stream_task(request):
            payload = json.dumps(step_event.data, default=str)
            yield f"event: {step_event.event}\ndata: {payload}\n\n"

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )
