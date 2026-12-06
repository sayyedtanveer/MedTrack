import io
from datetime import datetime, timezone
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import httpx
import pytest
import pytest_asyncio
from fastapi import FastAPI, UploadFile
from starlette.datastructures import Headers
from sqlalchemy import event, func, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.schema import CreateTable

from backend.app.application.sales.services.client_history_service import ArchiveMetadata, ClientHistoryService
from backend.app.infrastructure.persistence.models.die_model import DieModel, WorkOrderDieModel
from backend.app.infrastructure.persistence.models.audit_log_model import AuditLogModel
from backend.app.infrastructure.persistence.models.client_history_file_model import ClientHistoryFileModel
from backend.app.infrastructure.persistence.models.document_model import DocumentModel
from backend.app.infrastructure.persistence.models.finance_models import InvoiceModel
from backend.app.infrastructure.persistence.models.item_variant_model import ItemVariantModel
from backend.app.infrastructure.persistence.models.sales_models import ClientModel, SalesOrderModel, SalesOrderLineModel, SalesOrderDocumentModel, SalesOrderDieModel
from backend.app.infrastructure.persistence.models.technical_document_model import TechnicalDocumentModel, FileAttachmentModel, DocumentRevisionModel, DocumentAssociationModel
from backend.app.infrastructure.persistence.models.work_order_model import WorkOrderModel
from backend.app.interfaces.api.v1.dependencies.auth import get_current_role, get_current_tenant_id, get_current_user_id
from backend.app.interfaces.api.v1.routes.client_history import router
from backend.app.interfaces.api.v1.schemas.client_history_schemas import ClientHistoryResponse


@pytest_asyncio.fixture
async def env():
    engine = create_async_engine('sqlite+aiosqlite:///:memory:')
    async with engine.begin() as connection:
        for model in (SalesOrderDocumentModel, SalesOrderDieModel, DieModel, WorkOrderDieModel, ClientModel, SalesOrderModel, SalesOrderLineModel, InvoiceModel, ItemVariantModel,
                      WorkOrderModel, TechnicalDocumentModel, FileAttachmentModel, DocumentRevisionModel,
                      DocumentAssociationModel, DocumentModel, ClientHistoryFileModel, AuditLogModel):
            await connection.execute(CreateTable(model.__table__, include_foreign_key_constraints=[]))
    factory = async_sessionmaker(engine, expire_on_commit=False, autoflush=False)
    tenant, other_tenant, actor = uuid4(), uuid4(), uuid4()
    first, second, foreign = [uuid4() for _ in range(3)]
    async with factory() as session:
        session.add_all([
            ClientModel(id=first, tenant_id=tenant, code='C-1', name='Skyk', phone='9876543210', email='skyk@test.com'),
            ClientModel(id=second, tenant_id=tenant, code='C-2', name='Other client', is_active=False),
            ClientModel(id=foreign, tenant_id=other_tenant, code='C-1', name='Foreign Skyk'),
        ])
        await session.commit()
    yield SimpleNamespace(factory=factory, tenant=tenant, other_tenant=other_tenant, actor=actor,
                          first=first, second=second, foreign=foreign)
    await engine.dispose()


def pdf(name='chair.pdf', content=b'%PDF-1.4\n test design'):
    return UploadFile(io.BytesIO(content), filename=name, headers=Headers({'content-type': 'application/pdf'}))


def storage():
    return Mock(generate_file_path=Mock(return_value='medtrack/test/design.pdf'), save_pdf=Mock(), delete_pdf=Mock())


async def create_order(session, tenant, client, number='SO-1'):
    order = SalesOrderModel(id=uuid4(), tenant_id=tenant, client_id=client, order_number=number,
        order_date='2008-05-01', delivery_date='2008-06-01', grand_total=Decimal('250'), status='COMPLETED')
    session.add(order)
    await session.flush()
    return order


@pytest.mark.asyncio
async def test_search_phone_email_inactive_and_tenant_isolation(env):
    async with env.factory() as session:
        service = ClientHistoryService(session)
        assert [row.id for row in await service.search(env.tenant, '987654')] == [env.first]
        assert [row.id for row in await service.search(env.tenant, 'skyk@test')] == [env.first]
        assert [row.id for row in await service.search(env.tenant, 'Other')] == [env.second]
        assert await service.search(env.tenant, '%') == []
        with pytest.raises(ValueError, match='Client not found'):
            await service.client(env.tenant, env.foreign)


