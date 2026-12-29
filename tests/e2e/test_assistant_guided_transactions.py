"""Exercise assistant guidance and the real ERP write handlers with an isolated database."""

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from uuid import UUID, uuid4

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.infrastructure.persistence.models.bom_model import BOMLineModel, BOMModel
from backend.app.infrastructure.persistence.models.finance_models import SupplierInvoiceModel
from backend.app.infrastructure.persistence.models.grn_model import GoodsReceiptNoteModel
from backend.app.infrastructure.persistence.models.item_template_model import ItemTemplateModel
from backend.app.infrastructure.persistence.models.item_variant_model import ItemVariantModel
from backend.app.infrastructure.persistence.models.material_model import MaterialModel
from backend.app.infrastructure.persistence.models.material_request_model import MaterialRequestModel
from backend.app.infrastructure.persistence.models.rfq_model import RFQModel
from backend.app.infrastructure.persistence.models.sales_models import ClientModel
from backend.app.infrastructure.persistence.models.supplier_model import SupplierModel
from backend.app.infrastructure.persistence.models.tenant_model import TenantModel
from backend.app.infrastructure.persistence.models.unit_of_measure_model import UnitOfMeasureModel
from backend.app.infrastructure.persistence.models.user_model import UserModel
from backend.app.infrastructure.security.password_hasher import BcryptPasswordHasher

API = "/api/v1"


