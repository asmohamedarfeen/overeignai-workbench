"""Audit service for recording events and reporting sovereignty status."""

from collections import deque
from pathlib import Path
from threading import Lock
from typing import Any

from backend.app.core.config import get_settings
from backend.app.core.egress_monitor import get_egress_monitor
from backend.app.core.logging import get_logger
from backend.app.modules.audit.schemas.audit_schema import (
    AuditEntry,
    SovereigntyStatus,
)

_logger = get_logger(__name__)


class AuditService:
    """In-memory and JSONL-backed audit event service."""

    def __init__(
        self,
        log_path: Path | None = None,
        max_in_memory: int = 1000,
    ) -> None:
        """Initialize the audit service with optional JSONL persistence."""
        self._lock = Lock()
        self._events: deque[AuditEntry] = deque(maxlen=max_in_memory)
        self._log_path: Path = log_path or get_settings().audit_log_path

    def record_event(
        self,
        action: str,
        module: str,
        actor: str = "system",
        status: str = "success",
        details: dict[str, Any] | None = None,
    ) -> AuditEntry:
        """Create, store, and optionally persist an :class:`AuditEntry`."""
        entry = AuditEntry(
            actor=actor,
            action=action,
            module=module,
            status=status,
            details=details or {},
        )
        with self._lock:
            self._events.append(entry)
            self._append_jsonl(entry)
        return entry

    def list_events(
        self,
        limit: int = 100,
        module: str | None = None,
    ) -> list[AuditEntry]:
        """Return recent audit events (newest first), optionally filtered by module."""
        with self._lock:
            entries = list(reversed(self._events))
        if module is not None:
            entries = [e for e in entries if e.module == module]
        return entries[:limit]

    def get_sovereignty_status(self) -> SovereigntyStatus:
        """Aggregate egress monitor telemetry and local Ollama endpoint config."""
        settings = get_settings()
        stats = get_egress_monitor().get_stats()
        return SovereigntyStatus(
            air_gapped=stats["external_calls"] == 0,
            external_calls=stats["external_calls"],
            blocked_attempts=stats["blocked_attempts"],
            local_calls=stats["local_calls"],
            ollama_base_url=settings.ollama_base_url,
            recent_events=stats["recent_events"],
        )

    def _append_jsonl(self, entry: AuditEntry) -> None:
        """Append *entry* as a JSON line if the target path is writable."""
        try:
            self._log_path.parent.mkdir(parents=True, exist_ok=True)
            with self._log_path.open("a", encoding="utf-8") as fh:
                fh.write(entry.model_dump_json() + "\n")
        except OSError as exc:
            _logger.warning(f"Audit JSONL write skipped: {exc}")


_audit_service: AuditService | None = None
_audit_lock = Lock()


def get_audit_service() -> AuditService:
    """Return the singleton :class:`AuditService` instance."""
    global _audit_service
    if _audit_service is None:
        with _audit_lock:
            if _audit_service is None:
                _audit_service = AuditService()
    return _audit_service
