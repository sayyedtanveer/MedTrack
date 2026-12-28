"""Regression coverage for request timing, bounded diagnostics and response latency."""
import asyncio
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from fastapi import FastAPI, Request
from httpx import ASGITransport, AsyncClient
from sqlalchemy import event, text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.schema import CreateTable

from backend.app.application.rbac.service import get_effective_role_permissions
from backend.app.infrastructure.logging.error_logger import ErrorLogger
from backend.app.infrastructure.persistence.database import instrument_database
from backend.app.infrastructure.persistence.models.rbac_models import TenantRoleModel, TenantRolePermissionModel
from backend.app.interfaces.api.v1.middleware.error_logging_middleware import ErrorLoggingMiddleware
from backend.app.interfaces.api.v1.middleware.timing_middleware import TimingMiddleware


@pytest.mark.asyncio
async def test_query_metrics_include_child_task_and_reset_each_request(caplog):
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    instrument_database(engine)
    app = FastAPI()

    @app.middleware("http")
    async def nested_middleware(request, call_next):
        return await call_next(request)

    app.add_middleware(TimingMiddleware)

    @app.get("/queries/{count}")
    async def queries(count: int):
        async with engine.connect() as connection:
            for _ in range(count):
                await connection.execute(text("SELECT 1"))
        return {"ok": True}

    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as client:
            responses = await asyncio.gather(client.get("/queries/2"), client.get("/queries/1"))
            assert all(response.status_code == 200 for response in responses)
        logs = [record.getMessage() for record in caplog.records if record.name == "performance_profiler"]
        assert any("/queries/2" in log and "Query Count         : 2" in log for log in logs)
        assert any("/queries/1" in log and "Query Count         : 1" in log for log in logs)
        assert all("Connection Checkouts: 1" in log for log in logs)
        assert all("Payload Size        : unknown" not in log for log in logs)
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_slow_error_log_does_not_hold_response_and_redacts_body():
    app = FastAPI()
    error_logger = ErrorLogger(session_factory=AsyncMock())
    app.state.container = SimpleNamespace(error_logger=error_logger)
    app.add_middleware(ErrorLoggingMiddleware)
    # MedTrack has several enclosing BaseHTTPMiddleware layers.
    app.add_middleware(TimingMiddleware)
    response_sent = asyncio.Event()
    allow_save = asyncio.Event()
    saving = asyncio.Event()
    captured = []

    async def slow_save(log):
        captured.append(log)
        saving.set()
        await allow_save.wait()
        return log

    error_logger._repository.save_error = slow_save

    @app.post("/broken")
    async def broken(request: Request):
        await request.json()
        raise AttributeError("ModelField has no attribute type_")

    async def observed_app(scope, receive, send):
        async def observe_send(message):
            await send(message)
            if message["type"] == "http.response.body" and not message.get("more_body", False):
                response_sent.set()
        await app(scope, receive, observe_send)

    async with AsyncClient(transport=ASGITransport(app=observed_app), base_url="http://testserver") as client:
        task = asyncio.create_task(client.post("/broken", json={"password": "fake-secret", "name": "Test"}))
        try:
            # ASGITransport awaits response background tasks, but the network
            # response must already have been emitted while the DB is blocked.
            await asyncio.wait_for(response_sent.wait(), 2)
            await asyncio.wait_for(saving.wait(), 2)
            assert not task.done()
        finally:
            allow_save.set()
            response = await task
        assert response.status_code == 500
        assert response.json()["error"]["code"] == "INTERNAL_ERROR"
        assert str(captured[0].trace_id) == response.json()["error"]["trace_id"]
        assert captured[0].file_name == "test_request_performance.py"
        assert json.loads(captured[0].request_body) == {"password": "[REDACTED]", "name": "Test"}


@pytest.mark.asyncio
async def test_large_and_malformed_body_never_logs_raw_secrets():
    error_logger = ErrorLogger(session_factory=AsyncMock())
    for raw, truncated in [(b'{"password":"fake-secret","other":"' + b'x' * 6000, True),
                           (b'{"password":"fake-secret"', False)]:
        request = SimpleNamespace(method="POST", body=AsyncMock(return_value=raw))
        logged, was_truncated = await error_logger._extract_request_body(request)
        assert was_truncated is truncated
        assert "fake-secret" not in (logged or "")


