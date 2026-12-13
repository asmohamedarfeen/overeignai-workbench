"""Air-gap egress monitor enforcing strictly local loopback connections."""

from collections import deque
from datetime import UTC, datetime
from threading import Lock
from typing import Any
from urllib.parse import urlparse

_ALLOWED_HOSTS: frozenset[str] = frozenset({"127.0.0.1", "localhost", "::1"})
_ALLOWED_SCHEMES: frozenset[str] = frozenset({"http", "https"})


class EgressMonitor:
    """Thread-safe monitor that blocks external hosts and tracks local calls."""

    def __init__(self, max_recent_events: int = 100) -> None:
        """Initialize counters and bounded recent event buffer."""
        self._lock = Lock()
        self._external_calls: int = 0
        self._blocked_attempts: int = 0
        self._local_calls: int = 0
        self._recent_events: deque[dict[str, Any]] = deque(maxlen=max_recent_events)

    def assert_local_url(self, url: str) -> None:
        """Validate that *url* targets only local loopback addresses.

        Increments ``blocked_attempts`` and raises ``ValueError`` if *url*
        points to any non-loopback host or invalid scheme.
        """
        parsed = urlparse(url)
        hostname = (parsed.hostname or "").lower()
        scheme = (parsed.scheme or "").lower()

        if scheme not in _ALLOWED_SCHEMES or hostname not in _ALLOWED_HOSTS:
            with self._lock:
                self._blocked_attempts += 1
                self._recent_events.append(
                    {
                        "timestamp": datetime.now(UTC).isoformat(),
                        "type": "blocked_egress",
                        "target": url,
                        "allowed": False,
                    }
                )
            raise ValueError(
                f"External egress is prohibited in SovereignAI Workbench: {url}"
            )

    def record_local_call(self, target: str) -> None:
        """Record a verified local loopback call for telemetry."""
        with self._lock:
            self._local_calls += 1
            self._recent_events.append(
                {
                    "timestamp": datetime.now(UTC).isoformat(),
                    "type": "local_call",
                    "target": target,
                    "allowed": True,
                }
            )

    def get_stats(self) -> dict[str, Any]:
        """Return a snapshot of egress and local call statistics."""
        with self._lock:
            return {
                "external_calls": self._external_calls,
                "blocked_attempts": self._blocked_attempts,
                "local_calls": self._local_calls,
                "recent_events": list(self._recent_events),
            }


_monitor_instance: EgressMonitor | None = None
_monitor_lock = Lock()


def get_egress_monitor() -> EgressMonitor:
    """Return the singleton :class:`EgressMonitor` instance."""
    global _monitor_instance
    if _monitor_instance is None:
        with _monitor_lock:
            if _monitor_instance is None:
                _monitor_instance = EgressMonitor()
    return _monitor_instance
