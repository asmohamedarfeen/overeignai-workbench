"""Service layer for the Model Router module."""

from app.modules.router.service.router_service import (
    ModelRouterService,
    get_router_service,
)

__all__ = ["ModelRouterService", "get_router_service"]