@pytest.mark.asyncio
async def test_rbac_uses_one_query_and_keeps_tenant_specific_grants():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    factory = async_sessionmaker(engine, expire_on_commit=False)
    first, second, empty = uuid4(), uuid4(), uuid4()
    try:
        async with engine.begin() as connection:
            for model in (TenantRoleModel, TenantRolePermissionModel):
                await connection.execute(CreateTable(model.__table__, include_foreign_key_constraints=[]))
        async with factory() as session:
            session.add_all([
                TenantRoleModel(tenant_id=first, name="supplier", label="Supplier", permissions=[TenantRolePermissionModel(permission="procurement:pricing:read")]),
                TenantRoleModel(tenant_id=second, name="supplier", label="Supplier", permissions=[TenantRolePermissionModel(permission="inventory:read")]),
                TenantRoleModel(tenant_id=empty, name="supplier", label="Supplier", permissions=[]),
            ])
            await session.commit()
        statements = []

        @event.listens_for(engine.sync_engine, "before_cursor_execute")
        def count(conn, cursor, statement, parameters, context, executemany):
            statements.append(statement)

        for tenant, expected in ((first, {"procurement:pricing:read"}), (second, {"inventory:read"}), (empty, set())):
            statements.clear()
            async with factory() as session:
                effective = await get_effective_role_permissions(session, tenant, "supplier")
            assert effective.source == "database"
            assert effective.permissions == expected
            assert len(statements) == 1
        async with factory() as session:
            effective = await get_effective_role_permissions(session, uuid4(), "supplier")
            assert effective.source == "default"
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_storekeeper_queues_use_constant_queries_and_tenant_scoped_quantities():
    from datetime import date
    from backend.app.application.inventory.services.storekeeper_service import StorekeeperService
    from backend.app.infrastructure.persistence.models.material_model import MaterialModel
    from backend.app.infrastructure.persistence.models.material_shortage_model import MaterialShortageModel
    from backend.app.infrastructure.persistence.models.purchase_order_model import PurchaseOrderLineModel, PurchaseOrderModel
    from backend.app.infrastructure.persistence.models.work_order_model import WorkOrderModel, WorkOrderMaterialModel

    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    try:
        async with engine.begin() as connection:
            for model in (MaterialModel, MaterialShortageModel, PurchaseOrderModel, PurchaseOrderLineModel,
                          WorkOrderModel, WorkOrderMaterialModel):
                await connection.execute(CreateTable(model.__table__, include_foreign_key_constraints=[]))

        factory = async_sessionmaker(engine, expire_on_commit=False)
        tenant, other_tenant, user, supplier, material, covered_material = [uuid4() for _ in range(6)]
        partial_wo, complete_wo, other_wo, po, other_po = [uuid4() for _ in range(5)]
        today = date.today()
        async with factory() as session:
            session.add_all([
                MaterialModel(id=material, tenant_id=tenant, code="RAW", name="Raw", material_type="raw"),
                MaterialModel(id=covered_material, tenant_id=tenant, code="COVER", name="Covered", material_type="raw"),
                *[WorkOrderModel(
                    id=wo_id, tenant_id=tid, wo_number=number, product_id=uuid4(), bom_id=uuid4(),
                    planned_quantity=10, status="MATERIAL_RESERVED", start_date=today, due_date=today, created_by=user,
                ) for wo_id, tid, number in [(partial_wo, tenant, "PARTIAL"), (complete_wo, tenant, "COMPLETE"),
                                              (other_wo, other_tenant, "OTHER")]],
                *[WorkOrderMaterialModel(
                    work_order_id=wo_id, material_id=material, unit_id=uuid4(), required_quantity=10, issued_quantity=issued,
                ) for wo_id, issued in [(partial_wo, 4), (complete_wo, 10), (other_wo, 4)]],
                *[MaterialShortageModel(
                    tenant_id=tid, work_order_id=wo_id, material_id=mat, required_quantity=10,
                    available_quantity=0, shortage_quantity=10, status="open",
                ) for tid, wo_id, mat in [(tenant, partial_wo, material), (tenant, complete_wo, material),
                                          (tenant, complete_wo, covered_material), (other_tenant, other_wo, material)]],
                *[PurchaseOrderModel(id=po_id, tenant_id=tid, po_number=number, supplier_id=supplier,
                                     order_date=today, status="approved", created_by=user)
                  for po_id, tid, number in [(po, tenant, "PO1"), (other_po, other_tenant, "PO2")]],
                PurchaseOrderLineModel(tenant_id=tenant, purchase_order_id=po, material_id=material,
                                       quantity=5, received_quantity=1),
                PurchaseOrderLineModel(tenant_id=tenant, purchase_order_id=po, material_id=material,
                                       quantity=100, is_deleted=True),
                PurchaseOrderLineModel(tenant_id=tenant, purchase_order_id=po, material_id=covered_material,
                                       quantity=10),
                PurchaseOrderLineModel(tenant_id=other_tenant, purchase_order_id=other_po, material_id=material,
                                       quantity=100),
            ])
            await session.commit()

        statements = []

        def record(conn, cursor, statement, parameters, context, executemany):
            if statement.lstrip().upper().startswith("SELECT"):
                statements.append(statement)

        event.listen(engine.sync_engine, "before_cursor_execute", record)
        async with factory() as session:
            service = StorekeeperService(session)
            shortages = await service.get_shortage_queue(tenant_id=tenant)
            assert len(statements) == 1
            assert len(shortages) == 2
            statements.clear()
            assert await service.get_shortage_count(tenant_id=tenant) == 2
            assert len(statements) == 1
            assert all(row["material_code"] == "RAW" for row in shortages)
            assert {row["wo_number"] for row in shortages} == {"PARTIAL", "COMPLETE"}
            statements.clear()
            partial = await service.get_partially_issued_wo(tenant_id=tenant)
            assert len(statements) == 1
            assert [row["work_order_id"] for row in partial] == [partial_wo]
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_client_portal_batch_selects_only_latest_active_tenant_deliveries():
    from datetime import datetime, timedelta, timezone
    from backend.app.application.client_portal.service import ClientPortalService
    from backend.app.infrastructure.persistence.models.delivery_model import DeliveryOrderModel

    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    try:
        async with engine.begin() as connection:
            # Delivery lines aren't needed for the list tracking summary.
            await connection.execute(CreateTable(DeliveryOrderModel.__table__, include_foreign_key_constraints=[]))
        factory = async_sessionmaker(engine, expire_on_commit=False)
        tenant, other_tenant, order1, order2, missing, user = [uuid4() for _ in range(6)]
        now = datetime.now(timezone.utc)
        async with factory() as session:
            session.add_all([
                DeliveryOrderModel(
                    tenant_id=tid, sales_order_id=order_id, delivery_number=number,
                    created_by=user, created_at=now + timedelta(days=days), is_deleted=deleted,
                ) for tid, order_id, number, days, deleted in [
                    (tenant, order1, "OLD", 0, False),
                    (tenant, order1, "CURRENT", 1, False),
                    (tenant, order1, "DELETED", 2, True),
                    (other_tenant, order1, "OTHER-TENANT", 3, False),
                    (tenant, order2, "SECOND", 0, False),
                ]
            ])
            await session.commit()
        statements = []
        event.listen(engine.sync_engine, "before_cursor_execute",
                     lambda conn, cursor, statement, parameters, context, executemany: statements.append(statement))
        async with factory() as session:
            service = ClientPortalService(
                session=session, password_hasher=None, jwt_handler=None, email_service=None, environment="test",
            )
            deliveries = await service._latest_deliveries(tenant, [order1, order2, missing])
            assert {key: delivery.delivery_number for key, delivery in deliveries.items()} == {
                order1: "CURRENT", order2: "SECOND",
            }
            assert len(statements) == 1
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_delivery_dashboard_uses_mapped_fields_and_four_queries():
    from datetime import datetime, timedelta, timezone
    from backend.app.application.delivery.services.delivery_service import DeliveryService
    from backend.app.infrastructure.persistence.models.delivery_model import DeliveryOrderModel
    from backend.app.infrastructure.persistence.models.sales_models import SalesOrderModel

    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    try:
        async with engine.begin() as connection:
            for model in (SalesOrderModel, DeliveryOrderModel):
                await connection.execute(CreateTable(model.__table__, include_foreign_key_constraints=[]))
        factory = async_sessionmaker(engine, expire_on_commit=False)
        tenant, other_tenant, order, other_order, client, user = [uuid4() for _ in range(6)]
        now = datetime.now(timezone.utc)
        async with factory() as session:
            session.add_all([
                SalesOrderModel(
                    id=order_id, tenant_id=tid, client_id=client, order_number=number,
                    order_date=now.date().isoformat(), delivery_date=now.date().isoformat(),
                    expected_delivery_date=(now-timedelta(days=1)).date(),
                ) for tid, order_id, number in [(tenant, order, "SO"), (other_tenant, other_order, "OTHER")]
            ])
            session.add_all([
                DeliveryOrderModel(
                    tenant_id=tid, sales_order_id=order_id, delivery_number=number, status=status,
                    created_by=user, shipped_at=now, delivered_at=now if status=="DELIVERED" else None,
                ) for tid, order_id, number, status in [
                    (tenant, order, "PACK", "PACKING"), (tenant, order, "SHIP", "SHIPPED"),
                    (tenant, order, "TRANSIT", "IN_TRANSIT"), (tenant, order, "DONE", "DELIVERED"),
                    (other_tenant, other_order, "OTHER", "SHIPPED"),
                ]
            ])
            await session.commit()
        statements = []
        event.listen(engine.sync_engine, "before_cursor_execute",
                     lambda conn, cursor, statement, parameters, context, executemany: statements.append(statement))
        async with factory() as session:
            result = await DeliveryService(session).get_delivery_dashboard(tenant, user)
            assert len(statements) == 4
            assert result["dispatch_queue"][0]["client_id"] == str(client)
            assert result["dispatch_queue"][0]["sales_order_number"] == "SO"
            assert len(result["in_transit_queue"]) == 2
            assert result["completed_queue"][0]["delivery_date"] is not None
            assert result["metrics"] == {
                "total_deliveries_this_month": 1, "pending_dispatch": 1,
                "in_transit": 2, "overdue_deliveries": 2,
            }
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_legacy_delivery_confirmation_sets_persisted_timestamp_and_notes():
    from backend.app.application.delivery.services.delivery_service import DeliveryService
    from backend.app.infrastructure.persistence.models.delivery_model import DeliveryOrderModel

    tenant, order_id, delivery_id, user = [uuid4() for _ in range(4)]
    delivery = DeliveryOrderModel(
        id=delivery_id, tenant_id=tenant, sales_order_id=order_id, status="IN_TRANSIT",
        delivery_number="DO", created_by=user, notes="Packing note",
    )
    order = SimpleNamespace(status="SHIPPED", updated_at=None)
    session = AsyncMock()
    session.execute.side_effect = [
        SimpleNamespace(scalar_one_or_none=lambda: delivery),
        SimpleNamespace(scalar_one_or_none=lambda: order),
    ]
    service = DeliveryService(session)
    service.workflow_service.on_order_delivered = AsyncMock()
    response = await service.confirm_delivery(tenant, delivery_id, "Received", user)
    assert delivery.status == order.status == "DELIVERED"
    assert delivery.delivered_at is not None
    assert delivery.notes == "Packing note\nReceived"
    assert response["delivery_date"] == delivery.delivered_at.isoformat()
    service.workflow_service.on_order_delivered.assert_awaited_once_with(
        tenant_id=tenant, sales_order_id=order_id,
    )


