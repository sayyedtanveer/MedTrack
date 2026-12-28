import logging
import time

from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import Response

from backend.app.infrastructure.persistence.database import (
    RequestDatabaseMetrics,
    database_metrics_ctx,
)

logger = logging.getLogger("performance_profiler")
logger.setLevel(logging.INFO)


class TimingMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        # Create one mutable metrics object per request, shared by downstream
        # middleware tasks and SQLAlchemy callbacks. Reset it on every exit.
        metrics = RequestDatabaseMetrics()
        token = database_metrics_ctx.set(metrics)
        request.state.jwt_decode_time = 0.0
        request.state.auth_db_time = 0.0
        start_time = time.monotonic()
        response: Response | None = None

        try:
            response = await call_next(request)
            return response
        finally:
            total_time_ms = (time.monotonic() - start_time) * 1000
            # BaseHTTPMiddleware wraps even normal JSON responses as streams.
            # Content-Length is available for ordinary responses; do not buffer
            # a streaming response just to calculate size.
            content_length = response.headers.get("content-length", "") if response is not None else ""
            payload = f"{int(content_length) / 1024:.1f} KB" if content_length.isdigit() else "unknown"
            repeated = [f"{table}({count}x)" for table, count in metrics.query_tables.items() if count > 2]
            repeated_str = f" [Repeated table access: {', '.join(repeated)}]" if repeated else ""
            database_metrics_ctx.reset(token)

            logger.info(
                f"--- PERFORMANCE METRICS for {request.method} {request.url.path} ---\n"
                f"Total API Time (to headers): {total_time_ms:.1f} ms\n"
                f"Connection Checkouts: {metrics.connection_checkouts}\n"
                f"SQL Execution Time  : {metrics.sql_time_ms:.1f} ms\n"
                f"Query Count         : {metrics.query_count}{repeated_str}\n"
                f"Payload Size        : {payload}\n"
                f"JWT Decode Time     : {getattr(request.state, 'jwt_decode_time', 0.0):.1f} ms\n"
                f"Auth DB Time        : {getattr(request.state, 'auth_db_time', 0.0):.1f} ms\n"
                f"-------------------------------------------------------"
            )
