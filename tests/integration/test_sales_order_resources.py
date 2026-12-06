from datetime import date, datetime, timezone
from decimal import Decimal
from types import SimpleNamespace
from uuid import uuid4
from unittest.mock import AsyncMock

import pytest
import pytest_asyncio
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.schema import CreateTable

from backend.app.application.sales.command_handlers import CreateSalesOrderCommandHandler
from backend.app.application.sales.commands import CreateSalesOrderCommand
from backend.app.application.sales.services.client_history_service import ClientHistoryService
from backend.app.application.sales.services.sales_order_resources_service import (
    SalesOrderResourcesService,
)
from backend.app.domain.sales.repositories.sales_order_repository import SalesOrderRepository
from backend.app.infrastructure.persistence.models.audit_log_model import AuditLogModel
from backend.app.infrastructure.persistence.models.client_history_file_model import (
    ClientHistoryFileModel,
)
from backend.app.infrastructure.persistence.models.die_model import DieModel, WorkOrderDieModel
from backend.app.infrastructure.persistence.models.document_model import DocumentModel
from backend.app.infrastructure.persistence.models.finance_models import InvoiceModel
from backend.app.infrastructure.persistence.models.item_variant_model import ItemVariantModel
from backend.app.infrastructure.persistence.models.sales_models import (
    ClientModel,
    ClientAddressModel,
    SalesOrderDieModel,
    SalesOrderDocumentModel,
    SalesOrderLineModel,
    SalesOrderModel,
)
from backend.app.infrastructure.persistence.models.technical_document_model import (
    DocumentAssociationModel,
    DocumentRevisionModel,
    FileAttachmentModel,
    TechnicalDocumentModel,
)
from backend.app.infrastructure.persistence.models.unit_of_measure_model import UnitOfMeasureModel
from backend.app.infrastructure.persistence.models.work_order_model import WorkOrderModel
from backend.app.infrastructure.persistence.unit_of_work import SQLAlchemyUnitOfWork