@pytest.mark.asyncio
async def test_upload_duplicate_reuse_and_audit_without_operational_orders(env):
    store = storage()
    async with env.factory() as session:
        service = ClientHistoryService(session, store)
        metadata = ArchiveMetadata(title='Chair drawing', product_name='Chair', historical_year=2008, reusable=True)
        first, duplicate = await service.upload(env.tenant, env.first, env.actor, metadata, pdf())
        assert not duplicate
        repeated, duplicate = await service.upload(env.tenant, env.first, env.actor, metadata, pdf())
        assert duplicate and repeated.id == first.id
        store.save_pdf.assert_called_once()
        reused, duplicate = await service.reuse(env.tenant, first.id, env.second, env.actor,
                                               ArchiveMetadata(title='New enquiry'))
        assert reused.source_file_id == first.id
        assert reused.storage_path == first.storage_path
        assert not reused.reusable
        with pytest.raises(ValueError, match='client-specific'):
            await service.reuse(env.tenant, reused.id, env.first, env.actor, ArchiveMetadata(title='Denied'))
        with pytest.raises(ValueError, match='File not found'):
            await service.file(env.other_tenant, first.id)
        assert await session.scalar(select(func.count()).select_from(AuditLogModel)) == 2
        assert await session.scalar(select(func.count()).select_from(SalesOrderModel)) == 0
        history = await service.history(env.tenant, env.first, 0, 0, 0, 'Chair')
        response = ClientHistoryResponse.model_validate(history)
        assert response.archive_total == 1
        assert response.total_orders == 0


@pytest.mark.asyncio
async def test_order_mapping_rejects_wrong_client_and_upload_failure_cleans_storage(env):
    store = storage()
    async with env.factory() as session:
        order = await create_order(session, env.tenant, env.second)
        await session.commit()
        service = ClientHistoryService(session, store)
        with pytest.raises(ValueError, match='selected client'):
            await service.upload(env.tenant, env.first, env.actor,
                                 ArchiveMetadata(title='Wrong client', sales_order_id=order.id), pdf())
        store.save_pdf.assert_not_called()
        with pytest.raises(ValueError, match='selected client'):
            await service.validate_metadata(env.tenant, env.first, ArchiveMetadata(title='Wrong reference', order_reference=order.order_number))
        matching = ArchiveMetadata(title='Old ERP order', order_reference=order.order_number)
        await service.validate_metadata(env.tenant, env.second, matching)
        assert matching.sales_order_id == order.id
        store.save_pdf.side_effect = RuntimeError('Storage unavailable')
        with pytest.raises(RuntimeError):
            await service.upload(env.tenant, env.first, env.actor, ArchiveMetadata(title='Failure'), pdf())
        store.delete_pdf.assert_called_once()
        assert await session.scalar(select(func.count()).select_from(ClientHistoryFileModel)) == 0


@pytest.mark.asyncio
async def test_history_loads_orders_products_and_exact_work_order_files(env):
    async with env.factory() as session:
        order = await create_order(session, env.tenant, env.first)
        other_order = await create_order(session, env.tenant, env.second, 'SO-OTHER')
        variant = ItemVariantModel(id=uuid4(), tenant_id=env.tenant, template_id=uuid4(),
            variant_key='DEFAULT', code='CHAIR-001', name='Wooden chair', base_unit_id=uuid4())
        session.add(variant)
        session.add(SalesOrderLineModel(id=uuid4(), sales_order_id=order.id, product_id=variant.id,
            product_type='variant', uom_id=variant.base_unit_id, quantity=2, unit_price=125))
        wo = WorkOrderModel(id=uuid4(), tenant_id=env.tenant, wo_number='WO-1', product_id=variant.id,
            bom_id=uuid4(), sales_order_id=order.id, planned_quantity=2, status='COMPLETED', priority='NORMAL',
            start_date=datetime(2008, 5, 1).date(), due_date=datetime(2008, 6, 1).date(), created_by=env.actor)
        document = TechnicalDocumentModel(id=uuid4(), tenant_id=env.tenant, document_number='DOC-1', name='Approved drawing', document_category='Drawing')
        attachment = FileAttachmentModel(id=uuid4(), tenant_id=env.tenant, file_name='chair.pdf', file_size_bytes=10,
            content_type='application/pdf', cloudinary_public_id='test/1', uploaded_by_id=env.actor)
        revision = DocumentRevisionModel(id=uuid4(), tenant_id=env.tenant, document_id=document.id,
            file_attachment_id=attachment.id, revision_code='B', status='APPROVED', created_by_id=env.actor)
        session.add_all([wo, document, attachment, revision])
        session.add(DocumentAssociationModel(id=uuid4(), tenant_id=env.tenant, revision_id=revision.id, work_order_id=wo.id))
        session.add(DocumentAssociationModel(id=uuid4(), tenant_id=env.tenant, revision_id=revision.id, variant_id=variant.id))
        await session.commit()
        data = ClientHistoryResponse.model_validate(await ClientHistoryService(session).history(env.tenant, env.first, 0, 0, 0, 'chair'))
        assert data.total_orders == 1 and data.matching_orders == 1
        assert data.total_sales == 250
        assert data.orders[0].products[0].name == 'Wooden chair'
        assert len(data.orders[0].files) == 1
        assert data.orders[0].files[0].title == 'Approved drawing'
        assert data.orders[0].files[0].source == 'Work order attachment'
        assert other_order.id not in [row.id for row in data.orders]
        empty = await ClientHistoryService(session).history(env.tenant, env.first, 20, 0, 0, '')
        assert empty['orders'] == [] and empty['total_orders'] == 1


