"""Tests for WorkbenchHarness StateLoop, /api/v1/tasks/run, and /health."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from app.modules.planner.schemas.planner_schema import TaskRequest
from app.modules.planner.service.harness_service import (
    WorkbenchHarness,
    get_workbench_harness,
)
from fastapi.testclient import TestClient


def test_health_endpoint(client: TestClient) -> None:
    """GET /health returns ok status and zero external calls."""
    response = client.get("/health")
    assert response.status_code == 200

    payload = response.json()
    assert payload["status"] == "ok"
    assert payload["sovereignty"]["air_gapped"] is True
    assert payload["sovereignty"]["external_calls"] == 0


@pytest.mark.asyncio
async def test_workbench_harness_state_loop_unit_mocked() -> None:
    """WorkbenchHarness StateLoop plans, routes, executes, and verifies with mocked PydanticAI."""
    harness = WorkbenchHarness()
    fake_agent = MagicMock()
    fake_agent.run = AsyncMock(
        return_value=SimpleNamespace(output="Mocked local summary from qwen3:4b")
    )

    with patch.object(harness, "build_agent", return_value=fake_agent):
        result = await harness.run_task(
            TaskRequest(prompt="Summarize the quarterly compliance report.", max_steps=3)
        )

    assert result.status == "completed"
    assert result.final_output == "Mocked local summary from qwen3:4b"
    assert result.models_used == ["qwen3:4b"]
    assert len(result.steps) == 1
    assert result.steps[0].action == "execute_task"
    assert result.steps[0].status == "completed"
    assert result.external_calls == 0
    fake_agent.run.assert_awaited_once()


def test_tasks_run_endpoint_unit_mocked(client: TestClient) -> None:
    """POST /api/v1/tasks/run executes StateLoop and returns TaskResult with external_calls == 0."""
    harness = get_workbench_harness()
    fake_agent = MagicMock()
    fake_agent.run = AsyncMock(
        return_value=SimpleNamespace(output="Endpoint mocked local response")
    )

    with patch.object(harness, "build_agent", return_value=fake_agent):
        response = client.post(
            "/api/v1/tasks/run",
            json={"prompt": "Summarize the air-gapped architecture.", "max_steps": 3},
        )

    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "completed"
    assert payload["final_output"] == "Endpoint mocked local response"
    assert payload["models_used"] == ["qwen3:4b"]
    assert payload["external_calls"] == 0


@pytest.mark.integration
@pytest.mark.asyncio
async def test_workbench_harness_live_ollama_qwen3() -> None:
    """Integration test running WorkbenchHarness StateLoop against live Ollama qwen3:4b."""
    harness = WorkbenchHarness()
    result = await harness.run_task(
        TaskRequest(
            prompt="Reply with a short confirmation that local inference is active.",
            max_steps=2,
        )
    )

    assert result.status == "completed"
    assert result.final_output.strip()
    assert "qwen3:4b" in result.models_used
    assert result.external_calls == 0
