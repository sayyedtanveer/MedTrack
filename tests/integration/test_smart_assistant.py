from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
from fastapi import Depends, FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from backend.app.infrastructure.persistence.database import Base
from backend.app.infrastructure.persistence.models.assistant_models import AssistantRecordModel
from backend.app.infrastructure.persistence.models.item_template_model import ItemTemplateModel
from backend.app.infrastructure.persistence.models.item_variant_model import ItemVariantModel
from backend.app.infrastructure.persistence.models.location_model import LocationModel
from backend.app.infrastructure.persistence.models.material_category_model import MaterialCategoryModel
from backend.app.infrastructure.persistence.models.material_model import MaterialModel
from backend.app.infrastructure.persistence.models.purchase_order_model import PurchaseOrderLineModel, PurchaseOrderModel
from backend.app.infrastructure.persistence.models.rbac_models import TenantRoleModel, TenantRolePermissionModel
from backend.app.infrastructure.persistence.models.sales_models import ClientModel, SalesOrderLineModel, SalesOrderModel
from backend.app.infrastructure.persistence.models.supplier_model import SupplierModel
from backend.app.infrastructure.persistence.models.tenant_model import TenantModel
from backend.app.infrastructure.persistence.models.unit_of_measure_model import UnitOfMeasureModel
from backend.app.infrastructure.persistence.repositories.assistant_repository import AssistantRepository
from backend.app.interfaces.api.form_validation import validate_form
from backend.app.interfaces.api.v1.dependencies.auth import get_current_user_payload
from backend.app.interfaces.api.v1.routes.assistant import router
from backend.app.interfaces.api.v1.routes.assistant_dynamic import router as query_router
from backend.app.interfaces.api.v1.routes import assistant as assistant_routes
from backend.app.interfaces.api.v1.routes.supply_chain import router as supply_chain_router


@asynccontextmanager
async def assistant_app(
    path: Path,
    claims: dict[str, str],
    *,
    initialize: bool = False,
) -> AsyncIterator[tuple[AsyncClient, async_sessionmaker]]:
    engine = create_async_engine(f"sqlite+aiosqlite:///{path.as_posix()}")
    factory = async_sessionmaker(engine, expire_on_commit=False)
    try:
        if initialize:
            async with engine.begin() as connection:
                await connection.run_sync(
                    lambda sync_connection: Base.metadata.create_all(sync_connection, tables=[
                        TenantRoleModel.__table__, TenantRolePermissionModel.__table__, AssistantRecordModel.__table__,
                        SupplierModel.__table__, PurchaseOrderModel.__table__, PurchaseOrderLineModel.__table__,
                    ])
                )

        async def payload() -> dict[str, str]:
            return claims.copy()

        app = FastAPI()
        app.state.container = SimpleNamespace(session_factory=factory)
        app.include_router(router, prefix="/api/v1", dependencies=[Depends(validate_form)])
        app.include_router(query_router, prefix="/api/v1", dependencies=[Depends(validate_form)])
        app.include_router(supply_chain_router, prefix="/api/v1", dependencies=[Depends(validate_form)])
        app.dependency_overrides[get_current_user_payload] = payload
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://assistant.test/api/v1/assistant") as client:
            yield client, factory
    finally:
        await engine.dispose()


