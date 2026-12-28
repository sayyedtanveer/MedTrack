"""Regression tests for auto-coded, row-isolated client and supplier imports."""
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
from backend.app.application.shared.import_framework import CREATE_NEW, UPDATE_EXISTING
from backend.app.infrastructure.persistence.models.import_models import ImportSessionModel, ImportSessionRowModel
from backend.app.infrastructure.persistence.models.sales_models import ClientModel
from backend.app.infrastructure.persistence.models.supplier_model import SupplierModel
from backend.app.infrastructure.persistence.models.number_series_models import (
    NumberSeriesConfigModel, NumberSeriesSequenceModel, NumberSeriesAuditLogModel,
)


@compiles(JSONB, "sqlite")
def jsonb_for_sqlite(*args, **kwargs):
    return "JSON"


@pytest_asyncio.fixture
async def db():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        for model in (ImportSessionModel, ImportSessionRowModel, ClientModel, SupplierModel,
                      NumberSeriesConfigModel, NumberSeriesSequenceModel, NumberSeriesAuditLogModel):
            await conn.execute(CreateTable(model.__table__, include_foreign_key_constraints=[]))
    factory = async_sessionmaker(engine, expire_on_commit=False, autoflush=False)
    yield factory, uuid4(), uuid4()
    await engine.dispose()


def workbook(service, rows, *, mode=CREATE_NEW, headers=None):
    book = openpyxl.Workbook()
    sheet = book.active
    sheet.append(headers or (["Code*"] if mode == UPDATE_EXISTING else []) + service.get_template_columns())
    for row in rows:
        sheet.append(row)
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


async def saved(session, model, tenant):
    result = await session.execute(select(model).options(lazyload("*")).execution_options(
        populate_existing=True).where(model.tenant_id == tenant).order_by(model.code))
    return result.scalars().all()


@pytest.mark.parametrize("service_type,model,prefix", [(ClientImportService, ClientModel, "CUST"), (SupplierImportService, SupplierModel, "SUP")])
@pytest.mark.asyncio
async def test_new_template_uses_existing_number_series_and_ignores_old_codes(db, service_type, model, prefix):
    factory, tenant, actor = db
    async with factory() as session:
        session.add_all([
            model(tenant_id=tenant, code=f"{prefix}-000001", name="Existing business", email="existing@example.com"),
            model(tenant_id=tenant, code=f"{prefix}-000002", name="Deleted business", is_deleted=True),
            model(tenant_id=uuid4(), code=f"{prefix}-000003", name="Other tenant"),
        ])
        await session.commit()
        service = service_type(session, tenant, actor)
        template = openpyxl.load_workbook(io.BytesIO(await service.download_template()))
        assert "Code" not in [cell.value for cell in template["Data"][1]]
        assert "Code*" not in [cell.value for cell in template["Data"][1]]
        sid = await service.parse_and_store_preview(workbook(service, [
            [f"{prefix}-000001", "New business", "new@example.com"],
            ["USER-CODE", "Other tenant", "other@example.com"],
            ["EXISTING", "Existing business", "existing@example.com"],
        ], headers=["Code", "Name*", "Email"]))
        preview = await service.preview_result(sid)
        assert preview["potential_duplicates"] == 1
        assert preview["issues"][0]["errors"][0]["kind"] == "warning"
        assert preview["issues"][0]["row_number"] == 4
        assert not await session.scalar(select(NumberSeriesSequenceModel.id))
        result = await service.execute_import(sid, "SKIP")
        assert (result["inserted"], result["updated"], result["skipped"], result["failed"]) == (2,0,1,0)
        records = await saved(session, model, tenant)
        assert {r.code for r in records} == {f"{prefix}-00000{i}" for i in range(1,5)}
        assert {r.name for r in records if not r.is_deleted} == {"Existing business","New business","Other tenant"}
        assert all(r.id is not None for r in records)
        assert {r.generated_code for r in (await session.execute(select(NumberSeriesAuditLogModel))).scalars()} == {f"{prefix}-000003",f"{prefix}-000004"}


