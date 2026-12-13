"""HTTP routes for intelligent local model routing."""

from typing import Annotated

from fastapi import APIRouter, Depends

from app.modules.router.schemas.router_schema import (
    ModelInfo,
    RouteDecision,
    RouteRequest,
)
from app.modules.router.service.router_service import (
    ModelRouterService,
    get_router_service,
)

router = APIRouter(prefix="/api/v1/router", tags=["router"])
RouterServiceDep = Annotated[ModelRouterService, Depends(get_router_service)]


@router.post("/select", response_model=RouteDecision)
def select_model(
    request: RouteRequest,
    service: RouterServiceDep,
) -> RouteDecision:
    """Select the optimal local model for the given prompt and task hints."""
    return service.select_model(request)


@router.get("/models", response_model=list[ModelInfo])
def list_models(
    service: RouterServiceDep,
) -> list[ModelInfo]:
    """List all local models registered in the SovereignAI model registry."""
    return service.list_models()
