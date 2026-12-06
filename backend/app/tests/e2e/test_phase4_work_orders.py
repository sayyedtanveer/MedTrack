from datetime import datetime, timezone
from decimal import Decimal
from uuid import UUID, uuid4, uuid5

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.infrastructure.persistence.models.bom_model import BOMLineModel, BOMModel
from backend.app.infrastructure.persistence.models.bom_operation_model import BOMOperationModel
from backend.app.infrastructure.persistence.models.item_variant_model import ItemVariantModel
from backend.app.infrastructure.persistence.models.location_model import LocationModel
from backend.app.infrastructure.persistence.models.material_model import MaterialModel
from backend.app.infrastructure.persistence.models.operation_model import OperationModel
from backend.app.infrastructure.persistence.models.sales_models import SalesOrderLineModel
from backend.app.infrastructure.persistence.models.stock_level_model import StockLevelModel
from backend.app.infrastructure.persistence.models.tenant_model import TenantModel
from tests.e2e.fixtures.operational_data import sales_order_with_stock


@pytest.fixture
async def setup_bom_data(
    async_client: AsyncClient, db_session: AsyncSession, test_tenant_id: UUID, test_user_id: UUID,
) -> dict[str, str]:
    tenant = await db_session.get(TenantModel, test_tenant_id)
    location_id = uuid5(tenant.id, "e2e-warehouse")
    if await db_session.get(LocationModel, location_id) is None:
        db_session.add(LocationModel(
            id=location_id, tenant_id=tenant.id, name="Work order test warehouse",
            type="warehouse", is_active=True,
        ))
        await db_session.flush()
    order_id, _ = await sales_order_with_stock(db_session, tenant, test_user_id)
    sales_line = await db_session.scalar(select(SalesOrderLineModel).where(
        SalesOrderLineModel.sales_order_id == order_id,
    ))
    variant = await db_session.get(ItemVariantModel, sales_line.product_id)
    raw = MaterialModel(
        id=uuid4(), tenant_id=tenant.id, code=f"RAW-{uuid4().hex[:8]}",
        name="Milling input", material_type="raw", base_unit_id=sales_line.uom_id,
        current_stock=500, reserved_stock=0, created_by=test_user_id,
    )
    bom = BOMModel(
        id=uuid4(), tenant_id=tenant.id, variant_id=variant.id, version="1",
        is_active=True, valid_from=datetime.now(timezone.utc), created_by=test_user_id,
    )
    operation = OperationModel(
        id=uuid4(), tenant_id=tenant.id, operation_code=uuid4().hex[:8],
        name="Mill component", created_by=test_user_id,
    )
    db_session.add_all([raw, bom, operation])
    await db_session.flush()
    db_session.add_all([
        StockLevelModel(tenant_id=tenant.id, material_id=raw.id, location_id=location_id,
                        stock_status="available", quantity=500),
        BOMLineModel(tenant_id=tenant.id, bom_id=bom.id, material_id=raw.id,
                     quantity=Decimal("2.5"), unit_id=sales_line.uom_id, scrap_percentage=0),
        BOMOperationModel(tenant_id=tenant.id, bom_id=bom.id, operation_id=operation.id, sequence=10),
    ])
    await db_session.commit()
    return {"bom_id": str(bom.id), "product_id": str(variant.id)}


