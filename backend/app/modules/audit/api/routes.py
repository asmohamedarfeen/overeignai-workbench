"""FastAPI routes for audit events and sovereignty telemetry."""

from fastapi import APIRouter, Query

from backend.app.modules.audit.schemas.audit_schema import (
    AuditEntry,
    SovereigntyStatus,
)
from backend.app.modules.audit.service.audit_service import get_audit_service

router = APIRouter(prefix="/api/v1/audit", tags=["audit"])


@router.get("/events", response_model=list[AuditEntry])
async def get_audit_events(
    limit: int = Query(default=100, ge=1, le=1000),
    module: str | None = Query(default=None),
) -> list[AuditEntry]:
    """Return recent audit events, optionally filtered by module."""
    return get_audit_service().list_events(limit=limit, module=module)


@router.get("/sovereignty", response_model=SovereigntyStatus)
async def get_sovereignty_status() -> SovereigntyStatus:
    """Return current air-gap sovereignty status and egress telemetry."""
    return get_audit_service().get_sovereignty_status()