@pytest.mark.asyncio
async def test_durable_error_spool_replays_after_restart_and_duplicate_ack(tmp_path):
    from backend.app.infrastructure.logging.error_queue import DurableErrorLogQueue
    from backend.app.infrastructure.logging.models import ErrorLogModel
    from backend.app.infrastructure.logging.repository import ErrorLogRepository
    from sqlalchemy import func, select
    from datetime import datetime, timezone

    spool_path = str(tmp_path / "private" / "errors.sqlite3")
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    try:
        async with engine.begin() as connection:
            await connection.execute(CreateTable(ErrorLogModel.__table__))
        factory = async_sessionmaker(engine, expire_on_commit=False)
        first = DurableErrorLogQueue(spool_path, max_size=2)
        payloads = [
            dict(id=str(uuid4()), trace_id=str(uuid4()), timestamp=datetime.now(timezone.utc).isoformat(),
                 status_code=500, error_code="INTERNAL_ERROR", error_type="ValueError",
                 error_message="synthetic test", path="/test", method="GET", request_body_truncated=False)
            for _ in range(3)
        ]
        for payload in payloads:
            assert await first.enqueue(payload)
        # Re-open as a new process would; oldest entry was explicitly discarded.
        second = DurableErrorLogQueue(spool_path, max_size=2)
        assert await second.peek() == payloads[1:]
        repo = ErrorLogRepository(factory)
        await repo.replay_errors(await second.peek())
        # Simulate a crash after DB commit, before acknowledging the spool.
        logger = ErrorLogger(factory, retry_queue=second)
        assert await logger.replay_pending_errors() == 2
        assert await second.peek() == []
        async with factory() as session:
            assert await session.scalar(select(func.count()).select_from(ErrorLogModel)) == 2
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_failed_error_insert_is_durably_queued_and_redacted(tmp_path):
    from backend.app.infrastructure.logging.error_queue import DurableErrorLogQueue
    queue = DurableErrorLogQueue(str(tmp_path / "spool.sqlite3"))
    logger = ErrorLogger(AsyncMock(), retry_queue=queue)
    logger._repository.save_error = AsyncMock(return_value=None)
    request = Request({"type":"http", "method":"POST", "path":"/login", "headers":[],
                       "query_string":b"", "state":{"error_log_body":b'{"password":"secret","name":"test"}'}})
    await logger.log_error(request, ValueError("synthetic"), str(uuid4()), read_request_body=False)
    pending = await queue.peek()
    assert len(pending) == 1
    assert "secret" not in pending[0]["request_body"]
    assert json.loads(pending[0]["request_body"])["name"] == "test"