@pytest.mark.asyncio
async def test_admin_api_search_history_and_file_download_are_tenant_scoped(env, monkeypatch):
    app = FastAPI()
    app.include_router(router)
    app.state.container = SimpleNamespace(session_factory=env.factory)
    role = 'viewer'
    app.dependency_overrides[get_current_role] = lambda: role
    app.dependency_overrides[get_current_tenant_id] = lambda: env.tenant
    app.dependency_overrides[get_current_user_id] = lambda: env.actor
    store = storage()
    async with env.factory() as session:
        row, _ = await ClientHistoryService(session, store).upload(env.tenant, env.first, env.actor,
            ArchiveMetadata(title='Download test'), pdf())
        file_id = row.id
    monkeypatch.setattr('backend.app.interfaces.api.v1.routes.client_history.DocumentStorageService',
                        lambda: SimpleNamespace(load_pdf=lambda path: b'%PDF-test'))
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test') as client:
        assert (await client.get('/sales/client-history/clients')).status_code == 403
        role = 'admin'
        assert (await client.get('/sales/client-history/clients?q=skyk')).json()[0]['id'] == str(env.first)
        assert (await client.get(f'/sales/client-history/clients/{env.foreign}')).status_code == 404
        response = await client.get(f'/sales/client-history/files/{file_id}/download')
        assert response.status_code == 200 and response.content == b'%PDF-test'
        assert response.headers['x-content-type-options'] == 'nosniff'
        app.dependency_overrides[get_current_tenant_id] = lambda: env.other_tenant
        assert (await client.get(f'/sales/client-history/files/{file_id}/download')).status_code == 404


@pytest.mark.asyncio
async def test_standalone_library_upload_search_link_and_client_history(env):
    from backend.app.application.documents.services.design_library_service import DesignLibraryService
    from backend.app.interfaces.api.v1.schemas.design_library_schemas import LibraryMetadata, LibraryLink, LibraryPage
    async with env.factory() as session:
        store = storage()
        service = DesignLibraryService(session, store)
        metadata = LibraryMetadata(title='Old chair drawing', reference='Wooden chair 2005 OLD-WO-42')
        assert not await service.upload(env.tenant, env.actor, metadata, pdf())
        assert await service.upload(env.tenant, env.actor, metadata, pdf())
        assert store.save_pdf.call_count == 1
        found = LibraryPage.model_validate(await service.search(env.tenant, '2005', 0))
        assert found.total == 1 and found.items[0].work_orders == []
        assert (await service.search(env.other_tenant, '', 0))['total'] == 0
        assert (await ClientHistoryService(session).history(env.tenant, env.first, 0, 0, 0, ''))['orders'] == []
        order = await create_order(session, env.tenant, env.first)
        wo = WorkOrderModel(id=uuid4(), tenant_id=env.tenant, wo_number='WO-LIBRARY', product_id=uuid4(),
            bom_id=uuid4(), sales_order_id=order.id, planned_quantity=1, status='RELEASED', priority='NORMAL',
            start_date=datetime(2026, 11, 1).date(), due_date=datetime(2026, 12, 1).date(), created_by=env.actor)
        foreign = WorkOrderModel(id=uuid4(), tenant_id=env.other_tenant, wo_number='WO-FOREIGN', product_id=uuid4(),
            bom_id=uuid4(), planned_quantity=1, status='RELEASED', priority='NORMAL',
            start_date=datetime(2026, 11, 1).date(), due_date=datetime(2026, 12, 1).date(), created_by=env.actor)
        session.add_all([wo, foreign]); await session.commit()
        revision = __import__('uuid').UUID(found.items[0].id)
        with pytest.raises(ValueError, match='Confirm permission'):
            await service.link(env.tenant, env.actor, revision, LibraryLink(work_order_id=wo.id, permission_confirmed=False))
        with pytest.raises(ValueError, match='Work order not found'):
            await service.link(env.tenant, env.actor, revision, LibraryLink(work_order_id=foreign.id, permission_confirmed=True))
        with pytest.raises(ValueError, match='Approved design not found'):
            await service.link(env.other_tenant, env.actor, revision, LibraryLink(work_order_id=foreign.id, permission_confirmed=True))
        link = LibraryLink(work_order_id=wo.id, permission_confirmed=True)
        assert not await service.link(env.tenant, env.actor, revision, link)
        assert await service.link(env.tenant, env.actor, revision, link)
        results = LibraryPage.model_validate(await service.search(env.tenant, 'WO-LIBRARY', 0))
        assert results.total == 1 and results.items[0].work_orders[0].id == wo.id
        assert [row['id'] for row in await service.work_orders(env.tenant, 'WO-')] == [wo.id]
        history = await ClientHistoryService(session).history(env.tenant, env.first, 0, 0, 0, '')
        assert history['orders'][0]['files'][0]['title'] == 'Old chair drawing'
        assert history['orders'][0]['files'][0]['source'] == 'Work order attachment'
        assert (await ClientHistoryService(session).history(env.tenant, env.second, 0, 0, 0, ''))['orders'] == []


