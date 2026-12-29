"""Request-local database and response metrics across ASGI task boundaries."""
import logging
import time

from starlette.types import ASGIApp, Message, Receive, Scope, Send

from backend.app.infrastructure.persistence.database import (
    RequestDatabaseMetrics, database_metrics_ctx,
)

logger = logging.getLogger("performance_profiler")
logger.setLevel(logging.INFO)


class TimingMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        metrics = RequestDatabaseMetrics()
        token = database_metrics_ctx.set(metrics)
        state = scope.setdefault("state", {})
        start = time.monotonic()
        payload_size = 0
        status = 500

        async def track_send(message: Message) -> None:
            nonlocal payload_size, status
            if message["type"] == "http.response.start":
                status = message["status"]
            elif message["type"] == "http.response.body":
                payload_size += len(message.get("body", b""))
            await send(message)

        try:
            await self.app(scope, receive, track_send)
        finally:
            elapsed = (time.monotonic() - start) * 1000
            repeats = {table: count for table, count in metrics.table_counts.items() if count > 2}
            logger.info(
                "PERFORMANCE %s %s status=%s total_ms=%.1f checkout_ms=%.1f checkouts=%d "
                "sql_ms=%.1f query_count=%d payload_bytes=%d jwt_ms=%.1f auth_db_ms=%.1f repeated_tables=%s",
                scope["method"], scope["path"], status, elapsed,
                metrics.checkout_time_ms, metrics.connection_checkouts, metrics.sql_time_ms, metrics.query_count,
                payload_size, state.get("jwt_decode_time", 0.0),
                state.get("auth_db_time", 0.0), repeats,
            )
            database_metrics_ctx.reset(token)
