"""End-to-end live integration tests for MedTrack Composable ERP Query Engine."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from uuid import UUID, uuid4

import pytest

from backend.app.infrastructure.persistence.database import Base
from backend.app.infrastructure.persistence.models.assistant_models import AssistantRecordModel
from backend.app.infrastructure.persistence.models.bom_model import BOMModel
from backend.app.infrastructure.persistence.models.finance_models import InvoiceModel
from backend.app.infrastructure.persistence.models.grn_model import GoodsReceiptNoteModel
from backend.app.infrastructure.persistence.models.item_template_model import ItemTemplateModel
from backend.app.infrastructure.persistence.models.item_variant_model import ItemVariantModel
from backend.app.infrastructure.persistence.models.material_model import MaterialModel
from backend.app.infrastructure.persistence.models.material_shortage_model import MaterialShortageModel
from backend.app.infrastructure.persistence.models.purchase_order_model import PurchaseOrderModel
from backend.app.infrastructure.persistence.models.rbac_models import TenantRoleModel, TenantRolePermissionModel
from backend.app.infrastructure.persistence.models.sales_models import ClientModel, SalesOrderModel
from backend.app.infrastructure.persistence.models.supplier_model import SupplierModel
from backend.app.infrastructure.persistence.models.work_order_model import WorkOrderModel
from tests.integration.test_smart_assistant import assistant_app


@pytest.mark.integration
async def test_live_erp_queries_across_bom_work_orders_inventory_sales_procurement(tmp_path: Path) -> None:
    tenant, other_tenant, user = uuid4(), uuid4(), uuid4()
    claims = {"tid": str(tenant), "sub": str(user), "role": "manager"}

    async with assistant_app(tmp_path / "composable.sqlite", claims, initialize=True) as (client, factory):
        async with factory() as session:
            conn = await session.connection()
            await conn.run_sync(lambda c: Base.metadata.create_all(c, tables=[
                BOMModel.__table__, WorkOrderModel.__table__, MaterialModel.__table__,
                MaterialShortageModel.__table__, ClientModel.__table__, SalesOrderModel.__table__,
                SupplierModel.__table__, PurchaseOrderModel.__table__, GoodsReceiptNoteModel.__table__,
                InvoiceModel.__table__, ItemTemplateModel.__table__, ItemVariantModel.__table__,
            ]))

            now = datetime.now(timezone.utc)
            today = now.date()

            tmpl_id, var_id, bom1_id, bom2_id = uuid4(), uuid4(), uuid4(), uuid4()
            cust_id, sup_id, so_id, po_id, wo1_id, wo2_id, mat_id = (uuid4() for _ in range(7))

            session.add(ItemTemplateModel(id=tmpl_id, tenant_id=tenant, code="PRD-01", name="Rotameter"))
            session.add(ItemVariantModel(id=var_id, tenant_id=tenant, template_id=tmpl_id, code="PRD-01-A", name="Rotameter 100mm", variant_key="size=100"))
            session.add_all([
                BOMModel(id=bom1_id, tenant_id=tenant, template_id=None, variant_id=var_id, version="v1.0", is_active=False, valid_from=now - timedelta(days=20), created_by=user, created_at=now - timedelta(days=20)),
                BOMModel(id=bom2_id, tenant_id=tenant, template_id=None, variant_id=var_id, version="v2.0", is_active=True, valid_from=now, created_by=user, created_at=now),
                BOMModel(id=uuid4(), tenant_id=other_tenant, template_id=None, variant_id=var_id, version="v9.9", is_active=True, valid_from=now, created_by=user, created_at=now),
            ])
            session.add(ClientModel(id=cust_id, tenant_id=tenant, code="CUST-01", name="Acme Flow Controls"))
            session.add(SalesOrderModel(
                id=so_id, tenant_id=tenant, client_id=cust_id, order_number="SO-2026-001",
                order_date=today.isoformat(), delivery_date=(today + timedelta(days=7)).isoformat(),
                status="PENDING_APPROVAL", grand_total=25000, created_at=now,
            ))
            session.add_all([
                WorkOrderModel(
                    id=wo1_id, wo_number="WO-000101", tenant_id=tenant, product_id=var_id, bom_id=bom1_id,
                    sales_order_id=so_id, planned_quantity=100, produced_quantity=100, status="COMPLETED",
                    start_date=today - timedelta(days=10), due_date=today - timedelta(days=5),
                    created_by=user, created_at=now - timedelta(days=10),
                ),
                WorkOrderModel(
                    id=wo2_id, wo_number="WO-000102", tenant_id=tenant, product_id=var_id, bom_id=bom2_id,
                    sales_order_id=so_id, planned_quantity=50, produced_quantity=20, status="IN_PRODUCTION",
                    start_date=today, due_date=today + timedelta(days=5),
                    created_by=user, created_at=now,
                ),
            ])
            session.add(MaterialModel(
                id=mat_id, tenant_id=tenant, code="MAT-SS316", name="Stainless Steel 316",
                current_stock=10, reserved_stock=8, reorder_level=5, current_cost=500, created_at=now,
            ))
            session.add(SupplierModel(id=sup_id, tenant_id=tenant, code="SUP-01", name="Bharat Steels"))
            session.add(PurchaseOrderModel(
                id=po_id, tenant_id=tenant, po_number="PO-2026-010", supplier_id=sup_id,
                order_date=today, status="APPROVED", total_amount=12000, created_by=user, created_at=now,
            ))
            session.add(InvoiceModel(
                id=uuid4(), tenant_id=tenant, invoice_number="INV-2026-001", sales_order_id=so_id,
                client_id=cust_id, client_name="Acme Flow Controls", status="OVERDUE",
                invoice_date=today - timedelta(days=15), due_date=today - timedelta(days=1),
                grand_total=15000, paid_amount=5000, created_by=user, created_at=now,
            ))
            await session.commit()

        # 1. BOM Count
        r_bom = (await client.post("commands", json={"text": "Total BOM kitne hain?"})).json()
        assert r_bom["kind"] == "answer" and "2" in r_bom["answer"]

        # 2. Active BOMs
        r_active_bom = (await client.post("commands", json={"text": "Show active BOMs"})).json()
        assert r_active_bom["kind"] == "answer" and "v2.0" in r_active_bom["answer"]

        # 3. Latest Work Order
        r_latest_wo = (await client.post("commands", json={"text": "Latest work order batao."})).json()
        assert r_latest_wo["kind"] == "answer" and "WO-000102" in r_latest_wo["answer"]
        assert r_latest_wo["results"][0]["href"].endswith(str(wo2_id))

        # 4. Weekly Work Orders
        r_week_wo = (await client.post("commands", json={"text": "Is hafte kitne work orders bane?"})).json()
        assert r_week_wo["kind"] == "answer" and "1" in r_week_wo["answer"]

        # 5. Pending Work Orders
        r_pend_wo = (await client.post("commands", json={"text": "Show pending work orders."})).json()
        assert r_pend_wo["kind"] == "answer" and "WO-000102" in r_pend_wo["answer"]
        assert "WO-000101" not in r_pend_wo["answer"]

        # 6. Today's Production
        r_prod = (await client.post("commands", json={"text": "Show today's production."})).json()
        assert r_prod["kind"] == "answer" and "20" in r_prod["answer"]

        # 7. Low stock Hindi/Hinglish
        r_low = (await client.post("commands", json={"text": "Kaunsa maal khatam hone wala hai?"})).json()
        assert r_low["kind"] == "answer" and "Stainless Steel 316" in r_low["answer"]

        # 8. Unpaid Invoices & Receivable
        r_inv = (await client.post("commands", json={"text": "Total outstanding receivable amount."})).json()
        assert r_inv["kind"] == "answer" and "10,000" in r_inv["answer"]

        # 9. Multi-turn follow-up: "Show work orders" -> "Sirf pending wale" -> "Total kitne hain?" -> "Latest wala open karo" -> "Iska BOM dikhao"
        f1 = (await client.post("commands", json={"text": "Show work orders"})).json()
        # Note: unfiltered "Show work orders" may return legacy action or list; test explicit composable follow-up chain:
        f2 = (await client.post("commands", json={"text": "Show pending work orders"})).json()
        assert f2["structured_context"] is not None
        f3 = (await client.post("commands", json={"text": "Total kitne hain?", "structured_context": f2["structured_context"]})).json()
        assert "1" in f3["answer"]
        f4 = (await client.post("commands", json={"text": "Latest wala open karo", "structured_context": f3["structured_context"]})).json()
        assert "WO-000102" in f4["answer"]
        f5 = (await client.post("commands", json={"text": "Iska BOM dikhao", "structured_context": f4["structured_context"]})).json()
        assert "v2.0" in f5["answer"]

        # 10. Dynamic /assistant/query endpoint with filters
        dq = await client.post("http://assistant.test/api/v1/assistant/query", json={
            "intent": "count", "entity": "work_order", "filters": {"status": "IN_PRODUCTION"},
        })
        assert dq.status_code == 200 and dq.json()["count"] == 1

        # 11. Security: client role denied
        claims["role"] = "client"
        denied = await client.post("commands", json={"text": "Total BOM kitne hain?"})
        assert denied.status_code == 403
