"""Full application regression for shared validation and notification retrieval."""
import uuid
import logging

import pytest
from backend.app.infrastructure.persistence.models.finance_models import NotificationModel


@pytest.mark.asyncio
async def test_customer_create_and_validation(authenticated_client, seed_number_series):
    invalid = await authenticated_client.post("/api/v1/sales/clients", json={"name": "   "})
    assert invalid.status_code == 422
    name = f"Regression Customer {uuid.uuid4().hex[:8]}"
    valid = await authenticated_client.post("/api/v1/sales/clients", json={"name": name})
    assert valid.status_code == 201, valid.text
    assert valid.json()["name"] == name


@pytest.mark.asyncio
async def test_notifications_counts_and_read(authenticated_client, db_session, test_tenant_id, admin_user_id, caplog):
    caplog.set_level(logging.INFO, logger="performance_profiler")
    user_notification = NotificationModel(id=uuid.uuid4(), tenant_id=test_tenant_id,
        user_id=admin_user_id, notification_type="SYSTEM", title="Regression", message="Test",
        is_read=False)
    db_session.add(user_notification)
    await db_session.commit()
    first = await authenticated_client.get("/api/v1/notifications", params={"unread_only": True, "page_size": 100})
    assert first.status_code == 200, first.text
    payload = first.json()
    metrics = [record.getMessage() for record in caplog.records if record.name == "performance_profiler"]
    assert any("GET /api/v1/notifications " in line and "query_count=3 " in line for line in metrics)
    assert payload["total"] == payload["unread_count"]
    assert any(item["id"] == str(user_notification.id) for item in payload["items"])
    mark = await authenticated_client.post(f"/api/v1/notifications/{user_notification.id}/read")
    assert mark.status_code == 200, mark.text
    second = await authenticated_client.get("/api/v1/notifications/", params={"unread_only": True, "page_size": 100})
    assert second.status_code == 200, second.text
    assert second.json()["unread_count"] == payload["unread_count"] - 1
    assert not any(item["id"] == str(user_notification.id) for item in second.json()["items"])
