import uuid
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from backend.app.interfaces.api.v1.routes.self_service_password_reset_router import (
    ForgotPasswordRequest,
    request_password_reset,
)
from backend.app.infrastructure.persistence.models.user_model import UserModel


class _FakeEmailService:
    def __init__(self):
        self.sent_messages = []

    async def send_email(self, **kwargs):
        self.sent_messages.append(kwargs)


@pytest.mark.asyncio
async def test_request_password_reset_handles_duplicate_email_rows(monkeypatch):
    tenant_id = uuid.uuid4()
    user_a = UserModel(
        id=uuid.uuid4(),
        tenant_id=tenant_id,
        email="same@example.com",
        hashed_password="hashed",
        first_name="First",
        last_name="User",
        role="admin",
        is_active=True,
    )
    user_b = UserModel(
        id=uuid.uuid4(),
        tenant_id=tenant_id,
        email="same@example.com",
        hashed_password="hashed",
        first_name="Second",
        last_name="User",
        role="admin",
        is_active=True,
    )

    session = AsyncMock()
    from backend.app.infrastructure.persistence.repositories.tenant_repository import TenantRepository

    monkeypatch.setattr(TenantRepository, "get_by_tenant_id", AsyncMock(return_value=object()))
    session.scalars.return_value = MagicMock(**{"all.return_value": [user_a, user_b]})
    session.commit = AsyncMock()
    session.add = MagicMock()

    email_service = _FakeEmailService()
    request = SimpleNamespace(
        app=SimpleNamespace(
            state=SimpleNamespace(container=SimpleNamespace(email_service=email_service))
        )
    )

    response = await request_password_reset(
        request_body=ForgotPasswordRequest(email="same@example.com", tenant_id=str(tenant_id)),
        request=request,
        session=session,
    )

    assert response.success is True
    assert not email_service.sent_messages
    session.add.assert_not_called()
    session.commit.assert_not_awaited()