@pytest.mark.e2e
@pytest.mark.usefixtures("seed_number_series")
async def test_assistant_guides_three_persisted_orders(
    async_client: AsyncClient, e2e_db_session: AsyncSession, test_tenant: TenantModel,
) -> None:
    suffix = uuid4().hex[:8]
    tenant_id = test_tenant.id
    user_id, unit_id, customer_id, supplier_id, material_id, template_id, variant_id, bom_id = (
        uuid4() for _ in range(8)
    )
    now = datetime.now(timezone.utc)
    customer = f"Assistant Customer {suffix}"
    supplier = f"Assistant Supplier {suffix}"
    variant = f"VALVE-{suffix}"
    password = "AssistantFixture!2026"
    email = f"assistant-{suffix}@example.com"
    e2e_db_session.add_all([
        UserModel(
            id=user_id, tenant_id=tenant_id, email=email, first_name="Assistant", last_name="Fixture",
            role="admin", hashed_password=BcryptPasswordHasher().hash(password),
        ),
        UnitOfMeasureModel(id=unit_id, tenant_id=tenant_id, code=f"E{suffix}", name="Each", created_at=now, updated_at=now),
        ClientModel(id=customer_id, tenant_id=tenant_id, code=f"C-{suffix}", name=customer),
        SupplierModel(id=supplier_id, tenant_id=tenant_id, code=f"S-{suffix}", name=supplier),
    ])
    await e2e_db_session.flush()
    e2e_db_session.add_all([
        MaterialModel(
            id=material_id, tenant_id=tenant_id, code=f"M-{suffix}", name=f"Brass Stock {suffix}",
            base_unit_id=unit_id, current_stock=100, current_cost=8,
        ),
        ItemTemplateModel(id=template_id, tenant_id=tenant_id, code=f"T-{suffix}", name=f"Valve {suffix}", base_unit_id=unit_id),
    ])
    await e2e_db_session.flush()
    e2e_db_session.add(ItemVariantModel(
        id=variant_id, tenant_id=tenant_id, template_id=template_id, code=variant, name=variant,
        variant_key="default", base_unit_id=unit_id, selling_price=Decimal("20"),
    ))
    await e2e_db_session.flush()
    e2e_db_session.add(BOMModel(
        id=bom_id, tenant_id=tenant_id, variant_id=variant_id, version="1", is_active=True, valid_from=now, created_by=user_id,
    ))
    await e2e_db_session.flush()
    e2e_db_session.add(BOMLineModel(tenant_id=tenant_id, bom_id=bom_id, material_id=material_id, unit_id=unit_id, quantity=2))
    await e2e_db_session.commit()

    login = await async_client.post(f"{API}/auth/login", json={"email": email, "password": password})
    assert login.status_code == 200, login.text
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    profile = await async_client.get(f"{API}/auth/me", headers=headers)
    assert profile.status_code == 200, profile.text
    assert "microphone=(self)" in profile.headers["Permissions-Policy"]

    async def command(text: str, action: str, query: str) -> None:
        result = await async_client.post(f"{API}/assistant/commands", headers=headers, json={"text": text})
        assert result.status_code == 200, result.text
        assert result.json()["action"]["id"] == action, result.text
        assert result.json()["query"] == query, result.text

    await command(f'create sales order for "{customer}"', "create_sales", customer)
    customers = await async_client.get(f"{API}/sales/clients", headers=headers, params={"search": customer})
    assert customers.json()["items"][0]["id"] == str(customer_id)
    today = date.today()
    due_date = (today + timedelta(days=5)).isoformat()
    sale = await async_client.post(
        f"{API}/sales/orders", headers=headers,
        json={"client_id": str(customer_id), "delivery_date": due_date, "priority": "URGENT"},
    )
    assert sale.status_code == 201, sale.text
    sale_id = sale.json()["id"]
    line = await async_client.post(
        f"{API}/sales/orders/{sale_id}/lines", headers=headers,
        json={"product_id": str(variant_id), "product_type": "variant", "uom_id": str(unit_id), "quantity": 2, "unit_price": 20},
    )
    assert line.status_code in {200, 201}, line.text
    sale_readback = await async_client.get(f"{API}/sales/orders/{sale_id}", headers=headers)
    assert sale_readback.status_code == 200, sale_readback.text
    assert sale_readback.json()["status"] == "DRAFT"
    assert sale_readback.json()["priority"] == "URGENT"
    assert Decimal(sale_readback.json()["grand_total"]) == Decimal("40")

    await command(f'"{supplier}" ke liye purchase order banao', "create_purchase", supplier)
    suppliers = await async_client.get(f"{API}/suppliers", headers=headers, params={"search": supplier, "is_active": True})
    assert suppliers.json()["items"][0]["id"] == str(supplier_id)
    purchase = await async_client.post(
        f"{API}/purchase-orders", headers=headers,
        json={
            "supplier_id": str(supplier_id), "expected_delivery": due_date,
            "lines": [{"material_id": str(material_id), "quantity": 3, "unit_price": 8}],
        },
    )
    assert purchase.status_code == 201, purchase.text
    purchase_readback = await async_client.get(f"{API}/purchase-orders/{purchase.json()['id']}", headers=headers)
    assert purchase_readback.status_code == 200, purchase_readback.text
    assert purchase_readback.json()["status"] == "draft"
    assert Decimal(str(purchase_readback.json()["total_amount"])) == Decimal("24")

    purchase_id = UUID(purchase.json()["id"])
    receipt_number, rfq_number, invoice_number = (f"{prefix}-{suffix}" for prefix in ("GRN", "RFQ", "AP"))
    material_request = MaterialRequestModel(
        id=uuid4(), tenant_id=tenant_id, item_id=material_id, item_type="material", required_quantity=3,
    )
    e2e_db_session.add_all([
        material_request,
        GoodsReceiptNoteModel(
            tenant_id=tenant_id, grn_number=receipt_number, purchase_order_id=purchase_id,
            supplier_id=supplier_id, created_by=user_id,
        ),
        RFQModel(tenant_id=tenant_id, rfq_number=rfq_number, title="Brass quote", created_by=user_id),
        SupplierInvoiceModel(
            tenant_id=tenant_id, invoice_number=invoice_number, purchase_order_id=purchase_id,
            supplier_id=supplier_id, supplier_name=supplier, invoice_date=today,
            due_date=date.fromisoformat(due_date), grand_total=24,
        ),
    ])
    await e2e_db_session.commit()

    for phrase, action, query, endpoint, field, expected in [
        ("suppliers", "suppliers", supplier, "/suppliers", "id", str(supplier_id)),
        ("goods receipts", "receipts", receipt_number, "/grn", "grn_number", receipt_number),
        ("rfqs", "rfqs", rfq_number, "/rfq", "rfq_number", rfq_number),
        ("material requests", "material_requests", f"M-{suffix}", "/material-requests", "id", str(material_request.id)),
        ("supplier invoices", "supplier_invoices", invoice_number, "/finance/supplier-invoices", "invoice_number", invoice_number),
    ]:
        await command(f"{phrase} {query}", action, query)
        matches = await async_client.get(f"{API}{endpoint}", headers=headers, params={"search": query})
        assert matches.status_code == 200, matches.text
        body = matches.json()
        items = body if isinstance(body, list) else body["items"]
        assert [row[field] for row in items] == [expected]

    await command(f'create work order for {variant}', "create_work", variant)
    await command(f"BOM costing for {variant}", "bom_details", variant)
    await command(f"show all BOM versions for {variant}", "bom_versions", variant)
    await command("How do I activate a BOM?", "workflow_help", "bom")
    versions = await async_client.get(
        f"{API}/products/{variant_id}/boms", headers=headers, params={"is_template": False},
    )
    assert versions.status_code == 200, versions.text
    assert [(bom["version"], bom["is_active"]) for bom in versions.json()["items"]] == [("1", True)]

    cost_path = f"{API}/boms/{bom_id}/cost"
    missing_cost = await async_client.get(cost_path, headers=headers)
    assert missing_cost.status_code == 200, missing_cost.text
    assert missing_cost.json()["is_complete"] is False
    assert missing_cost.json()["missing_costs"][0]["component_id"] == str(material_id)
    standard_cost = await async_client.post(
        f"{API}/inventory/materials/{material_id}/set-standard-cost",
        headers=headers, json={"new_cost": "8.00", "reason": "Configure cost for this test BOM"},
    )
    assert standard_cost.status_code == 200, standard_cost.text
    cost = await async_client.get(cost_path, headers=headers)
    assert cost.status_code == 200, cost.text
    assert cost.json()["is_complete"] is True
    assert Decimal(cost.json()["total_cost"]) == Decimal("16")
    tree = await async_client.get(f"{API}/boms/{bom_id}/tree", headers=headers)
    assert tree.status_code == 200, tree.text
    component = tree.json()["children"][0]
    assert (component["code"], component["name"]) == (f"M-{suffix}", f"Brass Stock {suffix}")
    assert Decimal(str(component["quantity"])) == 2
    assert Decimal(str(component["cost"])) == 16

    other_tenant = TenantModel(id=uuid4(), name="Other BOM tenant", slug=f"other-bom-{suffix}", status="active")
    e2e_db_session.add(other_tenant)
    await e2e_db_session.flush()
    for tenant, role in [(tenant_id, "qc"), (other_tenant.id, "admin")]:
        e2e_db_session.add(UserModel(
            id=uuid4(), tenant_id=tenant, email=f"bom-{role}-{suffix}@example.com",
            first_name="BOM", last_name="Access Fixture", role=role,
            hashed_password=BcryptPasswordHasher().hash(password),
        ))
    await e2e_db_session.commit()
    for role, expected in [("qc", 403), ("admin", 404)]:
        alternate_login = await async_client.post(
            f"{API}/auth/login", json={"email": f"bom-{role}-{suffix}@example.com", "password": password},
        )
        assert alternate_login.status_code == 200, alternate_login.text
        alternate_headers = {"Authorization": f"Bearer {alternate_login.json()['access_token']}"}
        for endpoint in (f"{API}/boms/{bom_id}", cost_path, f"{API}/boms/{bom_id}/tree"):
            forbidden_bom = await async_client.get(endpoint, headers=alternate_headers)
            assert forbidden_bom.status_code == expected, forbidden_bom.text
    products = await async_client.get(f"{API}/products/variants", headers=headers, params={"search": variant, "is_active": True})
    assert products.json()["items"][0]["id"] == str(variant_id), products.text
    preview = await async_client.get(
        f"{API}/work-orders/material-availability", headers=headers,
        params={"product_id": str(variant_id), "bom_id": str(bom_id), "quantity": 2},
    )
    assert preview.status_code == 200, preview.text
    assert Decimal(str(preview.json()["lines"][0]["required_quantity"])) == Decimal("4")
    work = await async_client.post(
        f"{API}/work-orders", headers=headers,
        json={
            "product_id": str(variant_id), "bom_id": str(bom_id), "planned_quantity": 2,
            "start_date": today.isoformat(), "due_date": due_date, "priority": "HIGH",
        },
    )
    assert work.status_code == 201, work.text
    work_readback = await async_client.get(f"{API}/work-orders/{work.json()['id']}", headers=headers)
    assert work_readback.status_code == 200, work_readback.text
    assert work_readback.json()["product_id"] == str(variant_id)
    assert Decimal(str(work_readback.json()["planned_quantity"])) == Decimal("2")

    await command("workorder kaha se banau", "create_work", "")
    work_id = work.json()["id"]
    next_step = await async_client.post(
        f"{API}/assistant/commands", headers=headers,
        json={"text": "abhi work order bana diya ab next stey kya hai", "current_work_order_id": work_id},
    )
    assert next_step.status_code == 200, next_step.text
    assert next_step.json()["action"]["id"] == "work_progress"
    progress = await async_client.get(f"{API}/work-orders/{work_id}/progress", headers=headers)
    assert progress.status_code == 200, progress.text
    assert progress.json()["status"] == "PLANNED"
    assert progress.json()["planned_quantity"] == 2
    assert progress.json()["produced_quantity"] == 0
    assert progress.json()["percent_complete"] == 0
    reference = work_readback.json()["wo_number"]
    followup = await async_client.post(
        f"{API}/assistant/commands", headers=headers,
        json={"text": reference, "previous_action": "work_progress", "awaiting_query": True},
    )
    assert followup.status_code == 200, followup.text
    assert followup.json()["action"]["id"] == "work_progress"
    assert followup.json()["query"] == reference
