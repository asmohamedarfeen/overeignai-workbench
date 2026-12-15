"""Tests for air-gapped Docker SandboxService and execution endpoints."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

from app.modules.sandbox.schemas.sandbox_schema import SandboxExecRequest
from app.modules.sandbox.service.sandbox_service import SandboxService
from docker.errors import DockerException
from fastapi.testclient import TestClient


def _make_mock_docker_client(
    stdout: bytes = b"hello from sandbox\n",
    stderr: bytes = b"",
) -> MagicMock:
    """Create a mock Docker client returning a completed container."""
    mock_container = MagicMock()
    mock_container.wait.return_value = {"StatusCode": 0}
    mock_container.logs.side_effect = lambda stdout=True, stderr=False: (
        b"hello from sandbox\n" if stdout else b""
    )

    mock_client = MagicMock()
    mock_client.ping.return_value = True
    mock_client.containers.run.return_value = mock_container
    return mock_client


def test_sandbox_service_executes_with_network_none() -> None:
    """SandboxService runs code with network_mode='none' and returns completed output."""
    mock_client = _make_mock_docker_client()

    service = SandboxService(client_factory=lambda: mock_client)
    result = service.execute(
        SandboxExecRequest(code="print('hello from sandbox')", timeout_seconds=10)
    )

    assert result.status == "completed"
    assert result.exit_code == 0
    assert "hello from sandbox" in result.stdout
    assert result.stderr == ""
    assert result.network_mode == "none"

    _, kwargs = mock_client.containers.run.call_args
    assert kwargs["network_mode"] == "none"
    assert kwargs["network_disabled"] is True


def test_sandbox_service_handles_unreachable_docker_daemon() -> None:
    """SandboxService returns status='unavailable' gracefully when Docker is down."""

    def _raise_docker_error() -> None:
        raise DockerException("Cannot connect to the Docker daemon")

    service = SandboxService(client_factory=_raise_docker_error)
    result = service.execute(SandboxExecRequest(code="print(1 + 1)"))

    assert result.status == "unavailable"
    assert result.exit_code == -1
    assert "unavailable" in result.stderr.lower()
    assert result.network_mode == "none"


def test_sandbox_execute_endpoint(client: TestClient) -> None:
    """POST /api/v1/sandbox/execute returns structured SandboxExecResult."""
    mock_container = MagicMock()
    mock_container.wait.return_value = {"StatusCode": 0}
    mock_container.logs.side_effect = lambda stdout=True, stderr=False: b"42\n" if stdout else b""

    mock_client = MagicMock()
    mock_client.ping.return_value = True
    mock_client.containers.run.return_value = mock_container

    with patch("docker.from_env", return_value=mock_client):
        response = client.post(
            "/api/v1/sandbox/execute",
            json={"code": "print(6 * 7)", "timeout_seconds": 10},
        )

    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "completed"
    assert payload["exit_code"] == 0
    assert "42" in payload["stdout"]
    assert payload["network_mode"] == "none"
    assert payload["image_cleaned"] is False
    mock_client.images.remove.assert_not_called()


def test_sandbox_cleanup_image_when_requested() -> None:
    """SandboxService removes the base image when cleanup_image=True."""
    mock_container = MagicMock()
    mock_container.wait.return_value = {"StatusCode": 0}
    mock_container.logs.side_effect = lambda stdout=True, stderr=False: b"ok\n" if stdout else b""

    mock_client = MagicMock()
    mock_client.ping.return_value = True
    mock_client.containers.run.return_value = mock_container

    service = SandboxService(client_factory=lambda: mock_client)
    result = service.execute(SandboxExecRequest(code="print('ok')", cleanup_image=True))

    assert result.status == "completed"
    assert result.image_cleaned is True
    mock_container.remove.assert_called_once_with(force=True)
    mock_client.images.remove.assert_called_once_with("python:3.12-slim", force=True)