@pytest.mark.asyncio
async def test_mixed_preview_and_final_counts_and_download(db):
    factory, tenant, actor = db
    async with factory() as session:
        service = ClientImportService(session, tenant, actor)
        sid = await service.parse_and_store_preview(workbook(service, [
            ["Good A"], ["Bad phone", None, "1"*21], [None, "missing@example.com"],
            [" Good A "], ["Good D", None, None, None, "27abcde1234f1z5"],
        ]))
        preview = await service.preview_result(sid)
        assert (preview["total_rows"], preview["valid_rows"], preview["error_rows"], preview["potential_duplicates"]) == (5,3,2,1)
        assert [r["row_number"] for r in preview["issues"]] == [3,4,5]
        assert preview["issues"][0]["errors"][0]["column"] == "Phone"
        result = await service.execute_import(sid, "SKIP")
        assert (result["inserted"],result["updated"],result["skipped"],result["failed"]) == (2,0,1,2)
        assert [(r["row_number"],r["errors"][0]["kind"]) for r in result["issues"]] == [(3,"failed"),(4,"failed"),(5,"skipped")]
        rows = await saved(session, ClientModel, tenant)
        assert [r.name for r in rows] == ["Good A","Good D"]
        assert rows[1].gst_number == "27ABCDE1234F1Z5"
        report = openpyxl.load_workbook(io.BytesIO(await service.generate_error_report(sid)))
        assert [row[0] for row in list(report.active.values)[1:]] == [3,4,5]
        assert len(list(report["Data"].values)) == 3
        assert "Code" not in [c.value for c in report["Data"][1]]
        assert await ClientImportService(session, uuid4(), actor).generate_error_report(sid) is None
        assert await ClientImportService(session, tenant, uuid4()).generate_error_report(sid) is None
        assert await SupplierImportService(session, tenant, actor).generate_error_report(sid) is None


@pytest.mark.parametrize("service_type,model",[(ClientImportService, ClientModel),(SupplierImportService,SupplierModel)])
@pytest.mark.asyncio
async def test_update_only_existing_export_scope_no_new_codes(db, service_type, model):
    factory, tenant, actor = db
    async with factory() as session:
        session.add_all([
            model(tenant_id=tenant, code="OLD", name="Old", email="retain@example.com"),
            model(tenant_id=tenant, code="DELETED", name="Deleted", is_deleted=True),
            model(tenant_id=uuid4(), code="FOREIGN", name="Foreign"),
        ])
        await session.commit()
        service = service_type(session, tenant, actor)
        xlsx = openpyxl.load_workbook(io.BytesIO(await service.download_template(UPDATE_EXISTING)))
        assert xlsx["Data"]["A1"].value == "Code*"
        assert [row[0] for row in list(xlsx["Data"].values)[1:]] == ["OLD"]
        sid = await service.parse_and_store_preview(workbook(service, [
            ["NEW","Do not create"], ["OLD","Updated"], ["OLD","Repeated"], ["DELETED","Never update"],["FOREIGN","Never update foreign"],
        ], mode=UPDATE_EXISTING, headers=["Code*","Name*"]), UPDATE_EXISTING)
        preview = await service.preview_result(sid)
        assert (preview["valid_rows"], preview["error_rows"]) == (1,4)
        with pytest.raises(ValueError, match="Update existing"):
            await service.execute_import(sid, "SKIP")
        result = await service.execute_import(sid, "UPDATE")
        assert (result["inserted"],result["updated"],result["failed"]) == (0,1,4)
        rows = {r.code:r for r in await saved(session, model, tenant)}
        assert set(rows) == {"OLD","DELETED"}
        assert rows["OLD"].name == "Updated" and rows["OLD"].email == "retain@example.com"
        assert rows["DELETED"].name == "Deleted"
        assert not await session.scalar(select(NumberSeriesSequenceModel.id))


