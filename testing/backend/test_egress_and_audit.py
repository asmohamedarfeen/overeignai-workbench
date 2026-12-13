"""Tests for air-gap egress monitoring and sovereignty audit endpoints."""

from __future__ import annotations

import pytest
from app.core.egress_monitor import EgressMonitor
from fastapi.testclient import TestClient


def test_assert_local_url_allows_loopback_hosts() -> None:
    """EgressMonitor allows 127.0.0.1 and localhost URLs without incrementing blocks."""
    monitor = EgressMonitor()

    monitor.assert_local_url("http://127.0.0.1:11434/v1")
    monitor.assert_local_url("http://localhost:8000")

    stats = monitor.get_stats()
    assert stats["blocked_attempts"] == 0
    assert stats["external_calls"] == 0


def test_assert_local_url_blocks_external_host() -> None:
    """EgressMonitor blocks external hosts and keeps external_calls == 0."""
    monitor = EgressMonitor()

    with pytest.raises(ValueError, match="External egress is prohibited"):
        monitor.assert_local_url("https://api.openai.com")

    stats = monitor.get_stats()
    assert stats["blocked_attempts"] == 1
    assert stats["external_calls"] == 0
    assert len(stats["recent_events"]) == 1
    assert stats["recent_events"][0]["allowed"] is False
    assert stats["recent_events"][0]["target"] == "https://api.openai.com"


def test_audit_sovereignty_endpoint(client: TestClient) -> None:
    """GET /api/v1/audit/sovereignty returns air-gapped sovereignty telemetry."""
    response = client.get("/api/v1/audit/sovereignty")
    assert response.status_code == 200

    payload = response.json()
    assert payload["air_gapped"] is True
    assert payload["external_calls"] == 0
    assert payload["blocked_attempts"] >= 0
    assert payload["local_calls"] >= 0
    assert payload["ollama_base_url"].startswith("http://127.0.0.1:11434")
    assert isinstance(payload["recent_events"], list)