@pytest.mark.asyncio
async def test_library_storage_failure_and_admin_route(env, monkeypatch):
    from backend.app.application.documents.services.design_library_service import DesignLibraryService
    from backend.app.interfaces.api.v1.schemas.design_library_schemas import LibraryMetadata
    from backend.app.interfaces.api.v1.routes.design_library import router as library_router
    async with env.factory() as session:
        store = storage(); store.save_pdf.side_effect = RuntimeError('Offline')
        with pytest.raises(RuntimeError):
            await DesignLibraryService(session, store).upload(env.tenant, env.actor, LibraryMetadata(title='Old drawing'), pdf())
        store.delete_pdf.assert_called_once()
        assert await session.scalar(select(func.count()).select_from(TechnicalDocumentModel)) == 0
    app = FastAPI(); app.state.container = SimpleNamespace(session_factory=env.factory); app.include_router(library_router)
    app.dependency_overrides[get_current_role] = lambda: 'viewer'
    app.dependency_overrides[get_current_tenant_id] = lambda: env.tenant
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test') as client:
        assert (await client.get('/design-library')).status_code == 403
        app.dependency_overrides[get_current_role] = lambda: 'admin'
        response = await client.get('/design-library')
        assert response.status_code == 200 and response.json() == {'items': [], 'total': 0}


@pytest.mark.asyncio
async def test_die_master_fields_search_photo_and_duplicate_code(env):
    from backend.app.application.manufacturing.services.die_service import DieService
    from backend.app.interfaces.api.v1.schemas.die_schemas import DieCreate, DieResponse
    async with env.factory() as session:
        store = storage()
        service = DieService(session, store)
        metadata = DieCreate(code='d-491', description='7 X 8 310 LG (FLOW STAR)', id1=7, id2=8, length=310, glass_size='H14')
        die = await service.create(env.tenant, env.actor, metadata.model_dump(), pdf('die-chart.pdf'))
        assert die.code == 'D-491' and die.image_type == 'application/pdf'
        assert DieResponse.model_validate(die).length == Decimal('310')
        for query in ('FLOW STAR', 'D-491', 'H14', '310'):
            rows, total = await service.search(env.tenant, query, 0)
            assert total == 1 and rows[0].id == die.id
        assert (await service.search(env.other_tenant, '', 0))[1] == 0
        with pytest.raises(ValueError, match='not found'):
            await service.get(env.other_tenant, die.id)
        with pytest.raises(ValueError, match='already exists'):
            await service.create(env.tenant, env.actor, metadata.model_dump(), None)
        assert store.save_pdf.call_count == 1
        assert (await service.search(env.tenant, '', 30))[0] == []
        from pydantic import ValidationError
        with pytest.raises(ValidationError):
            DieCreate(code='D-492', description='die', id1=-1)