@pytest_asyncio.fixture
async def env():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as connection:
        for model in (
            ClientModel,
            ClientAddressModel,
            SalesOrderModel,
            SalesOrderLineModel,
            SalesOrderDocumentModel,
            SalesOrderDieModel,
            DieModel,
            WorkOrderDieModel,
            TechnicalDocumentModel,
            FileAttachmentModel,
            DocumentRevisionModel,
            DocumentAssociationModel,
            DocumentModel,
            ClientHistoryFileModel,
            InvoiceModel,
            ItemVariantModel,
            UnitOfMeasureModel,
            WorkOrderModel,
            AuditLogModel,
        ):
            await connection.execute(
                CreateTable(model.__table__, include_foreign_key_constraints=[])
            )

    factory = async_sessionmaker(engine, expire_on_commit=False, autoflush=False)
    tenant = uuid4()
    other_tenant = uuid4()
    actor = uuid4()
    client_id = uuid4()

    doc_id = uuid4()
    draft_doc_id = uuid4()
    foreign_doc_id = uuid4()
    file_id = uuid4()
    draft_file_id = uuid4()
    foreign_file_id = uuid4()
    approved_rev_id = uuid4()
    draft_rev_id = uuid4()
    foreign_rev_id = uuid4()

    die_id = uuid4()
    inactive_die_id = uuid4()
    foreign_die_id = uuid4()

    async with factory() as session:
        session.add_all(
            [
                ClientModel(id=client_id, tenant_id=tenant, code="CL-100", name="Apex Pharma"),
                TechnicalDocumentModel(
                    id=doc_id,
                    tenant_id=tenant,
                    document_number="DOC-001",
                    name="Vial Label Artwork",
                    document_category="Drawing",
                    is_active=True,
                ),
                TechnicalDocumentModel(
                    id=draft_doc_id,
                    tenant_id=tenant,
                    document_number="DOC-002",
                    name="Unapproved Spec",
                    document_category="SOP",
                    is_active=True,
                ),
                TechnicalDocumentModel(
                    id=foreign_doc_id,
                    tenant_id=other_tenant,
                    document_number="DOC-999",
                    name="Foreign Drawing",
                    document_category="Drawing",
                    is_active=True,
                ),
                FileAttachmentModel(
                    id=file_id,
                    tenant_id=tenant,
                    file_name="vial_label.pdf",
                    file_size_bytes=1234,
                    content_type="application/pdf",
                    cloudinary_public_id="medtrack/test/vial_label.pdf",
                    uploaded_by_id=actor,
                ),
                FileAttachmentModel(
                    id=draft_file_id,
                    tenant_id=tenant,
                    file_name="draft_spec.pdf",
                    file_size_bytes=1234,
                    content_type="application/pdf",
                    cloudinary_public_id="medtrack/test/draft_spec.pdf",
                    uploaded_by_id=actor,
                ),
                FileAttachmentModel(
                    id=foreign_file_id,
                    tenant_id=other_tenant,
                    file_name="foreign.pdf",
                    file_size_bytes=1234,
                    content_type="application/pdf",
                    cloudinary_public_id="medtrack/other/foreign.pdf",
                    uploaded_by_id=actor,
                ),
                DocumentRevisionModel(
                    id=approved_rev_id,
                    tenant_id=tenant,
                    document_id=doc_id,
                    file_attachment_id=file_id,
                    revision_code="A",
                    status="APPROVED",
                    notes="20ml vial artwork",
                    created_by_id=actor,
                ),
                DocumentRevisionModel(
                    id=draft_rev_id,
                    tenant_id=tenant,
                    document_id=draft_doc_id,
                    file_attachment_id=draft_file_id,
                    revision_code="A",
                    status="DRAFT",
                    notes="Draft only",
                    created_by_id=actor,
                ),
                DocumentRevisionModel(
                    id=foreign_rev_id,
                    tenant_id=other_tenant,
                    document_id=foreign_doc_id,
                    file_attachment_id=foreign_file_id,
                    revision_code="A",
                    status="APPROVED",
                    notes="Other tenant",
                    created_by_id=actor,
                ),
                DieModel(
                    id=die_id,
                    tenant_id=tenant,
                    code="D-491",
                    description="7 X 8 310 LG",
                    id1=Decimal("7.000"),
                    id2=Decimal("8.000"),
                    length=Decimal("310.000"),
                    raw_model="RM-78",
                    price=Decimal("1500.00"),
                    glass_size="H14",
                    is_active=True,
                    created_by=actor,
                    updated_by=actor,
                ),
                DieModel(
                    id=inactive_die_id,
                    tenant_id=tenant,
                    code="D-OLD",
                    description="Retired die",
                    is_active=False,
                    created_by=actor,
                    updated_by=actor,
                ),
                DieModel(
                    id=foreign_die_id,
                    tenant_id=other_tenant,
                    code="D-491",
                    description="Foreign die",
                    is_active=True,
                    created_by=actor,
                    updated_by=actor,
                ),
            ]
        )
        await session.commit()

    yield SimpleNamespace(
        factory=factory,
        tenant=tenant,
        other_tenant=other_tenant,
        actor=actor,
        client_id=client_id,
        approved_rev_id=approved_rev_id,
        draft_rev_id=draft_rev_id,
        foreign_rev_id=foreign_rev_id,
        die_id=die_id,
        inactive_die_id=inactive_die_id,
        foreign_die_id=foreign_die_id,
    )
    await engine.dispose()


@pytest.mark.asyncio
async def test_sales_resource_search_and_tenant_isolation(env):
    async with env.factory() as session:
        service = SalesOrderResourcesService(session)
        docs = await service.search_documents(env.tenant, "Vial")
        assert docs["total"] == 1
        assert docs["items"][0]["id"] == str(env.approved_rev_id)

        # Draft and foreign-tenant documents must not appear
        all_docs = await service.search_documents(env.tenant, "")
        assert [item["id"] for item in all_docs["items"]] == [str(env.approved_rev_id)]

        dies = await service.search_dies(env.tenant, "D-491")
        assert dies["total"] == 1
        assert dies["items"][0]["id"] == str(env.die_id)

        all_dies = await service.search_dies(env.tenant, "")
        assert [item["id"] for item in all_dies["items"]] == [str(env.die_id)]


