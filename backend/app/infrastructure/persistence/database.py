from __future__ import annotations

import contextvars
import logging
import re
import time
from dataclasses import dataclass, field
from sqlalchemy import event
from sqlalchemy.ext.asyncio import AsyncSession, AsyncEngine, create_async_engine, async_sessionmaker
from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    """Shared declarative base for all SQLAlchemy ORM models."""
    pass

import backend.app.infrastructure.persistence.models


SLOW_QUERY_THRESHOLD_MS = 100

# Starlette's BaseHTTPMiddleware runs downstream code in a child task.
# Mutating one request-local object keeps measurements visible to the parent;
# assigning separate ContextVars in the child did not propagate back.
@dataclass
class RequestDatabaseMetrics:
    query_count: int = 0
    sql_time_ms: float = 0.0
    connection_checkouts: int = 0
    query_tables: dict[str, int] = field(default_factory=dict)


database_metrics_ctx: contextvars.ContextVar[RequestDatabaseMetrics | None] = (
    contextvars.ContextVar("database_metrics_ctx", default=None)
)


def instrument_database(engine: AsyncEngine) -> None:
    """Instrument the database engine for performance auditing."""
    
    # The checkout event fires after acquiring a connection, not at the start
    # of the pool wait. Count checkouts rather than report misleading wait time.
    @event.listens_for(engine.sync_engine.pool, "checkout")
    def on_checkout(dbapi_connection, connection_record, connection_proxy):
        metrics = database_metrics_ctx.get()
        if metrics is not None:
            metrics.connection_checkouts += 1

    # 2. Query Timing, Counting, and N+1 Detection
    @event.listens_for(engine.sync_engine, "before_cursor_execute")
    def before_execute(conn, cursor, statement, parameters, context, executemany):
        context._query_start_time = time.monotonic()
        metrics = database_metrics_ctx.get()
        if metrics is not None:
            metrics.query_count += 1
            match = re.search(r'FROM\s+([a-zA-Z0-9_]+)', statement, re.IGNORECASE)
            if match:
                table = match.group(1).lower()
                metrics.query_tables[table] = metrics.query_tables.get(table, 0) + 1

    def record_execution(context, statement: str) -> None:
        start = getattr(context, "_query_start_time", None)
        if start is None:
            return
        elapsed_ms = (time.monotonic() - start) * 1000
        metrics = database_metrics_ctx.get()
        if metrics is not None:
            metrics.sql_time_ms += elapsed_ms

        if elapsed_ms > SLOW_QUERY_THRESHOLD_MS:
            # Log operation/table only, not SQL literals or bound parameters.
            operation = statement.split(maxsplit=1)[0].upper() if statement.strip() else "UNKNOWN"
            match = re.search(r'\b(?:FROM|INTO|UPDATE)\s+([a-zA-Z0-9_.]+)', statement, re.IGNORECASE)
            logging.getLogger("slow_queries").warning(
                "Slow query (%.1fms): %s %s; inspect its plan with EXPLAIN in a safe environment",
                elapsed_ms, operation, match.group(1) if match else "(table unknown)",
            )

    @event.listens_for(engine.sync_engine, "after_cursor_execute")
    def after_execute(conn, cursor, statement, parameters, context, executemany):
        record_execution(context, statement)

    @event.listens_for(engine.sync_engine, "handle_error")
    def on_error(exception_context):
        record_execution(exception_context.execution_context, exception_context.statement or "")


def create_engine(database_url: str) -> AsyncEngine:
    engine = create_async_engine(
        database_url,
        echo=False,
        pool_pre_ping=True,
        pool_size=10,
        max_overflow=20,
    )
    instrument_database(engine)
    return engine


def create_session_factory(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(
        bind=engine,
        class_=AsyncSession,
        expire_on_commit=False,
        autoflush=False,
        autocommit=False,
    )


async def get_db(session_factory: async_sessionmaker[AsyncSession]):
    """FastAPI dependency — yields an AsyncSession per request."""
    async with session_factory() as session:
        try:
            yield session
        finally:
            await session.close()