@pytest.mark.asyncio
async def test_mrp_bulk_approval_single_statement_and_tenant_guard():
    from datetime import date
    from sqlalchemy import select
    from backend.app.application.supply_chain.mrp_service import MRPService
    from backend.app.infrastructure.persistence.models.mrp_model import MRPSuggestionModel

    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    try:
        async with engine.begin() as con:
            await con.execute(CreateTable(MRPSuggestionModel.__table__, include_foreign_key_constraints=[]))
        factory = async_sessionmaker(engine, expire_on_commit=False)
        tenant, other_tenant = uuid4(), uuid4()
        ids = [uuid4() for _ in range(5)]
        async with factory() as session:
            session.add_all([
                MRPSuggestionModel(id=id_, tenant_id=tid, material_id=uuid4(), material_code="MAT",
                    material_name="Test", order_by_date=date.today(), need_by_date=date.today(), status=status)
                for id_, tid, status in zip(ids, [tenant]*4+[other_tenant], ["pending","rejected","converted","approved","pending"])
            ])
            await session.commit()
        statements = []
        event.listen(engine.sync_engine, "before_cursor_execute",
                     lambda conn, cursor, statement, parameters, context, executemany: statements.append(statement))
        async with factory() as session:
            result = await MRPService(session).bulk_approve(tenant, [str(id_) for id_ in ids]+[str(ids[0]),"invalid"])
            assert result == {"approved": 4}
            assert len(statements) == 1
            states = dict((await session.execute(select(MRPSuggestionModel.id, MRPSuggestionModel.status))).all())
            assert [states[id_] for id_ in ids] == ["approved","approved","converted","approved","pending"]
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_finance_revenue_grouped_in_database_with_tenant_and_date_filters():
    from datetime import date, timedelta
    from backend.app.application.finance.finance_service import FinanceService
    from backend.app.infrastructure.persistence.models.finance_models import InvoiceModel

    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    try:
        async with engine.begin() as con:
            await con.execute(CreateTable(InvoiceModel.__table__, include_foreign_key_constraints=[]))
        factory = async_sessionmaker(engine, expire_on_commit=False)
        tenant, other = uuid4(), uuid4()
        today = date.today()
        async with factory() as session:
            session.add_all([
                InvoiceModel(tenant_id=tid, invoice_number=f"INV-{i}", invoice_date=when, due_date=today,
                    client_id=uuid4(), client_name="Test", grand_total=amount, paid_amount=paid, is_deleted=deleted)
                for i, (tid, when, amount, paid, deleted) in enumerate([
                    (tenant,today,100.25,20.1,False),(tenant,today,50.75,10.9,False),
                    (other,today,999,0,False),(tenant,today,999,0,True),
                    (tenant,today-timedelta(days=400),999,0,False),
                ])
            ])
            await session.commit()
        statements = []
        event.listen(engine.sync_engine, "before_cursor_execute",
                     lambda conn,cursor,statement,parameters,context,executemany:statements.append(statement))
        async with factory() as session:
            rows = await FinanceService(session).get_revenue_by_month(tenant, months=6)
            assert rows == [{"month":today.strftime("%Y-%m"),"invoice_count":2,"revenue":151.0,"collected":31.0}]
            assert len(statements) == 1 and "GROUP BY" in statements[0]
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_stock_preview_uses_one_unlocked_query_and_excludes_vendor_stock():
    from backend.app.application.manufacturing.services.inventory_service import InventoryService
    from backend.app.infrastructure.persistence.models.material_model import MaterialModel
    from backend.app.infrastructure.persistence.models.location_model import LocationModel
    from backend.app.infrastructure.persistence.models.stock_level_model import StockLevelModel

    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    try:
        async with engine.begin() as con:
            for model in (MaterialModel,LocationModel,StockLevelModel):
                await con.execute(CreateTable(model.__table__, include_foreign_key_constraints=[]))
        factory = async_sessionmaker(engine, expire_on_commit=False)
        tenant, warehouse, vendor, mat, fallback = [uuid4() for _ in range(5)]
        async with factory() as session:
            session.add_all([
                LocationModel(id=warehouse,tenant_id=tenant,name="Warehouse",type="warehouse"),
                LocationModel(id=vendor,tenant_id=tenant,name="Vendor",type="subcontractor"),
                MaterialModel(id=mat,tenant_id=tenant,code="M1",name="M1",current_stock=100,reserved_stock=2),
                MaterialModel(id=fallback,tenant_id=tenant,code="M2",name="M2",current_stock=10,reserved_stock=3),
                StockLevelModel(tenant_id=tenant,material_id=mat,location_id=warehouse,stock_status="available",quantity=5),
                StockLevelModel(tenant_id=tenant,material_id=mat,location_id=vendor,stock_status="available",quantity=90),
                StockLevelModel(tenant_id=tenant,material_id=mat,location_id=warehouse,stock_status="quarantine",quantity=5),
            ])
            await session.commit()
        statements=[]
        event.listen(engine.sync_engine,"before_cursor_execute",
                     lambda conn,cursor,statement,parameters,context,executemany:statements.append(statement))
        async with factory() as session:
            actual=await InventoryService(session).preview_available_stock(tenant_id=tenant,material_ids={mat,fallback})
            assert actual=={mat:3,fallback:7}
            assert len(statements)==1 and "FOR UPDATE" not in statements[0]
            with pytest.raises(ValueError):
                await InventoryService(session).preview_available_stock(tenant_id=uuid4(),material_ids={mat})
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_mrp_page_limit_summary_and_status_filter_are_independent():
    from datetime import date, timedelta
    from backend.app.application.supply_chain.mrp_service import MRPService
    from backend.app.infrastructure.persistence.models.mrp_model import MRPSuggestionModel

    engine=create_async_engine("sqlite+aiosqlite:///:memory:")
    try:
        async with engine.begin() as con:
            await con.execute(CreateTable(MRPSuggestionModel.__table__,include_foreign_key_constraints=[]))
        factory=async_sessionmaker(engine,expire_on_commit=False)
        tenant, other=uuid4(),uuid4()
        today=date.today()
        async with factory() as session:
            session.add_all([
                MRPSuggestionModel(tenant_id=tid,material_id=uuid4(), material_code=f"M{i}",material_name="Test",
                    status=status,net_requirement=10,order_by_date=today,need_by_date=today+timedelta(days=delta),
                    lead_time_days=3,supplier_id=uuid4() if has_supplier else None,supplier_name="Supplier" if has_supplier else "No Supplier")
                for i,(tid,status,delta,has_supplier) in enumerate([
                    (tenant,"pending",-1,False),(tenant,"pending",2,True),(tenant,"approved",1,True),
                    (other,"pending",1,False),
                ])
            ])
            await session.commit()
        async with factory() as session:
            result=await MRPService(session).get_suggestions_page(tenant,"pending",1,1)
            assert len(result["items"])==1 and result["total"]==2
            assert result["summary"]=={"total":3,"pending":2,"approved":1,"rejected":0,"converted":0,"totalNet":30}
            assert result["exceptions"]=={"overdue":1,"no_supplier":1,"lead_time_risk":1}
            second=await MRPService(session).get_suggestions_page(tenant,"pending",2,1)
            assert result["items"][0]["id"]!=second["items"][0]["id"]
    finally:
        await engine.dispose()