@pytest.mark.integration
async def test_voice_transcription_is_bounded_and_requires_assistant_access(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    claims = {"tid": str(uuid4()), "sub": str(uuid4()), "role": "manager"}
    monkeypatch.setattr(assistant_routes, "voice_models", lambda: {"en-IN": tmp_path})

    async def recognize(model: Path, pcm: bytes) -> str:
        assert model == tmp_path and pcm == b"\x00\x01"
        return "show sales orders"

    monkeypatch.setattr(assistant_routes, "transcribe", recognize)
    async with assistant_app(tmp_path / "voice.sqlite", claims, initialize=True) as (client, _):
        options = await client.get("voice")
        assert options.json() == {"languages": ["en-IN"]}
        endpoint = "voice/transcribe?language=en-IN"
        headers = {"Content-Type": "audio/pcm"}
        result = await client.post(endpoint, headers=headers, content=b"\x00\x01")
        assert result.json() == {"transcript": "show sales orders"}
        assert (await client.post(endpoint, content=b"{}")).status_code == 415
        assert (await client.post(endpoint, headers=headers, content=b"\x00")).status_code == 422
        oversized = bytes(assistant_routes.MAX_PCM_BYTES + 2)
        assert (await client.post(endpoint, headers=headers, content=oversized)).status_code == 413
        claims["role"] = "client"
        assert (await client.post(endpoint, headers=headers, content=b"\x00\x01")).status_code == 403


@pytest.mark.integration
async def test_natural_commands_work_without_tenant_setup_and_respect_permissions(tmp_path: Path) -> None:
    claims = {"tid": str(uuid4()), "sub": str(uuid4()), "role": "manager"}
    async with assistant_app(tmp_path / "natural.sqlite", claims, initialize=True) as (client, factory):
        for phrase, expected_action, entity in [
            ("Brass Rod ka stock kitna bacha hai?", "inventory", "Brass Rod"),
            ("Please draft a purcase order for Aurora Metals", "create_purchase", "Aurora Metals"),
            ("Could you check the status of PO 204?", "procurement", "PO-204"),
        ]:
            response = await client.post("commands", json={"text": phrase})
            assert response.status_code == 200
            resolved = response.json()
            assert (resolved["kind"], resolved["action"]["id"], resolved["query"]) == ("action", expected_action, entity)
        async with factory() as session:
            assert await session.scalar(select(AssistantRecordModel).limit(1)) is None
            role = TenantRoleModel(id=uuid4(), tenant_id=UUID(claims["tid"]), name="manager", label="Manager")
            session.add(role)
            await session.flush()
            session.add(TenantRolePermissionModel(role_id=role.id, permission="inventory:read"))
            await session.commit()
        restricted = await client.post("commands", json={"text": "Please draft a purcase order for Aurora Metals"})
        assert restricted.json()["kind"] == "unavailable"
        progress = await client.post("commands", json={
            "text": "show my ye wala work order progress", "current_work_order_id": str(uuid4()),
        })
        assert progress.json()["kind"] == "unavailable"
        for text in ("BOM costing for Brass Valve", "How do I activate a BOM?"):
            blocked = await client.post("commands", json={"text": text})
            assert blocked.json()["kind"] == "unavailable"
        help_response = await client.post("commands", json={"text": "MedTrack help"})
        assert set(help_response.json()["search_scopes"]) == {
            "search", "inventory", "products", "workflow_help", "inventory_summary", "count_inventory", "inventory_low_stock",
        }
        available = await client.post("commands", json={"text": "मुझे Brass Rod का स्टॉक बताइए"})
        assert available.json()["action"]["id"] == "inventory"


@pytest.mark.integration
async def test_assistant_low_stock_returns_tenant_count_names_and_next_page(tmp_path: Path) -> None:
    tenant, other = uuid4(), uuid4()
    claims = {"tid": str(tenant), "sub": str(uuid4()), "role": "storekeeper"}
    async with assistant_app(tmp_path / "low-stock.sqlite", claims, initialize=True) as (client, factory):
        async with factory() as session:
            connection = await session.connection()
            tables = [MaterialCategoryModel.__table__, UnitOfMeasureModel.__table__, LocationModel.__table__, MaterialModel.__table__]
            await connection.run_sync(lambda conn: Base.metadata.create_all(conn, tables=tables))
            brass, east = uuid4(), uuid4()
            session.add_all([
                MaterialCategoryModel(id=brass, tenant_id=tenant, name="Brass",
                                      created_at=datetime.now(timezone.utc), updated_at=datetime.now(timezone.utc)),
                LocationModel(id=east, tenant_id=tenant, name="East", type="warehouse"),
            ])
            await session.flush()
            session.add_all([
                MaterialModel(tenant_id=tenant, name=f"Low material {index:02}", code=f"LOW-{index:02}",
                              current_stock=8, reserved_stock=3, reorder_level=5,
                              category_id=brass if index == 0 else None, location_id=east if index == 0 else None)
                for index in range(12)
            ])
            session.add_all([
                MaterialModel(tenant_id=tenant, name="Above reorder", code="HIGH-01", current_stock=20, reorder_level=5),
                MaterialModel(tenant_id=tenant, name="No threshold", code="NO-THRESHOLD", current_stock=0),
                MaterialModel(tenant_id=tenant, name="Deleted alert", code="DELETED", current_stock=0, reorder_level=5, is_deleted=True),
                MaterialModel(tenant_id=other, name="Other tenant private stock", code="PRIVATE", current_stock=0, reorder_level=5),
            ])
            repository = AssistantRepository(session, tenant, UUID(claims["sub"]))
            await repository.save("pattern", str(claims["sub"]), "low stock name low stock count", {
                "action_id": "reports", "query": "",
            })
            await session.commit()

        first = (await client.post("commands", json={"text": "low stock name low stock count"})).json()
        assert first["kind"] == "answer" and first["action"]["id"] == "inventory_low_stock"
        assert "Low-stock items: 12" in first["answer"]
        assert "Low material 00 (LOW-00) — Available 5 · Reorder level 5" in first["answer"]
        assert "Showing 1–10 of 12 items" in first["answer"]
        assert not any(name in first["answer"] for name in ("PRIVATE", "DELETED", "HIGH-01", "NO-THRESHOLD", "LOW-11"))
        next_page = (await client.post("commands", json={
            "text": "show more low stock items", "previous_action": "inventory_low_stock", "previous_query": first["query"],
        })).json()
        assert "Showing 11–12 of 12 items" in next_page["answer"]
        assert "LOW-11" in next_page["answer"] and "LOW-00" not in next_page["answer"]
        scoped = (await client.post("commands", json={"text": 'low stock category "Brass" warehouse "East"'})).json()
        assert "Low-stock items: 1\n" in scoped["answer"] and "LOW-00" in scoped["answer"]
        filtered = (await client.post("commands", json={"text": "low stock in warehouse East"})).json()
        assert "date filters are unavailable" in filtered["answer"] and "Low-stock items: 12" not in filtered["answer"]
        claims["tid"] = str(other)
        isolated = (await client.post("commands", json={"text": "low stock kitne hain aur naam dikhao"})).json()
        assert "Low-stock items: 1\n" in isolated["answer"] and "LOW-00" not in isolated["answer"]
        claims["role"] = "accountant"
        denied = (await client.post("commands", json={"text": "low stock count"})).json()
        assert denied["kind"] == "unavailable"


@pytest.mark.integration
async def test_sales_questions_follow_each_tenants_live_catalog(tmp_path: Path) -> None:
    footwear_tenant, ceramics_tenant = uuid4(), uuid4()
    claims = {"tid": str(footwear_tenant), "sub": str(uuid4()), "role": "manager"}
    async with assistant_app(tmp_path / "catalog.sqlite", claims, initialize=True) as (client, factory):
        async with factory() as session:
            connection = await session.connection()
            tables = [
                TenantModel.__table__, MaterialCategoryModel.__table__, MaterialModel.__table__,
                ItemTemplateModel.__table__, ItemVariantModel.__table__,
                ClientModel.__table__, SalesOrderModel.__table__, SalesOrderLineModel.__table__,
            ]
            await connection.run_sync(lambda conn: Base.metadata.create_all(conn, tables=tables))
            session.add_all([
                TenantModel(id=footwear_tenant, name="Example Trading", slug="example", currency_code="INR"),
                TenantModel(id=ceramics_tenant, name="Example Studio", slug="studio", currency_code="USD"),
            ])
            await session.commit()

        async def add_catalog_sale(tenant_id: UUID, category: str, amount: int) -> None:
            now = datetime.now(timezone.utc)
            async with factory() as session:
                group_id, template_id, variant_id, client_id, order_id = (uuid4() for _ in range(5))
                session.add(MaterialCategoryModel(
                    id=group_id, tenant_id=tenant_id, name=category, created_at=now, updated_at=now,
                ))
                session.add(ClientModel(id=client_id, tenant_id=tenant_id, code=str(client_id), name="Buyer"))
                await session.flush()
                session.add(ItemTemplateModel(
                    id=template_id, tenant_id=tenant_id, code=str(template_id), name=f"{category} model", category_id=group_id,
                ))
                await session.flush()
                session.add(ItemVariantModel(
                    id=variant_id, tenant_id=tenant_id, template_id=template_id, code=str(variant_id),
                    name=f"{category} model A", variant_key="model=a",
                ))
                await session.flush()
                for state, key, value in (("CONFIRMED", order_id, amount), ("DRAFT", uuid4(), 9999)):
                    session.add(SalesOrderModel(
                        id=key, tenant_id=tenant_id, client_id=client_id, order_number=str(key),
                        order_date=now.date().isoformat(), delivery_date=now.date().isoformat(),
                        status=state, grand_total=value+15,
                    ))
                    await session.flush()
                    session.add(SalesOrderLineModel(
                        sales_order_id=key, product_id=variant_id, product_type="variant", uom_id=uuid4(),
                        quantity=1, unit_price=value, tax_amount=15, line_total=value+15,
                    ))
                await session.commit()

        await add_catalog_sale(footwear_tenant, "Footwear", 1250)
        await add_catalog_sale(footwear_tenant, "Accessories", 500)
        await add_catalog_sale(ceramics_tenant, "Ceramics", 700)

        def answer_of(response):
            assert response.status_code == 200, response.text
            data = response.json()
            assert data["kind"] == "answer", data
            return data["answer"]

        typo = await client.post("commands", json={"text": "What is my footware sale?"})
        assert "Did you mean “Footwear”?" in answer_of(typo)
        assert "1,250.00" not in answer_of(typo)
        footwear = await client.post("commands", json={"text": "What is my footwear sale?"})
        assert "Footwear (category): 1,250.00 INR across 1 order" in answer_of(footwear)
        followup = await client.post("commands", json={
            "text": "what about this month", "previous_action": "sales_summary", "previous_query": "footwear",
        })
        assert "1,250.00 INR" in answer_of(followup)
        assert "All recorded dates" not in followup.json()["answer"]

        claims["tid"] = str(ceramics_tenant)
        ceramics = await client.post("commands", json={"text": "Ceramics ki sale kitni hui?"})
        assert "Ceramics (category): 700.00 USD" in answer_of(ceramics)
        private = await client.post("commands", json={"text": "What is my footwear sale?"})
        assert "couldn’t match" in answer_of(private) and "1,250.00" not in private.json()["answer"]

        await add_catalog_sale(ceramics_tenant, "Cycling accessories", 920)
        new_category = await client.post("commands", json={"text": "What are my cycling accessories sales?"})
        assert "Cycling accessories (category): 920.00 USD" in answer_of(new_category)

        claims["role"] = "storekeeper"
        denied = await client.post("commands", json={"text": "What is my ceramics sale?"})
        assert denied.json()["kind"] == "unavailable"


@pytest.mark.integration
async def test_clarification_is_persisted_across_app_restart_and_rechecks_rbac(tmp_path: Path) -> None:
    path = tmp_path / "assistant.sqlite"
    tenant = uuid4()
    user = uuid4()
    claims = {"tid": str(tenant), "sub": str(user), "role": "manager"}
    unfamiliar = {"text": "set up the amber paperwork"}

    async with assistant_app(path, claims, initialize=True) as (client, _):
        clarification = (await client.post("commands", json=unfamiliar)).json()
        assert clarification["kind"] == "clarify"
        assert "create_purchase" in {action["id"] for action in clarification["choices"]}
        endpoint = f"clarifications/{clarification['clarification_id']}"

        claims["sub"] = str(uuid4())
        assert (await client.post(endpoint, json={"action_id": "create_purchase", "remember": True})).json()["kind"] == "expired"
        claims["sub"] = str(user)
        claims["tid"] = str(uuid4())
        assert (await client.post(endpoint, json={"action_id": "create_purchase", "remember": True})).json()["kind"] == "expired"
        claims["tid"] = str(tenant)

        invalid = await client.post(endpoint, json={"action_id": "unregistered", "remember": True})
        assert invalid.json()["kind"] == "unavailable"
        confirmation = await client.post(endpoint, json={"action_id": "create_purchase", "remember": True})
        assert confirmation.json()["action"]["kind"] == "guide"
        assert confirmation.json()["learned"] is True
        assert (await client.post("commands", json=unfamiliar)).json()["learned"] is True

    async with assistant_app(path, claims) as (client, factory):
        after_restart = await client.post("commands", json=unfamiliar)
        assert after_restart.json()["action"]["id"] == "create_purchase"
        assert after_restart.json()["learned"] is True
        variation = (await client.post("commands", json={"text": "Could you set up the amber paperwork for me?"})).json()
        assert variation["action"]["id"] == "create_purchase" and variation["learned"]
        related = (await client.post("commands", json={"text": "amber paperwork bundle"})).json()
        assert related["kind"] == "clarify"
        assert related["choices"][0]["id"] == "create_purchase"

        invalid_purchase = await client.post(
            "http://assistant.test/api/v1/purchase-orders",
            json={
                "supplier_id": str(uuid4()),
                "lines": [{"material_id": str(uuid4()), "quantity": 1, "unit_price": 1}],
            },
        )
        assert invalid_purchase.status_code == 404
        assert invalid_purchase.json()["detail"] == "Supplier not found"

        claims["tid"] = str(uuid4())
        assert (await client.post("commands", json=unfamiliar)).json()["kind"] == "clarify"
        claims["tid"] = str(tenant)
        claims["sub"] = str(uuid4())
        assert (await client.post("commands", json=unfamiliar)).json()["kind"] == "clarify"
        claims["sub"] = str(user)

        async with factory() as session:
            role_id = uuid4()
            session.add(TenantRoleModel(id=role_id, tenant_id=tenant, name="manager", label="Manager"))
            session.add(TenantRolePermissionModel(role_id=role_id, permission="inventory:read"))
            await session.commit()
        assert (await client.post("commands", json=unfamiliar)).json()["kind"] == "unavailable"
        assert (await client.post(endpoint, json={"action_id": "create_purchase", "remember": True})).json()["kind"] == "unavailable"
        assert (await client.get("admin")).status_code == 403


@pytest.mark.integration
async def test_multilingual_search_and_model_version_from_approved_knowledge(tmp_path: Path) -> None:
    claims = {"tid": str(uuid4()), "sub": str(uuid4()), "role": "tenant_admin"}
    async with assistant_app(tmp_path / "models.sqlite", claims, initialize=True) as (client, _):
        hindi = await client.post("commands", json={"text": "सामग्री खोजो का AB-001"})
        assert hindi.json()["action"]["id"] == "inventory"
        assert hindi.json()["query"] == "AB-001"
        hinglish = await client.post("commands", json={"text": "WO-204 work order dikhao"})
        assert hinglish.json()["action"]["id"] == "manufacturing"
        assert hinglish.json()["query"] == "WO-204"
        follow_up = await client.post("commands", json={
            "text": "वही दिखाओ", "previous_action": "manufacturing", "previous_query": "WO-204",
        })
        assert follow_up.json()["query"] == "WO-204"

        knowledge = {"kind": "synonym", "phrase": "samaan", "value": "materials"}
        assert (await client.put("admin/knowledge", json=knowledge)).status_code == 204
        synonym = await client.post("commands", json={"text": "samaan AB-001"})
        assert synonym.json()["query"] == "AB-001"
        article = {"kind": "article", "phrase": "office hours", "value": "Contact your operations team."}
        assert (await client.put("admin/knowledge", json=article)).status_code == 204
        reply = await client.post("commands", json={"text": "office hours"})
        assert reply.json()["answer"] == article["value"]

        unfamiliar = {"text": "amber folder"}
        record = (await client.post("commands", json=unfamiliar)).json()
        assert record["kind"] == "clarify"
        assert (await client.post(
            f"admin/unrecognized/{record['clarification_id']}", json={"action_id": "procurement"}
        )).status_code == 204

        other_user = str(uuid4())
        initial_user = claims["sub"]
        claims["sub"] = other_user
        assert (await client.post("commands", json=unfamiliar)).json()["action"]["id"] == "procurement"
        claims["sub"] = initial_user
        model1 = (await client.post("admin/models")).json()
        model2 = (await client.post("admin/models")).json()
        assert UUID(model1["version"]) != UUID(model2["version"])
        report = (await client.get("admin")).json()
        assert [model["version"] for model in report["models"]] == [model2["version"], model1["version"]]
        variation = (await client.post("commands", json={"text": "amber folder please"})).json()
        assert variation["action"]["id"] == "procurement" and variation["learned"]
        classified = (await client.post("commands", json={"text": "amber folder paperwork"})).json()
        assert classified["kind"] == "clarify"
        assert classified["model_version"] == model2["version"]
        assert classified["choices"][0]["id"] == "procurement"

        assert (await client.delete("admin/knowledge", params={"kind": "article", "phrase": "office hours"})).status_code == 204
        assert (await client.post("commands", json={"text": "office hours"})).json()["kind"] == "clarify"


@pytest.mark.integration
async def test_assistant_purchase_search_uses_authorized_erp_records(tmp_path: Path) -> None:
    tenant, other_tenant, user = uuid4(), uuid4(), uuid4()
    supplier_id, other_supplier_id = uuid4(), uuid4()
    claims = {"tid": str(tenant), "sub": str(user), "role": "manager"}

    async with assistant_app(tmp_path / "erp.sqlite", claims, initialize=True) as (client, factory):
        async with factory() as session:
            session.add_all([
                SupplierModel(id=supplier_id, tenant_id=tenant, code="SUP-1", name="Aurora Metals"),
                SupplierModel(id=other_supplier_id, tenant_id=other_tenant, code="SUP-2", name="Aurora Metals"),
            ])
            now = datetime.now(timezone.utc)
            records = [
                (tenant, supplier_id, "PO-OLD", False, now - timedelta(days=365)),
                (tenant, supplier_id, "PO-DELETED", True, now),
                (other_tenant, other_supplier_id, "PO-OTHER", False, now),
            ]
            session.add_all(
                PurchaseOrderModel(
                    tenant_id=owner, supplier_id=supplier, po_number=number,
                    order_date=date.today(), created_by=user, is_deleted=deleted, created_at=created,
                )
                for owner, supplier, number, deleted, created in records
            )
            await session.commit()

        response = await client.post("commands", json={"text": 'purchase orders for "Aurora Metals"'})
        command = response.json()
        assert command["search_scopes"] == ["procurement"]
        assert command["query"] == "Aurora Metals"
        endpoint = "http://assistant.test/api/v1/purchase-orders"
        results = await client.get(endpoint, params={"search": command["query"], "limit": 1})
        assert results.status_code == 200
        assert [item["po_number"] for item in results.json()["items"]] == ["PO-OLD"]

        count = (await client.post("commands", json={"text": "purchase orders kitne hain?"})).json()
        assert count["kind"] == "answer"
        assert count["answer"] == "Total purchase orders: 1 (excluding deleted records)."
        query = {"intent": "list", "entity": "purchase_orders"}
        listed = (await client.post("query", json=query)).json()
        assert listed["total_available"] == 1
        assert [row["name"] for row in listed["results"]] == ["PO-OLD"]

        claims["role"] = "accountant"
        prohibited = await client.post("commands", json={"text": 'purchase orders for "Aurora Metals"'})
        assert prohibited.json()["kind"] == "unavailable"
        assert (await client.post("query", json=query)).status_code == 403
        assert (await client.post("commands", json={"text": "count purchase orders"})).json()["kind"] == "unavailable"
        assert (await client.get(endpoint, params={"search": command["query"]})).status_code == 403