@pytest.mark.asyncio
@pytest.mark.parametrize("reject_batch", [False, True], ids=["approve", "reject-and-rework"])
async def test_full_work_order_lifecycle(
    async_client: AsyncClient, token_headers: dict[str, str], setup_bom_data: dict[str, str], reject_batch: bool,
):
    """Verify BOM snapshots, material issue, job-card production, QC, and closure."""
    headers = token_headers
    response = await async_client.post("/api/v1/work-orders", headers=headers, json={
        **setup_bom_data, "planned_quantity": 10, "start_date": "2026-04-01",
        "due_date": "2026-04-05", "priority": "HIGH",
    })
    assert response.status_code == 201, response.text
    work_order_id = response.json()["id"]
    path = f"/api/v1/work-orders/{work_order_id}"
    detail = await async_client.get(path, headers=headers)
    assert detail.status_code == 200, detail.text
    work_order = detail.json()
    assert work_order["status"] == "PLANNED"
    material, = work_order["materials"]
    job_card, = work_order["job_cards"]
    assert Decimal(material["required_quantity"]) == 25
    assert job_card["status"] == "PENDING"

    released = await async_client.post(f"{path}/release", headers=headers)
    assert released.status_code == 200, released.text
    assert released.json()["status"] == "MATERIAL_RESERVED"
    issued = await async_client.post(f"{path}/issue-materials", headers=headers, json={
        "material_id": material["material_id"], "unit_id": material["unit_id"], "quantity": 25,
    })
    assert issued.status_code == 200, issued.text

    job_path = f"{path}/job-cards/{job_card['id']}"
    started = await async_client.patch(f"{job_path}/start", headers=headers, json={})
    assert started.status_code == 200, started.text
    produced = await async_client.post(f"{path}/record-production", headers=headers, json={
        "job_card_id": job_card["id"], "produced_quantity": 9, "scrap_quantity": 1,
    })
    assert produced.status_code == 200, produced.text
    finished = await async_client.patch(f"{job_path}/complete", headers=headers, json={})
    assert finished.status_code == 200, finished.text
    pending = await async_client.post(f"{path}/complete", headers=headers)
    assert pending.status_code == 200, pending.text
    assert pending.json()["status"] == "QC_PENDING"
    quality_path = "/api/v1/quality-control"
    if reject_batch:
        rejected = await async_client.post(f"{quality_path}/reject", headers=headers, json={
            "work_order_id": work_order_id,
            "reason": "Surface finish needs correction",
        })
        assert rejected.status_code == 200, rejected.text
        assert rejected.json()["result"] == "fail"
        rework = await async_client.post(f"{quality_path}/send-to-rework", headers=headers, json={
            "work_order_id": work_order_id,
            "rework_reason": "Polish before reinspection",
        })
        assert rework.status_code == 200, rework.text
        queue = await async_client.get("/api/v1/work-orders/qc/rework-queue", headers=headers)
        assert queue.status_code == 200, queue.text
        assert any(row["work_order_id"] == work_order_id for row in queue.json())
        resubmitted = await async_client.post(f"{path}/complete", headers=headers)
        assert resubmitted.status_code == 200, resubmitted.text
        assert resubmitted.json()["status"] == "QC_PENDING"

    approve_payload = {"work_order_id": work_order_id}
    approved = await async_client.post(f"{quality_path}/approve", headers=headers, json=approve_payload)
    assert approved.status_code == 200, approved.text
    assert approved.json()["result"] == "pass"
    retried = await async_client.post(f"{quality_path}/approve", headers=headers, json=approve_payload)
    assert retried.status_code == 200, retried.text
    assert retried.json()["id"] == approved.json()["id"]
    completed = await async_client.post(f"{path}/complete", headers=headers)
    assert completed.status_code == 200, completed.text
    assert completed.json()["status"] == "COMPLETED"
    closed = await async_client.post(f"{path}/close", headers=headers)
    assert closed.status_code == 200, closed.text

    final = (await async_client.get(path, headers=headers)).json()
    assert final["status"] == "CLOSED"
    assert Decimal(final["produced_quantity"]) == 9
    assert Decimal(final["scrap_quantity"]) == 1
    assert final["job_cards"][0]["status"] == "DONE"
    assert Decimal(final["materials"][0]["issued_quantity"]) == 25


@pytest.mark.asyncio
async def test_wo_immutable_fields_and_validation(
    async_client: AsyncClient, token_headers: dict, setup_bom_data: dict
):
    """Test WO lifecycle invariants and validation logic."""
    bom_id = setup_bom_data["bom_id"]
    product_id = setup_bom_data["product_id"]

    # 1. Invalid date (due before start)
    payload = {
        "product_id": str(product_id),
        "bom_id": str(bom_id),
        "planned_quantity": 5.0,
        "start_date": "2026-04-05",
        "due_date": "2026-04-01",  # Invalid
        "priority": "LOW"
    }
    resp = await async_client.post("/api/v1/work-orders", json=payload, headers=token_headers)
    assert resp.status_code == 422
    assert "date" in resp.text.lower()

    # 2. Normal Create
    payload["due_date"] = "2026-04-10"
    resp = await async_client.post("/api/v1/work-orders", json=payload, headers=token_headers)
    assert resp.status_code == 201, resp.text
    wo_id = resp.json()["id"]

    # 3. Can't complete a WO without recording production first
    resp = await async_client.post(f"/api/v1/work-orders/{wo_id}/complete", headers=token_headers)
    assert resp.status_code == 422
    assert resp.json()["error_code"] in ("INVALID_STATUS_TRANSITION", "MATERIAL_NOT_ISSUED")

    # 4. Job-card work orders cannot begin through the direct start endpoint
    resp = await async_client.post(f"/api/v1/work-orders/{wo_id}/start", headers=token_headers)
    assert resp.status_code == 400, resp.text
    assert "Start Job Card" in resp.text

    # 5. Missing BOM
    payload["bom_id"] = str(uuid4())  # Random UUID
    resp = await async_client.post("/api/v1/work-orders", json=payload, headers=token_headers)
    assert resp.status_code == 422
    assert resp.json()["error_code"] == "BOM_NOT_FOUND"