@pytest.mark.asyncio
async def test_work_order_resources_are_validated_together_and_capture_die_snapshot(env):
    from uuid import UUID
    from backend.app.application.manufacturing.services.die_service import DieService
    from backend.app.application.manufacturing.services.work_order_resources_service import WorkOrderResourcesService
    from backend.app.application.documents.services.design_library_service import DesignLibraryService
    from backend.app.interfaces.api.v1.schemas.design_library_schemas import LibraryMetadata
    from backend.app.interfaces.api.v1.schemas.die_schemas import DieCreate
    async with env.factory() as session:
        die = await DieService(session).create(env.tenant, env.actor, DieCreate(code='D-491', description='Original die', id1=7, id2=8, length=310).model_dump(), None)
        library = DesignLibraryService(session, storage())
        await library.upload(env.tenant, env.actor, LibraryMetadata(title='Approved design'), pdf())
        revision = UUID((await library.search(env.tenant, '', 0))['items'][0]['id'])
        wo = WorkOrderModel(id=uuid4(), tenant_id=env.tenant, wo_number='WO-RES', product_id=uuid4(), bom_id=uuid4(),
            planned_quantity=1, status='PLANNED', priority='NORMAL', start_date=datetime(2026, 11, 1).date(),
            due_date=datetime(2026, 12, 1).date(), created_by=env.actor)
        session.add(wo); await session.flush()
        resources = WorkOrderResourcesService(session)
        with pytest.raises(ValueError, match='Confirm permission'):
            await resources.attach(env.tenant, env.actor, wo.id, [revision], [die.id])
        with pytest.raises(ValueError, match='die is missing'):
            await resources.attach(env.tenant, env.actor, wo.id, [revision], [uuid4()], True)
        with pytest.raises(ValueError, match='document is missing'):
            await resources.attach(env.other_tenant, env.actor, wo.id, [revision], [], True)
        assert await session.scalar(select(func.count()).select_from(DocumentAssociationModel)) == 0
        assert await session.scalar(select(func.count()).select_from(WorkOrderDieModel)) == 0
        await resources.attach(env.tenant, env.actor, wo.id, [revision, revision], [die.id, die.id], True)
        await session.commit()
        assert await session.scalar(select(func.count()).select_from(DocumentAssociationModel)) == 1
        captured = await DieService(session).for_work_order(env.tenant, wo.id)
        assert len(captured) == 1 and captured[0].specification['code'] == 'D-491'
        assert Decimal(captured[0].specification['id1']) == 7
        die.description = 'Changed later'; await session.commit()
        assert captured[0].specification['description'] == 'Original die'
        with pytest.raises(ValueError, match='not found'):
            await DieService(session).for_work_order(env.other_tenant, wo.id)
        # Both link types participate in rollback, without committing a partial work order.
        die_id = die.id
        await session.rollback()
        second = WorkOrderModel(id=uuid4(), tenant_id=env.tenant, wo_number='WO-ROLLBACK', product_id=uuid4(), bom_id=uuid4(),
            planned_quantity=1, status='PLANNED', priority='NORMAL', start_date=datetime(2026, 11, 1).date(),
            due_date=datetime(2026, 12, 1).date(), created_by=env.actor)
        session.add(second); await session.flush()
        second_id = second.id
        await resources.attach(env.tenant, env.actor, second_id, [revision], [die_id], True)
        await session.rollback()
        assert await session.scalar(select(WorkOrderModel.id).where(WorkOrderModel.id == second_id)) is None
        assert await session.scalar(select(func.count()).select_from(WorkOrderDieModel)) == 1


@pytest.mark.asyncio
async def test_die_api_admin_create_validation_and_tenant_filter(env):
    import json
    from backend.app.interfaces.api.v1.routes.dies import router as die_router
    app = FastAPI(); app.state.container = SimpleNamespace(session_factory=env.factory); app.include_router(die_router)
    app.dependency_overrides[get_current_role] = lambda: 'viewer'
    app.dependency_overrides[get_current_tenant_id] = lambda: env.tenant
    app.dependency_overrides[get_current_user_id] = lambda: env.actor
    data = {'metadata': json.dumps({'code': 'D-491', 'description': '7 X 8 310 LG (FLOW STAR)', 'id1': '7', 'id2': '8', 'length': '310', 'glass_size': 'H14'})}
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test') as client:
        assert (await client.post('/dies', data=data)).status_code == 403
        app.dependency_overrides[get_current_role] = lambda: 'admin'
        response = await client.post('/dies', data=data)
        assert response.status_code == 201, response.text
        assert response.json()['code'] == 'D-491' and response.json()['has_image'] is False
        assert (await client.post('/dies', data=data)).status_code == 400
        assert (await client.post('/dies', data={'metadata': '{invalid'})).status_code == 422
        assert (await client.get('/dies', params={'q': 'H14'})).json()['total'] == 1
        identifier = response.json()['id']
        app.dependency_overrides[get_current_tenant_id] = lambda: env.other_tenant
        assert (await client.get('/dies')).json()['total'] == 0
        assert (await client.get(f'/dies/{identifier}/image')).status_code == 404
