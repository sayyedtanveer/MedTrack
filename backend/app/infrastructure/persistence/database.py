from __future__ import annotations

import logging
import time
from collections import Counter
from dataclasses import dataclass, field
from sqlalchemy.pool import AsyncAdaptedQueuePool
from sqlalchemy import event
from sqlalchemy.ext.asyncio import AsyncSession, AsyncEngine, create_async_engine, async_sessionmaker
from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    """Shared declarative base for all SQLAlchemy ORM models."""
    pass

import backend.app.infrastructure.persistence.models


import contextvars
import re

SLOW_QUERY_THRESHOLD_MS = 100

@dataclass
class RequestDatabaseMetrics:
    query_count: int = 0
    sql_time_ms: float = 0.0
    checkout_time_ms: float = 0.0
    connection_checkouts: int = 0
    table_counts: Counter[str] = field(default_factory=Counter)


# Child ASGI tasks inherit the same request-local object. Rebinding integer
# ContextVars in a child task would not propagate back to middleware.
database_metrics_ctx: contextvars.ContextVar[RequestDatabaseMetrics | None] = (
    contextvars.ContextVar("database_metrics_ctx", default=None)
)


class TimedAsyncPool(AsyncAdaptedQueuePool):
    def connect(self):
        start = time.monotonic()
        try:
            return super().connect()
        finally:
            metrics = database_metrics_ctx.get()
            if metrics is not None:
                metrics.checkout_time_ms += (time.monotonic() - start) * 1000


def instrument_database(engine: AsyncEngine) -> None:
    """Count actual SQL executions without logging SQL or bind values."""
    @event.listens_for(engine.sync_engine.pool, "checkout")
    def on_checkout(dbapi_connection, connection_record, connection_proxy):
        metrics = database_metrics_ctx.get()
        if metrics is not None:
            metrics.connection_checkouts += 1

    @event.listens_for(engine.sync_engine, "before_cursor_execute")
    def before_execute(conn, cursor, statement, parameters, context, executemany):
        context._query_start_time = time.monotonic()
        metrics = database_metrics_ctx.get()
        if metrics is not None:
            metrics.query_count += 1
            match = re.search(r'FROM\s+([a-zA-Z0-9_]+)', statement, re.IGNORECASE)
            if match:
                metrics.table_counts[match.group(1).lower()] += 1

    def finish_query(context, statement: str) -> None:
        started = getattr(context, "_query_start_time", None)
        if started is None:
            return
        elapsed_ms = (time.monotonic() - started) * 1000
        metrics = database_metrics_ctx.get()
        if metrics is not None:
            metrics.sql_time_ms += elapsed_ms
        if elapsed_ms > SLOW_QUERY_THRESHOLD_MS:
            operation = statement.split(maxsplit=1)[0].upper() if statement.strip() else "UNKNOWN"
            match = re.search(r"\b(?:FROM|INTO|UPDATE)\s+([a-zA-Z0-9_.]+)", statement, re.IGNORECASE)
            logging.getLogger("slow_queries").warning(
                "Slow query (%.1fms): %s %s; inspect its plan with EXPLAIN in a safe environment",
                elapsed_ms, operation, match.group(1) if match else "(table unknown)",
            )

    @event.listens_for(engine.sync_engine, "after_cursor_execute")
    def after_execute(conn, cursor, statement, parameters, context, executemany):
        finish_query(context, statement)

    @event.listens_for(engine.sync_engine, "handle_error")
    def on_error(exception_context):
        if exception_context.execution_context is not None:
            finish_query(exception_context.execution_context, exception_context.statement or "")


def create_engine(
    database_url: str, *, pool_size: int = 10, max_overflow: int = 20,
    pool_timeout: float = 30, pool_recycle: int = 1800,
) -> AsyncEngine:
    engine = create_async_engine(
        database_url,
        echo=False,
        pool_pre_ping=True,
        poolclass=TimedAsyncPool,
        pool_size=pool_size,
        max_overflow=max_overflow,
        pool_timeout=pool_timeout,
        pool_recycle=pool_recycle,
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
