"""Regression tests for request metrics, authentication and WebSocket logging."""
import asyncio
import logging
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy import text
from starlette.middleware.base import BaseHTTPMiddleware

from backend.app.core.logging import WebSocketTokenFilter
from backend.app.infrastructure.persistence.database import create_engine
from backend.app.interfaces.api.v1.middleware.timing_middleware import TimingMiddleware
from backend.app.interfaces.api.v1.dependencies.auth import get_current_user_payload


@pytest.mark.asyncio
async def test_slow_query_logging_does_not_break_requests(monkeypatch, caplog):
    from backend.app.infrastructure.persistence import database

    monkeypatch.setattr(database, "SLOW_QUERY_THRESHOLD_MS", -1)
    engine = database.create_engine("sqlite+aiosqlite:///:memory:", pool_size=1, max_overflow=0)
    caplog.set_level(logging.WARNING, logger="slow_queries")
    try:
        async with engine.connect() as connection:
            result = await connection.execute(text("SELECT 1"))
            assert result.scalar_one() == 1
        assert any(record.name == "slow_queries" for record in caplog.records)
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_query_count_propagates_across_middleware_and_requests(caplog):
    from httpx import ASGITransport, AsyncClient

    engine = create_engine("sqlite+aiosqlite:///:memory:", pool_size=1, max_overflow=0)
    app = FastAPI()

    class TaskBoundary(BaseHTTPMiddleware):
        async def dispatch(self, request, call_next):
            return await call_next(request)

    app.add_middleware(TaskBoundary)
    app.add_middleware(TimingMiddleware)

    @app.get("/sql/{count}")
    async def query(count: int):
        async with engine.connect() as connection:
            for _ in range(count):
                await connection.execute(text("select 1"))
        return {"ok": True}

    caplog.set_level(logging.INFO, logger="performance_profiler")
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            responses = await asyncio.gather(client.get("/sql/2"), client.get("/sql/3"))
            assert all(response.status_code == 200 for response in responses)
        lines = [record.getMessage() for record in caplog.records if record.name == "performance_profiler"]
        assert any("/sql/2" in line and "query_count=2" in line for line in lines)
        assert any("/sql/3" in line and "query_count=3" in line for line in lines)
    finally:
        await engine.dispose()


def test_legacy_websocket_token_is_redacted():
    record = logging.LogRecord("uvicorn.error", logging.INFO, "", 0,
        '%s - "WebSocket %s" [accepted]', ("local", "/ws/notifications?token=secret.jwt.value"), None)
    assert WebSocketTokenFilter().filter(record)
    assert "secret.jwt.value" not in record.getMessage()
    assert "[REDACTED]" in record.getMessage()


@pytest.mark.asyncio
async def test_tenant_status_is_checked_again_on_next_request():
    tid, uid = str(uuid4()), str(uuid4())
    session = AsyncMock()
    session.__aenter__.return_value = session
    session.execute.return_value = SimpleNamespace(scalar_one_or_none=lambda: "active")
    container = SimpleNamespace(session_factory=lambda: session)
    def request():
        return SimpleNamespace(
            state=SimpleNamespace(jwt_payload={"tid": tid, "sub": uid, "role": "admin"}),
            app=SimpleNamespace(state=SimpleNamespace(container=container)), scope={},
        )
    credentials = HTTPAuthorizationCredentials(scheme="Bearer", credentials="test-token")
    first = request()
    await get_current_user_payload(first, credentials)
    await get_current_user_payload(first, credentials)
    assert session.execute.await_count == 1
    session.execute.return_value = SimpleNamespace(scalar_one_or_none=lambda: "suspended")
    with pytest.raises(HTTPException) as exc:
        await get_current_user_payload(request(), credentials)
    assert exc.value.status_code == 403
    assert session.execute.await_count == 2


def test_websocket_subprotocol_authenticates_without_url_token():
    from backend.app.infrastructure.security.jwt_handler import JWTHandler
    from backend.app.infrastructure.websocket.connection_manager import ConnectionManager
    from backend.app.interfaces.api.v1.routes.websocket import router

    app = FastAPI()
    jwt = JWTHandler("local-test-only", "HS256", 10)
    app.state.container = SimpleNamespace(jwt_handler=jwt, connection_manager=ConnectionManager())
    app.include_router(router)
    access_token = jwt.create_access_token(str(uuid4()), str(uuid4()), "admin")
    with TestClient(app) as client:
        with client.websocket_connect("/ws/notifications", subprotocols=["medtrack.notifications", access_token]) as ws:
            assert ws.accepted_subprotocol == "medtrack.notifications"
            ws.send_text("ping")
            assert ws.receive_text() == "pong"
