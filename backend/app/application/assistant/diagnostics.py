"""In-memory ring-buffer diagnostics and performance telemetry for Smart Assistant."""

from __future__ import annotations

from collections import deque
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from threading import Lock
from typing import Any


@dataclass
class QueryDiagnosticEvent:
    timestamp: str
    question: str
    normalized_text: str
    entity: str | None
    operation: str | None
    metric: str | None
    filters: list[dict[str, Any]]
    confidence: float
    clarification_reason: str | None
    adapter: str
    duration_ms: float
    result_status: str  # success | empty | clarify | unrecognized | denied | error
    error_class: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class AssistantDiagnosticsStore:
    def __init__(self, maxlen: int = 500) -> None:
        self._events: deque[QueryDiagnosticEvent] = deque(maxlen=maxlen)
        self._lock = Lock()

    def record(self, event: QueryDiagnosticEvent) -> None:
        with self._lock:
            self._events.append(event)

    def recent(self, limit: int = 50) -> list[dict[str, Any]]:
        with self._lock:
            items = list(self._events)[-limit:]
        items.reverse()
        return [item.to_dict() for item in items]

    def summary(self) -> dict[str, Any]:
        with self._lock:
            items = list(self._events)
        if not items:
            return {
                "total_queries": 0,
                "recognized_rate": 0.0,
                "p50_ms": 0.0,
                "p95_ms": 0.0,
                "avg_ms": 0.0,
                "by_status": {},
                "by_entity": {},
            }
        durations = sorted(item.duration_ms for item in items)
        n = len(durations)
        p50 = durations[int(0.50 * (n - 1))]
        p95 = durations[int(0.95 * (n - 1))]
        recognized = sum(1 for item in items if item.result_status in {"success", "empty"})
        by_status: dict[str, int] = {}
        by_entity: dict[str, int] = {}
        for item in items:
            by_status[item.result_status] = by_status.get(item.result_status, 0) + 1
            if item.entity:
                by_entity[item.entity] = by_entity.get(item.entity, 0) + 1
        return {
            "total_queries": n,
            "recognized_rate": round(recognized / n, 4),
            "p50_ms": round(p50, 2),
            "p95_ms": round(p95, 2),
            "avg_ms": round(sum(durations) / n, 2),
            "by_status": by_status,
            "by_entity": by_entity,
        }


DIAGNOSTICS = AssistantDiagnosticsStore()


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()
