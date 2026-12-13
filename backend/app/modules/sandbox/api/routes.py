"""HTTP routes for isolated Docker sandbox code execution."""

from typing import Annotated

from fastapi import APIRouter, Depends

from app.modules.sandbox.schemas.sandbox_schema import (
    SandboxExecRequest,
    SandboxExecResult,
)
from app.modules.sandbox.service.sandbox_service import (
    SandboxService,
    get_sandbox_service,
)

router = APIRouter(prefix="/api/v1/sandbox", tags=["sandbox"])
SandboxServiceDep = Annotated[SandboxService, Depends(get_sandbox_service)]


@router.post("/execute", response_model=SandboxExecResult)
def execute_code(
    request: SandboxExecRequest,
    service: SandboxServiceDep,
) -> SandboxExecResult:
    """Execute code inside an isolated, network-disabled Docker container."""
    return service.execute(request)