@pytest.mark.asyncio
async def test_create_sales_order_links_docs_and_die_snapshot_and_shows_in_history(env):
    async with env.factory() as session:
        repo = SalesOrderRepository(session)
        uow = SQLAlchemyUnitOfWork(session=session, event_dispatcher=AsyncMock())
        handler = CreateSalesOrderCommandHandler(repo, uow)

        order_id = await handler.handle(
            CreateSalesOrderCommand(
                tenant_id=env.tenant,
                client_id=env.client_id,
                order_date=date(2026, 11, 29),
                delivery_date=date(2026, 12, 10),
                created_by=str(env.actor),
                actor_id=env.actor,
                document_revision_ids=[env.approved_rev_id, env.approved_rev_id],
                die_ids=[env.die_id, env.die_id],
                document_permission_confirmed=True,
            )
        )

        loaded = await repo.get_by_id(order_id, env.tenant)
        assert loaded is not None
        payload = loaded.to_dict()
        assert len(payload["documents"]) == 1
        assert payload["documents"][0]["revision_id"] == str(env.approved_rev_id)
        assert payload["documents"][0]["title"] == "Vial Label Artwork"
        assert len(payload["dies"]) == 1
        assert payload["dies"][0]["die_id"] == str(env.die_id)
        assert payload["dies"][0]["specification"]["code"] == "D-491"
        assert payload["dies"][0]["specification"]["glass_size"] == "H14"

        # Mutating the master die later does not alter the order's captured snapshot
        die_row = await session.scalar(select(DieModel).where(DieModel.id == env.die_id))
        die_row.description = "Modified description"
        await session.commit()

        loaded_after = await repo.get_by_id(order_id, env.tenant)
        assert loaded_after.to_dict()["dies"][0]["specification"]["description"] == "7 X 8 310 LG"

        # Client history surfaces the linked document for the sales order
        history = await ClientHistoryService(session).history(
            env.tenant, env.client_id, 0, 0, 0, ""
        )
        assert len(history["orders"]) == 1
        assert len(history["orders"][0]["files"]) == 1
        assert history["orders"][0]["files"][0]["id"] == str(env.approved_rev_id)
        assert history["orders"][0]["files"][0]["source"] == "Sales order attachment"


@pytest.mark.asyncio
async def test_create_sales_order_rejects_unconfirmed_or_invalid_resources_atomically(env):
    async with env.factory() as session:
        repo = SalesOrderRepository(session)
        uow = SQLAlchemyUnitOfWork(session=session, event_dispatcher=AsyncMock())
        handler = CreateSalesOrderCommandHandler(repo, uow)

        with pytest.raises(ValueError, match="Confirm permission"):
            await handler.handle(
                CreateSalesOrderCommand(
                    tenant_id=env.tenant,
                    client_id=env.client_id,
                    order_date=date(2026, 11, 29),
                    delivery_date=date(2026, 12, 10),
                    created_by=str(env.actor),
                    actor_id=env.actor,
                    document_revision_ids=[env.approved_rev_id],
                    document_permission_confirmed=False,
                )
            )
        await uow.rollback()

        with pytest.raises(ValueError, match="missing, inactive, or not approved"):
            await handler.handle(
                CreateSalesOrderCommand(
                    tenant_id=env.tenant,
                    client_id=env.client_id,
                    order_date=date(2026, 11, 29),
                    delivery_date=date(2026, 12, 10),
                    created_by=str(env.actor),
                    actor_id=env.actor,
                    document_revision_ids=[env.foreign_rev_id],
                    document_permission_confirmed=True,
                )
            )
        await uow.rollback()

        with pytest.raises(ValueError, match="missing or inactive"):
            await handler.handle(
                CreateSalesOrderCommand(
                    tenant_id=env.tenant,
                    client_id=env.client_id,
                    order_date=date(2026, 11, 29),
                    delivery_date=date(2026, 12, 10),
                    created_by=str(env.actor),
                    actor_id=env.actor,
                    die_ids=[env.foreign_die_id],
                )
            )
        await uow.rollback()

        assert await session.scalar(select(func.count()).select_from(SalesOrderModel)) == 0


@pytest.mark.asyncio
async def test_replace_draft_order_resources_soft_deletes_removed_and_restores(env):
    async with env.factory() as session:
        repo = SalesOrderRepository(session)
        uow = SQLAlchemyUnitOfWork(session=session, event_dispatcher=AsyncMock())
        handler = CreateSalesOrderCommandHandler(repo, uow)

        order_id = await handler.handle(
            CreateSalesOrderCommand(
                tenant_id=env.tenant,
                client_id=env.client_id,
                order_date=date(2026, 11, 29),
                delivery_date=date(2026, 12, 10),
                created_by=str(env.actor),
                actor_id=env.actor,
                document_revision_ids=[env.approved_rev_id],
                die_ids=[env.die_id],
                document_permission_confirmed=True,
            )
        )

        # Remove all via replace=True
        service = SalesOrderResourcesService(session)
        await service.attach(
            env.tenant,
            env.actor,
            order_id,
            [],
            [],
            False,
            replace=True,
        )
        await uow.work()

        loaded = await repo.get_by_id(order_id, env.tenant)
        assert loaded.to_dict()["documents"] == []
        assert loaded.to_dict()["dies"] == []

        # Re-add previously soft-deleted links
        await service.attach(
            env.tenant,
            env.actor,
            order_id,
            [env.approved_rev_id],
            [env.die_id],
            True,
            replace=True,
        )
        await uow.work()

        reloaded = await repo.get_by_id(order_id, env.tenant)
        assert len(reloaded.to_dict()["documents"]) == 1
        assert len(reloaded.to_dict()["dies"]) == 1
