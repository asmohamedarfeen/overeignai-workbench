"""FastAPI application entrypoint for SovereignAI Workbench."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

# Ensure both `app.*` (backend/) and `backend.app.*` (repo root) imports resolve cleanly.
_BACKEND_DIR = Path(__file__).resolve().parents[1]
_REPO_ROOT = Path(__file__).resolve().parents[2]
for _path in (str(_BACKEND_DIR), str(_REPO_ROOT)):
    if _path not in sys.path:
        sys.path.insert(0, _path)

from app.core.config import get_settings  # noqa: E402
from app.core.egress_monitor import get_egress_monitor  # noqa: E402
from app.modules.audit.api.routes import router as audit_router  # noqa: E402
from app.modules.documents.api.routes import router as documents_router  # noqa: E402
from app.modules.planner.api.routes import router as planner_router  # noqa: E402
from app.modules.rag.api.routes import router as rag_router  # noqa: E402
from app.modules.router.api.routes import router as router_module_router  # noqa: E402
from app.modules.sandbox.api.routes import router as sandbox_router  # noqa: E402
from app.modules.vision_ocr.api.routes import router as vision_ocr_router  # noqa: E402

settings = get_settings()

app = FastAPI(
    title=settings.app_name,
    version="0.1.0",
    description="Air-gapped multi-agent enterprise AI workbench running 100% locally.",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://127.0.0.1:5173",
        "http://localhost:5173",
        "http://127.0.0.1:4173",
        "http://localhost:4173",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(audit_router)
app.include_router(router_module_router)
app.include_router(vision_ocr_router)
app.include_router(rag_router)
app.include_router(sandbox_router)
app.include_router(documents_router)
app.include_router(planner_router)


@app.get("/health")
async def health_check() -> dict[str, Any]:
    """Return service health, loaded settings summary, and sovereignty telemetry."""
    current_settings = get_settings()
    egress_stats = get_egress_monitor().get_stats()
    return {
        "status": "ok",
        "app_name": current_settings.app_name,
        "settings": {
            "ollama_base_url": current_settings.ollama_base_url,
            "models_registry_path": str(current_settings.models_registry_path),
            "max_agent_steps": current_settings.max_agent_steps,
            "audit_log_path": str(current_settings.audit_log_path),
        },
        "sovereignty": {
            "air_gapped": egress_stats["external_calls"] == 0,
            "external_calls": egress_stats["external_calls"],
            "blocked_attempts": egress_stats["blocked_attempts"],
            "local_calls": egress_stats["local_calls"],
        },
    }
