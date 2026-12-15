"""Isolated Docker sandbox execution service (--network=none, read-only rootfs)."""

from __future__ import annotations

import time
from collections.abc import Callable
from threading import Lock
from typing import Any

from app.core.logging import get_logger
from app.modules.audit.service.audit_service import get_audit_service
from app.modules.sandbox.schemas.sandbox_schema import (
    SandboxExecRequest,
    SandboxExecResult,
)

_logger = get_logger(__name__)

_DEFAULT_IMAGE = "python:3.12-slim"
_UNAVAILABLE_STDERR = "Docker daemon is not running; isolated sandbox execution unavailable."
_LANGUAGE_COMMANDS: dict[str, list[str]] = {
    "python": ["python", "-c"],
    "bash": ["/bin/bash", "-c"],
}


def _decode_logs(raw: bytes | str | None) -> str:
    """Decode container log output into UTF-8 text safely."""
    if raw is None:
        return ""
    if isinstance(raw, bytes):
        return raw.decode("utf-8", errors="replace")
    return str(raw)


def _is_timeout_error(exc: Exception) -> bool:
    """Return True if *exc* represents a container wait timeout."""
    if isinstance(exc, TimeoutError):
        return True
    name = type(exc).__name__.lower()
    message = str(exc).lower()
    return "timeout" in name or "timed out" in message or "read timeout" in message


class SandboxService:
    """Executes untrusted code inside ephemeral, network-disabled Docker containers."""

    def __init__(
        self,
        image: str = _DEFAULT_IMAGE,
        client_factory: Callable[[], Any] | None = None,
    ) -> None:
        """Initialize the sandbox service with a base image and optional client factory."""
        self._image = image
        self._client_factory = client_factory

    def is_available(self) -> bool:
        """Return True if the local Docker daemon is reachable."""
        return self._get_client() is not None

    def execute(self, req: SandboxExecRequest) -> SandboxExecResult:
        """Execute *req* in an isolated ephemeral Docker container and audit the run."""
        client = self._get_client()
        if client is None:
            result = SandboxExecResult(
                status="unavailable",
                exit_code=-1,
                stdout="",
                stderr=_UNAVAILABLE_STDERR,
                network_mode="none",
                duration_ms=0,
            )
            self._audit_execution(req, result)
            return result

        cmd_prefix = _LANGUAGE_COMMANDS[req.language]
        command = [*cmd_prefix, req.code]
        started = time.monotonic()
        container: Any | None = None

        try:
            container = client.containers.run(
                image=self._image,
                command=command,
                detach=True,
                network_mode="none",
                network_disabled=True,
                mem_limit=req.memory_limit,
                nano_cpus=1_000_000_000,
                read_only=True,
                tmpfs={"/tmp": "rw,nosuid,size=64m"},
                cap_drop=["ALL"],
                security_opt=["no-new-privileges:true"],
                pids_limit=64,
            )
            wait_result = container.wait(timeout=req.timeout_seconds)
            exit_code = int(wait_result.get("StatusCode", -1))
            stdout = _decode_logs(container.logs(stdout=True, stderr=False))
            stderr = _decode_logs(container.logs(stdout=False, stderr=True))
            duration_ms = max(0, int((time.monotonic() - started) * 1000))
            result = SandboxExecResult(
                status="completed" if exit_code == 0 else "failed",
                exit_code=exit_code,
                stdout=stdout,
                stderr=stderr,
                network_mode="none",
                duration_ms=duration_ms,
            )
        except Exception as exc:
            duration_ms = max(0, int((time.monotonic() - started) * 1000))
            result = self._handle_execution_error(exc, container, req, duration_ms)
        finally:
            self._cleanup_container(container)
            if req.cleanup_image:
                result.image_cleaned = self._cleanup_image(client)

        self._audit_execution(req, result)
        return result

    def _get_client(self) -> Any | None:
        """Create and ping a Docker client, returning None if Docker is unavailable."""
        try:
            if self._client_factory is not None:
                client = self._client_factory()
            else:
                import docker

                client = docker.from_env()
            client.ping()
            return client
        except Exception as exc:
            _logger.warning(f"Docker daemon unavailable for sandbox execution: {exc}")
            return None

    def _handle_execution_error(
        self,
        exc: Exception,
        container: Any | None,
        req: SandboxExecRequest,
        duration_ms: int,
    ) -> SandboxExecResult:
        """Convert container runtime or timeout exceptions into a SandboxExecResult."""
        if _is_timeout_error(exc):
            self._kill_container(container)
            stdout = ""
            stderr = ""
            if container is not None:
                try:
                    stdout = _decode_logs(container.logs(stdout=True, stderr=False))
                    stderr = _decode_logs(container.logs(stdout=False, stderr=True))
                except Exception:
                    pass
            timeout_msg = f"Execution timed out after {req.timeout_seconds}s."
            combined_stderr = f"{timeout_msg}\n{stderr}".strip() if stderr else timeout_msg
            return SandboxExecResult(
                status="failed",
                exit_code=-1,
                stdout=stdout,
                stderr=combined_stderr,
                network_mode="none",
                duration_ms=duration_ms,
            )

        exc_name = type(exc).__name__
        if exc_name == "ImageNotFound":
            return SandboxExecResult(
                status="failed",
                exit_code=-1,
                stdout="",
                stderr=f"Sandbox image '{self._image}' is not available locally.",
                network_mode="none",
                duration_ms=duration_ms,
            )

        _logger.warning(f"Sandbox execution error ({exc_name}): {exc}")
        return SandboxExecResult(
            status="failed",
            exit_code=-1,
            stdout="",
            stderr=str(exc),
            network_mode="none",
            duration_ms=duration_ms,
        )

    def _kill_container(self, container: Any | None) -> None:
        """Attempt to kill a running container after a timeout."""
        if container is None:
            return
        try:
            container.kill()
        except Exception as exc:
            _logger.debug(f"Container kill skipped during cleanup: {exc}")

    def _cleanup_container(self, container: Any | None) -> None:
        """Force-remove the ephemeral container so no state persists."""
        if container is None:
            return
        try:
            container.remove(force=True)
        except Exception as exc:
            _logger.debug(f"Container removal skipped during cleanup: {exc}")

    def _cleanup_image(self, client: Any) -> bool:
        """Optionally remove the sandbox base image when requested by the caller."""
        try:
            client.images.remove(self._image, force=True)
            return True
        except Exception as exc:
            _logger.warning(f"Sandbox image removal failed for '{self._image}': {exc}")
            return False

    def _audit_execution(
        self,
        req: SandboxExecRequest,
        result: SandboxExecResult,
    ) -> None:
        """Record the sandbox execution outcome in the audit log."""
        try:
            get_audit_service().record_event(
                action="sandbox_execute",
                module="sandbox",
                status=result.status,
                details={
                    "language": req.language,
                    "timeout_seconds": req.timeout_seconds,
                    "memory_limit": req.memory_limit,
                    "code_length": len(req.code),
                    "exit_code": result.exit_code,
                    "network_mode": result.network_mode,
                    "duration_ms": result.duration_ms,
                },
            )
        except Exception as exc:
            _logger.warning(f"Failed to record sandbox audit event: {exc}")


_sandbox_service: SandboxService | None = None
_sandbox_lock = Lock()


def get_sandbox_service() -> SandboxService:
    """Return the singleton :class:`SandboxService` instance."""
    global _sandbox_service
    if _sandbox_service is None:
        with _sandbox_lock:
            if _sandbox_service is None:
                _sandbox_service = SandboxService()
    return _sandbox_service
