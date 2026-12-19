"""HTTP and SSE endpoints for task execution and session management."""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import StreamingResponse

from app.core.logging import get_logger
from app.modules.planner.repository.session_repository import (
    SessionRepository,
    get_session_repository,
)
from app.modules.planner.schemas.planner_schema import (
    CreateSessionRequest,
    SessionDetail,
    SessionInfo,
    TaskRequest,
    TaskResult,
)
from app.modules.planner.service.harness_service import (
    WorkbenchHarness,
    get_workbench_harness,
)

_logger = get_logger(__name__)
tasks_router = APIRouter(prefix="/api/v1/tasks", tags=["tasks"])
sessions_router = APIRouter(prefix="/api/v1/sessions", tags=["sessions"])


def _get_repo() -> SessionRepository:
    """Dependency returning the active :class:`SessionRepository`."""
    return get_session_repository()


@tasks_router.post("/run", response_model=TaskResult)
async def run_task(
    request: TaskRequest,
    harness: Annotated[WorkbenchHarness, Depends(get_workbench_harness)],
) -> TaskResult:
    """Execute a local chat or agentic task and return the aggregated result."""
    try:
        return await harness.run_task(request)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc


@tasks_router.post("/stream")
async def stream_task(
    request: TaskRequest,
    harness: Annotated[WorkbenchHarness, Depends(get_workbench_harness)],
) -> StreamingResponse:
    """Stream SessionLoop execution events as Server-Sent Events (SSE)."""

    async def event_generator() -> AsyncIterator[str]:
        try:
            async for step_event in harness.stream_task(request):
                payload = json.dumps(step_event.data, default=str)
                yield f"event: {step_event.event}\ndata: {payload}\n\n"
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            _logger.exception("Unhandled error while streaming task")
            payload = json.dumps({"error": str(exc)}, default=str)
            yield f"event: task_error\ndata: {payload}\n\n"

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )


@sessions_router.get("", response_model=list[SessionInfo])
async def list_sessions(
    repo: Annotated[SessionRepository, Depends(_get_repo)],
    limit: int = 50,
) -> list[SessionInfo]:
    """List persisted Workbench sessions ordered by most recently updated."""
    return repo.list_sessions(limit=limit)


@sessions_router.post("", response_model=SessionInfo, status_code=status.HTTP_201_CREATED)
async def create_session(
    request: CreateSessionRequest,
    repo: Annotated[SessionRepository, Depends(_get_repo)],
) -> SessionInfo:
    """Create a new persisted Workbench session."""
    return repo.create_session(title=request.title, mode=request.mode)


@sessions_router.get("/{session_id}", response_model=SessionDetail)
async def get_session(
    session_id: str,
    repo: Annotated[SessionRepository, Depends(_get_repo)],
) -> SessionDetail:
    """Retrieve a single Workbench session and its full message history."""
    session = repo.get_session(session_id)
    if session is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Session '{session_id}' not found.",
        )
    return session


@sessions_router.delete("/{session_id}")
async def delete_session(
    session_id: str,
    repo: Annotated[SessionRepository, Depends(_get_repo)],
) -> dict[str, object]:
    """Delete a persisted Workbench session and its messages."""
    deleted = repo.delete_session(session_id)
    if not deleted:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Session '{session_id}' not found.",
        )
    return {"deleted": True, "session_id": session_id}


router = APIRouter()
router.include_router(tasks_router)
router.include_router(sessions_router)
