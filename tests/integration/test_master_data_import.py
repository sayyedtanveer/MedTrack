"""Regression tests for row-isolated master data import and error reporting."""
import io
from uuid import uuid4

import openpyxl
import pytest
import pytest_asyncio
from sqlalchemy import select, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.schema import CreateTable
from sqlalchemy.orm import lazyload

from backend.app.application.sales.client_import_service import ClientImportService
from backend.app.application.procurement.supplier_import_service import SupplierImportService
from backend.app.infrastructure.persistence.models.import_models import ImportSessionModel, ImportSessionRowModel
from backend.app.infrastructure.persistence.models.sales_models import ClientModel
from backend.app.infrastructure.persistence.models.supplier_model import SupplierModel


@compiles(JSONB, "sqlite")
def jsonb_for_sqlite(*args, **kwargs):
    return "JSON"


@pytest_asyncio.fixture
async def db():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        for model in (ImportSessionModel, ImportSessionRowModel, ClientModel, SupplierModel):
            await conn.execute(CreateTable(model.__table__, include_foreign_key_constraints=[]))
    factory = async_sessionmaker(engine, expire_on_commit=False, autoflush=False)
    yield factory, uuid4(), uuid4()
    await engine.dispose()


def workbook(service, rows):
    book = openpyxl.Workbook()
    sheet = book.active
    sheet.append(service.get_template_columns())
    for row in rows:
        sheet.append(row)
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


@pytest.mark.asyncio
async def test_mixed_preview_and_final_counts_and_download(db):
    factory, tenant, actor = db
    async with factory() as session:
        service = ClientImportService(session, tenant, actor)
        session_id = await service.parse_and_store_preview(workbook(service, [
            ["A", "Good A"], ["B", "Bad phone", None, "1"*21], ["C", None],
            ["A", "Repeated code"], ["D", "Good D", None, None, None, "27abcde1234f1z5"],
        ]))
        preview = await service.preview_result(session_id)
        assert (preview["total_rows"], preview["valid_rows"], preview["error_rows"]) == (5, 3, 2)
        assert [r["row_number"] for r in preview["issues"]] == [3, 4]
        assert preview["issues"][0]["errors"][0]["column"] == "Phone"
        result = await service.execute_import(session_id, "SKIP")
        assert (result["inserted"], result["updated"], result["skipped"], result["failed"]) == (2, 0, 1, 2)
        assert [(i["row_number"], i["errors"][0]["kind"]) for i in result["issues"]] == [(3,"failed"),(4,"failed"),(5,"skipped")]
        saved = (await session.execute(select(ClientModel).options(lazyload("*")).execution_options(populate_existing=True).order_by(ClientModel.code))).scalars().all()
        assert [(r.code, r.name) for r in saved] == [("A","Good A"),("D","Good D")]
        assert saved[1].gst_number == "27ABCDE1234F1Z5"
        report = openpyxl.load_workbook(io.BytesIO(await service.generate_error_report(session_id)))
        assert [row[0] for row in list(report.active.values)[1:]] == [3,4,5]
        assert len(list(report["Data"].values)) == 3
        assert await ClientImportService(session, uuid4(), actor).generate_error_report(session_id) is None
        assert await ClientImportService(session, tenant, uuid4()).generate_error_report(session_id) is None
        assert await SupplierImportService(session, tenant, actor).generate_error_report(session_id) is None


@pytest.mark.asyncio
async def test_update_same_file_and_soft_deleted_code(db):
    factory, tenant, actor = db
    async with factory() as session:
        session.add_all([ClientModel(tenant_id=tenant, code="OLD", name="Old", credit_limit=100),
                         ClientModel(tenant_id=tenant, code="DELETED", name="Deleted", is_deleted=True)])
        await session.commit()
        service = ClientImportService(session, tenant, actor)
        sid = await service.parse_and_store_preview(workbook(service, [
            ["NEW","First"], ["OLD","Updated"], ["NEW","Last"], ["DELETED","Never update"]
        ]))
        result = await service.execute_import(sid, "UPDATE")
        assert (result["inserted"],result["updated"],result["failed"]) == (1,2,1)
        rows = {r.code:r for r in (await session.execute(select(ClientModel).options(lazyload("*")).execution_options(populate_existing=True))).scalars()}
        assert rows["NEW"].name == "Last"
        assert rows["OLD"].name == "Updated" and rows["OLD"].credit_limit == 100
        assert rows["DELETED"].is_deleted and rows["DELETED"].name == "Deleted"


@pytest.mark.asyncio
async def test_fail_import_blocks_without_writing_and_can_retry(db):
    factory, tenant, actor = db
    async with factory() as session:
        svc = ClientImportService(session, tenant, actor)
        sid = await svc.parse_and_store_preview(workbook(svc, [["A","One"],["A","Two"],["B","Three"]]))
        blocked = await svc.execute_import(sid,"FAIL_IMPORT")
        assert blocked["status"] == "blocked" and blocked["not_imported"] == 2
        assert blocked["issues"][0]["row_number"] == 3
        assert not (await session.execute(select(ClientModel).options(lazyload("*")).execution_options(populate_existing=True))).scalars().all()
        result = await svc.execute_import(sid,"SKIP")
        assert (result["inserted"],result["skipped"]) == (2,1)


@pytest.mark.asyncio
async def test_supplier_import_shares_partial_behavior(db):
    factory, tenant, actor = db
    async with factory() as session:
        svc = SupplierImportService(session, tenant, actor)
        sid = await svc.parse_and_store_preview(workbook(svc, [
            ["A","Supplier A"], ["A","Repeated"], ["B","Bad rating",None,None,None,None,None,None,6],
            ["C","Supplier C"],
        ]))
        result = await svc.execute_import(sid,"SKIP")
        assert (result["inserted"],result["skipped"],result["failed"]) == (2,1,1)
        assert [r["row_number"] for r in result["issues"]] == [3,4]


@pytest.mark.asyncio
async def test_db_unique_failure_isolates_good_records(db):
    factory, tenant, actor = db
    async with factory() as session:
        # Simulate a later constraint that the preview could not know.
        await session.execute(text("CREATE UNIQUE INDEX test_client_name ON sales_clients(tenant_id,name)"))
        session.add(ClientModel(tenant_id=tenant,code="EXISTING",name="Taken"))
        await session.commit()
        svc = ClientImportService(session, tenant, actor)
        sid = await svc.parse_and_store_preview(workbook(svc, [["A","Good"],["B","Taken"],["C","Other"]]))
        result = await svc.execute_import(sid,"SKIP")
        assert (result["inserted"],result["failed"]) == (2,1)
        assert result["issues"][0]["row_number"] == 3
        assert {r.code for r in (await session.execute(select(ClientModel).options(lazyload("*")).execution_options(populate_existing=True))).scalars()} == {"EXISTING","A","C"}