@pytest.mark.asyncio
async def test_fail_import_blocks_without_writing_and_can_retry(db):
    factory, tenant, actor = db
    async with factory() as session:
        svc = ClientImportService(session, tenant, actor)
        sid = await svc.parse_and_store_preview(workbook(svc, [["One"],["One"],["Three"]]))
        blocked = await svc.execute_import(sid,"FAIL_IMPORT")
        assert blocked["status"] == "blocked" and blocked["not_imported"] == 2
        assert blocked["issues"][0]["row_number"] == 3
        assert not await saved(session,ClientModel,tenant)
        with pytest.raises(ValueError, match="Update existing"):
            await svc.execute_import(sid, "UPDATE")
        result = await svc.execute_import(sid,"SKIP")
        assert (result["inserted"],result["skipped"]) == (2,1)
        # Re-upload is detected by identity, not by user-entered code.
        retry = await svc.parse_and_store_preview(workbook(svc, [["One"],["Three"]]))
        assert (await svc.preview_result(retry))["potential_duplicates"] == 2
        result = await svc.execute_import(retry, "SKIP")
        assert (result["inserted"], result["skipped"]) == (0,2)


@pytest.mark.asyncio
async def test_supplier_import_shares_partial_behavior(db):
    factory, tenant, actor = db
    async with factory() as session:
        svc = SupplierImportService(session, tenant, actor)
        sid = await svc.parse_and_store_preview(workbook(svc, [
            ["Supplier A"], ["Supplier A"], ["Bad rating",None,None,None,None,None,None,6], ["Supplier C"],
        ]))
        result = await svc.execute_import(sid,"SKIP")
        assert (result["inserted"],result["skipped"],result["failed"]) == (2,1,1)
        assert [r["row_number"] for r in result["issues"]] == [3,4]
        assert [r.code for r in await saved(session,SupplierModel,tenant)] == ["SUP-000001","SUP-000002"]


@pytest.mark.asyncio
async def test_db_unique_failure_does_not_block_good_rows(db):
    factory, tenant, actor = db
    async with factory() as session:
        await session.execute(text("CREATE UNIQUE INDEX test_client_name ON sales_clients(tenant_id,name)"))
        session.add(ClientModel(tenant_id=tenant,code="EXISTING",name="Taken"))
        await session.commit()
        svc = ClientImportService(session, tenant, actor)
        sid = await svc.parse_and_store_preview(workbook(svc,[["Good"],["Taken"],["Other"]]))
        result = await svc.execute_import(sid,"ALLOW_DUPLICATES")
        assert (result["inserted"],result["failed"]) == (2,1)
        assert result["issues"][0]["row_number"] == 3
        assert {r.name for r in await saved(session, ClientModel, tenant)} == {"Taken","Good","Other"}


@pytest.mark.asyncio
async def test_explicit_allow_creates_new_codes_for_same_name(db):
    factory, tenant, actor = db
    async with factory() as session:
        svc = ClientImportService(session, tenant, actor)
        sid = await svc.parse_and_store_preview(workbook(svc,[["Same"],["Same"]]))
        result = await svc.execute_import(sid,"ALLOW_DUPLICATES")
        assert (result["inserted"],result["failed"]) == (2,0)
        assert [r.code for r in await saved(session,ClientModel,tenant)] == ["CUST-000001","CUST-000002"]


@pytest.mark.parametrize("service_type,model,prefix", [(ClientImportService, ClientModel, "CUST"), (SupplierImportService, SupplierModel, "SUP")])
@pytest.mark.asyncio
async def test_number_series_recovers_when_existing_codes_exceed_retry_limit(db, service_type, model, prefix):
    factory, tenant, actor = db
    async with factory() as session:
        session.add_all([model(tenant_id=tenant,code=f"{prefix}-{n:06}",name=f"Existing {n}",is_deleted=n%2==0)
                         for n in range(1,151)])
        await session.commit()
        svc=service_type(session,tenant,actor)
        sid=await svc.parse_and_store_preview(workbook(svc,[["New business"]]))
        result=await svc.execute_import(sid,"SKIP")
        assert result["inserted"]==1 and result["failed"]==0
        assert next(r for r in await saved(session,model,tenant) if r.name=="New business").code == f"{prefix}-000151"


@pytest.mark.asyncio
async def test_duplicate_added_after_preview_detected_on_confirm(db):
    factory, tenant, actor = db
    async with factory() as session:
        svc=ClientImportService(session,tenant,actor)
        sid=await svc.parse_and_store_preview(workbook(svc,[["New contact","new@example.com"],["Good"]]))
        assert (await svc.preview_result(sid))["potential_duplicates"]==0
        session.add(ClientModel(tenant_id=tenant,code="OTHER",name="New contact",email="NEW@example.com"))
        await session.commit()
        result=await svc.execute_import(sid,"SKIP")
        assert (result["inserted"],result["skipped"])==(1,1)
        assert "Email matches existing record OTHER" in result["issues"][0]["errors"][0]["error"]


@pytest.mark.parametrize("path,service_type,model,prefix", [
    ("/api/v1/sales/clients/import",ClientImportService,ClientModel,"CUST"),
    ("/api/v1/suppliers/import",SupplierImportService,SupplierModel,"SUP"),
])
@pytest.mark.asyncio
async def test_http_import_modes_and_error_report(db,path,service_type,model,prefix):
    # Exercise real FastAPI routes, form parsing, permission dependency
    # and session lifecycle against an isolated database.
    from fastapi import FastAPI
    from httpx import ASGITransport, AsyncClient
    from types import SimpleNamespace
    from backend.app.interfaces.api.sales.routes import router as sales_router
    from backend.app.interfaces.api.v1.routes.supply_chain import router as supplier_router
    from backend.app.interfaces.api.v1.dependencies.auth import get_current_role,get_current_user_id,get_current_tenant_id
    factory, tenant, actor = db
    app = FastAPI()
    app.state.container=SimpleNamespace(session_factory=factory)
    app.include_router(sales_router,prefix="/api/v1")
    app.include_router(supplier_router,prefix="/api/v1")
    app.dependency_overrides[get_current_role]=lambda:"admin"
    app.dependency_overrides[get_current_tenant_id]=lambda:tenant
    app.dependency_overrides[get_current_user_id]=lambda:actor
    async with factory() as session:
        service=service_type(session,tenant,actor)
        content=workbook(service,[["CUST-999999","New company"],["INVALID",None]],headers=["Code","Name*"])
    async with AsyncClient(transport=ASGITransport(app=app),base_url="http://test") as api:
        template=await api.get(path+"/template")
        assert template.status_code==200
        assert "Code" not in [c.value for c in openpyxl.load_workbook(io.BytesIO(template.content))["Data"][1]]
        preview=await api.post(path+"/preview",files={"file":("old.xlsx",content)},data={"mode":"CREATE_NEW"})
        assert preview.status_code==200,preview.text
        data=preview.json()
        assert data["mode"]=="CREATE_NEW" and data["error_rows"]==1
        confirm=await api.post(path+"/confirm",data={"session_id":data["session_id"],"duplicate_strategy":"SKIP"})
        assert confirm.status_code==200,confirm.text
        assert confirm.json()["inserted"]==1
        report=await api.get(path+"/"+data["session_id"]+"/errors")
        assert report.status_code==200
        assert "Code" not in [c.value for c in openpyxl.load_workbook(io.BytesIO(report.content))["Data"][1]]
        export=await api.get(path+"/template",params={"mode":"UPDATE_EXISTING"})
        assert export.status_code==200
        book=openpyxl.load_workbook(io.BytesIO(export.content))
        assert book["Data"]["A2"].value==f"{prefix}-000001"
        book["Data"]["B2"]="Updated name"
        out=io.BytesIO();book.save(out)
        preview=await api.post(path+"/preview",files={"file":("update.xlsx",out.getvalue())},data={"mode":"UPDATE_EXISTING"})
        assert preview.status_code==200,preview.text
        confirm=await api.post(path+"/confirm",data={"session_id":preview.json()["session_id"],"duplicate_strategy":"UPDATE"})
        assert confirm.status_code==200,confirm.text
        assert confirm.json()["updated"]==1 and confirm.json()["inserted"]==0
    async with factory() as session:
        assert [(r.code,r.name) for r in await saved(session,model,tenant)]==[(f"{prefix}-000001","Updated name")]
