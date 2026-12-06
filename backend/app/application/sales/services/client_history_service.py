"""Read client history and maintain its historical design archive."""
from __future__ import annotations

import asyncio
import hashlib
import logging
from dataclasses import dataclass
from pathlib import Path
from uuid import UUID, uuid4

from fastapi import UploadFile
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload, noload

from backend.app.application.documents.services.document_storage_service import DocumentStorageService
from backend.app.infrastructure.persistence.models.client_history_file_model import ClientHistoryFileModel as Archive
from backend.app.infrastructure.persistence.models.document_model import DocumentModel
from backend.app.infrastructure.persistence.models.finance_models import InvoiceModel
from backend.app.infrastructure.persistence.models.item_variant_model import ItemVariantModel
from backend.app.infrastructure.persistence.models.sales_models import (
    ClientModel,
    SalesOrderDocumentModel,
    SalesOrderLineModel,
    SalesOrderModel,
)
from backend.app.infrastructure.persistence.models.technical_document_model import (
    DocumentAssociationModel, DocumentRevisionModel, FileAttachmentModel, TechnicalDocumentModel,
)
from backend.app.infrastructure.persistence.models.work_order_model import WorkOrderModel
from backend.app.services.audit_log_service import AuditLogService
from backend.app.utils.file_validation import ALLOWED_MIME_TYPES, sanitize_filename, validate_upload

logger = logging.getLogger(__name__)


@dataclass
class ArchiveMetadata:
    title: str
    product_name: str = ''
    order_reference: str = ''
    sales_order_id: UUID | None = None
    historical_year: int | None = None
    revision: str = 'A'
    reusable: bool = False


class ClientHistoryService:
    def __init__(self, session: AsyncSession, storage: DocumentStorageService | None = None):
        self.session = session
        self.storage = storage

    async def client(self, tenant_id: UUID, client_id: UUID, lock: bool = False) -> ClientModel:
        query = select(ClientModel).options(noload(ClientModel.sales_orders), noload(ClientModel.addresses)).where(ClientModel.id == client_id,
            ClientModel.tenant_id == tenant_id, ClientModel.is_deleted.is_(False))
        if lock:
            query = query.with_for_update(of=ClientModel)
        client = await self.session.scalar(query)
        if client is None:
            raise ValueError('Client not found')
        return client

    async def search(self, tenant_id: UUID, query: str, offset: int = 0) -> list[ClientModel]:
        pattern = '%' + query.strip().replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_') + '%'
        return list((await self.session.scalars(select(ClientModel).options(noload(ClientModel.sales_orders), noload(ClientModel.addresses)).where(
            ClientModel.tenant_id == tenant_id, ClientModel.is_deleted.is_(False),
            or_(*(column.ilike(pattern, escape='\\') for column in (
                ClientModel.name, ClientModel.code, ClientModel.email, ClientModel.phone,
            ))),
        ).order_by(ClientModel.name, ClientModel.id).offset(offset).limit(30))).all())

    @staticmethod
    def archive_item(row: Archive) -> dict:
        return dict(id=str(row.id), title=row.title, file_name=row.file_name,
            content_type=row.content_type, revision=row.revision,
            source='Reused design' if row.source_file_id else 'Client archive upload',
            order_reference=row.order_reference, product_name=row.product_name,
            historical_year=row.historical_year, created_at=row.created_at,
            reusable=row.reusable,
            download_url=f'/sales/client-history/files/{row.id}/download')

    async def history(self, tenant_id: UUID, client_id: UUID, offset: int, archive_offset: int,
                      invoice_offset: int, query: str) -> dict:
        client = await self.client(tenant_id, client_id)
        order_filters = [SalesOrderModel.tenant_id == tenant_id,
            SalesOrderModel.client_id == client_id, SalesOrderModel.is_deleted.is_(False)]
        count, sales = (await self.session.execute(select(func.count(), func.coalesce(func.sum(
            SalesOrderModel.grand_total), 0)).where(*order_filters))).one()
        if query.strip():
            pattern = '%' + query.strip().replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_') + '%'
            product_match = select(SalesOrderLineModel.id).join(ItemVariantModel,
                ItemVariantModel.id == SalesOrderLineModel.product_id).where(
                    SalesOrderLineModel.sales_order_id == SalesOrderModel.id,
                    ItemVariantModel.tenant_id == tenant_id,
                    or_(ItemVariantModel.name.ilike(pattern, escape='\\'), ItemVariantModel.code.ilike(pattern, escape='\\')),
                ).exists()
            order_filters.append(or_(SalesOrderModel.order_number.ilike(pattern, escape='\\'), product_match))
        matching_orders = await self.session.scalar(select(func.count()).select_from(SalesOrderModel).where(*order_filters))
        orders = list((await self.session.scalars(select(SalesOrderModel).options(
            selectinload(SalesOrderModel.lines), noload(SalesOrderModel.client)).where(*order_filters)
            .order_by(SalesOrderModel.created_at.desc(), SalesOrderModel.id).offset(offset).limit(20))).all())
        product_ids = {line.product_id for order in orders for line in order.lines}
        variants = {row.id: row for row in (await self.session.scalars(select(ItemVariantModel).where(
            ItemVariantModel.tenant_id == tenant_id, ItemVariantModel.id.in_(product_ids),
            ItemVariantModel.is_deleted.is_(False)))).all()}
        order_ids = [order.id for order in orders]
        work_orders = list((await self.session.scalars(select(WorkOrderModel).where(
            WorkOrderModel.tenant_id == tenant_id, WorkOrderModel.sales_order_id.in_(order_ids),
            WorkOrderModel.is_deleted.is_(False)))).all())
        wo_to_order = {row.id: row.sales_order_id for row in work_orders}
        associations = (await self.session.execute(select(
            DocumentAssociationModel, DocumentRevisionModel, TechnicalDocumentModel, FileAttachmentModel,
        ).join(DocumentRevisionModel, DocumentRevisionModel.id == DocumentAssociationModel.revision_id)
          .join(TechnicalDocumentModel, TechnicalDocumentModel.id == DocumentRevisionModel.document_id)
          .join(FileAttachmentModel, FileAttachmentModel.id == DocumentRevisionModel.file_attachment_id)
          .where(DocumentAssociationModel.tenant_id == tenant_id,
            DocumentRevisionModel.tenant_id == tenant_id, TechnicalDocumentModel.tenant_id == tenant_id,
            FileAttachmentModel.tenant_id == tenant_id, TechnicalDocumentModel.is_active.is_(True),
            DocumentAssociationModel.work_order_id.in_(wo_to_order)))).all()
        generated_entities = set(order_ids) | set(wo_to_order)
        invoices = list((await self.session.scalars(select(InvoiceModel).options(noload(InvoiceModel.lines), noload(InvoiceModel.payments)).where(
            InvoiceModel.tenant_id == tenant_id, InvoiceModel.client_id == client_id,
            InvoiceModel.is_deleted.is_(False)).order_by(InvoiceModel.created_at.desc(), InvoiceModel.id)
            .offset(invoice_offset).limit(20))).all())
        # Include invoice documents for the currently displayed orders, regardless of invoice pagination.
        invoice_links = dict((await self.session.execute(select(InvoiceModel.id, InvoiceModel.sales_order_id).where(
            InvoiceModel.tenant_id == tenant_id, InvoiceModel.client_id == client_id,
            InvoiceModel.sales_order_id.in_(order_ids), InvoiceModel.is_deleted.is_(False)))).all())
        generated_entities |= set(invoice_links)
        generated = list((await self.session.scalars(select(DocumentModel).where(
            DocumentModel.tenant_id == tenant_id, DocumentModel.is_deleted.is_(False),
            DocumentModel.entity_id.in_(generated_entities)))).all())
        linked_archive = list((await self.session.scalars(select(Archive).where(
            Archive.tenant_id == tenant_id, Archive.client_id == client_id,
            Archive.sales_order_id.in_(order_ids), Archive.is_deleted.is_(False)))).all())
        so_doc_links = (await self.session.execute(select(
            SalesOrderDocumentModel, DocumentRevisionModel, TechnicalDocumentModel, FileAttachmentModel,
        ).join(DocumentRevisionModel, DocumentRevisionModel.id == SalesOrderDocumentModel.revision_id)
          .join(TechnicalDocumentModel, TechnicalDocumentModel.id == DocumentRevisionModel.document_id)
          .join(FileAttachmentModel, FileAttachmentModel.id == DocumentRevisionModel.file_attachment_id)
          .where(SalesOrderDocumentModel.tenant_id == tenant_id,
            SalesOrderDocumentModel.sales_order_id.in_(order_ids),
            SalesOrderDocumentModel.is_deleted.is_(False),
            DocumentRevisionModel.tenant_id == tenant_id,
            TechnicalDocumentModel.tenant_id == tenant_id,
            FileAttachmentModel.tenant_id == tenant_id))).all()
        order_results = []
        for order in orders:
            files = []
            seen = set()
            seen_revisions = set()
            for assoc, revision, document, attachment in associations:
                direct = wo_to_order.get(assoc.work_order_id) == order.id
                if not direct:
                    continue
                key = (revision.id, direct)
                if key in seen:
                    continue
                seen.add(key)
                seen_revisions.add(revision.id)
                files.append(dict(id=str(revision.id), title=document.name,
                    file_name=attachment.file_name, content_type=attachment.content_type,
                    revision=revision.revision_code, source='Work order attachment' if direct else 'Shared product reference',
                    order_reference=order.order_number, created_at=revision.created_at,
                    download_url=f'/technical-documents/revisions/{revision.id}/download'))
            for so_link, revision, document, attachment in so_doc_links:
                if so_link.sales_order_id != order.id or revision.id in seen_revisions:
                    continue
                seen_revisions.add(revision.id)
                files.append(dict(id=str(revision.id), title=document.name,
                    file_name=attachment.file_name, content_type=attachment.content_type,
                    revision=revision.revision_code, source='Sales order attachment',
                    order_reference=order.order_number, created_at=so_link.created_at,
                    download_url=f'/sales/resources/documents/{revision.id}/download'))
            for document in generated:
                target_order = wo_to_order.get(document.entity_id) or invoice_links.get(document.entity_id) or document.entity_id
                if target_order == order.id:
                    files.append(dict(id=str(document.id), title=f'{document.document_type.replace("_", " ").title()} PDF',
                        file_name=f'{document.document_type}-v{document.version_number}.pdf', content_type='application/pdf',
                        revision=str(document.version_number), source='Generated document', order_reference=order.order_number,
                        created_at=document.generated_at, download_url=f'/documents/{document.id}/download'))
            files.extend(self.archive_item(row) for row in linked_archive if row.sales_order_id == order.id)
            order_results.append(dict(id=order.id, number=order.order_number, order_date=str(order.order_date),
                status=order.status, total=order.grand_total, files=files,
                products=[dict(id=line.product_id, name=variants[line.product_id].name if line.product_id in variants else 'Archived product',
                    code=variants[line.product_id].code if line.product_id in variants else '', quantity=line.quantity,
                    unit_price=line.unit_price, status=line.line_status) for line in order.lines]))
        archive_filters = [Archive.tenant_id == tenant_id, Archive.client_id == client_id, Archive.is_deleted.is_(False)]
        if query.strip():
            pattern = '%' + query.strip().replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_') + '%'
            archive_filters.append(or_(*(column.ilike(pattern, escape='\\') for column in (
                Archive.title, Archive.product_name, Archive.order_reference, Archive.file_name,
            ))))
        archive = list((await self.session.scalars(select(Archive).where(*archive_filters)
            .order_by(Archive.created_at.desc(), Archive.id).offset(archive_offset).limit(30))).all())
        return dict(client=client, address=client.address, gst_number=client.gst_number,
            credit_limit=client.credit_limit or 0, credit_used=client.credit_used or 0,
            total_orders=count, matching_orders=matching_orders, total_sales=sales, orders=order_results, orders_offset=offset, orders_limit=20,
            archive=[self.archive_item(row) for row in archive],
            archive_total=await self.session.scalar(select(func.count()).select_from(Archive).where(*archive_filters)),
            invoices=[dict(id=row.id, number=row.invoice_number, status=row.status,
                total=row.grand_total, paid=row.paid_amount) for row in invoices],
            invoice_total=await self.session.scalar(select(func.count()).select_from(InvoiceModel).where(
                InvoiceModel.tenant_id == tenant_id, InvoiceModel.client_id == client_id, InvoiceModel.is_deleted.is_(False))))

    async def validate_metadata(self, tenant_id: UUID, client_id: UUID, metadata: ArchiveMetadata) -> None:
        if not metadata.title.strip():
            raise ValueError('Document title is required')
        if not metadata.sales_order_id and metadata.order_reference.strip():
            order = await self.session.scalar(select(SalesOrderModel).options(noload(SalesOrderModel.lines), noload(SalesOrderModel.client)).where(
                SalesOrderModel.tenant_id == tenant_id, SalesOrderModel.is_deleted.is_(False),
                SalesOrderModel.order_number == metadata.order_reference.strip()))
            if order is not None:
                if order.client_id != client_id:
                    raise ValueError('Order does not belong to the selected client')
                metadata.sales_order_id = order.id
        if metadata.sales_order_id:
            order = await self.session.scalar(select(SalesOrderModel).options(noload(SalesOrderModel.lines), noload(SalesOrderModel.client)).where(
                SalesOrderModel.id == metadata.sales_order_id, SalesOrderModel.client_id == client_id,
                SalesOrderModel.tenant_id == tenant_id, SalesOrderModel.is_deleted.is_(False)))
            if order is None:
                raise ValueError('Order does not belong to the selected client')
            metadata.order_reference = order.order_number

    async def upload(self, tenant_id: UUID, client_id: UUID, actor: UUID,
                     metadata: ArchiveMetadata, file: UploadFile) -> tuple[Archive, bool]:
        await self.client(tenant_id, client_id, lock=True)
        await self.validate_metadata(tenant_id, client_id, metadata)
        extension = Path(file.filename or '').suffix.lower()
        cad_extensions = {'.dwg', '.dxf', '.step', '.stp'}
        allowed = ALLOWED_MIME_TYPES | ({'application/octet-stream', 'application/acad', 'application/dxf',
            'image/vnd.dwg', 'image/vnd.dxf', 'model/step'} if extension in cad_extensions else set())
        content = await validate_upload(file, allowed_types=allowed)
        if not content:
            raise ValueError('Empty files cannot be uploaded')
        dedup = hashlib.sha256(content + str(metadata).encode()).hexdigest()
        existing = await self.session.scalar(select(Archive).where(Archive.tenant_id == tenant_id,
            Archive.client_id == client_id, Archive.dedup_key == dedup, Archive.is_deleted.is_(False)))
        if existing:
            return existing, True
        identifier = uuid4()
        name = sanitize_filename(file.filename or 'document')[:255]
        path = self.storage.generate_file_path(tenant_id, 'client_history', identifier, 1,
                                              extension.lstrip('.') or 'bin')
        row = Archive(id=identifier, tenant_id=tenant_id, client_id=client_id,
            **metadata.__dict__, file_name=name, file_size_bytes=len(content),
            content_type=file.content_type or 'application/octet-stream', storage_path=path,
            dedup_key=dedup, created_by=actor, updated_by=actor)
        try:
            await asyncio.to_thread(self.storage.save_pdf, content, path)
            self.session.add(row)
            await self.session.flush()
            await AuditLogService(self.session).log_action(tenant_id, actor, 'CLIENT_HISTORY_UPLOAD',
                'client_history_file', row.id, {}, dict(client_id=str(client_id), file_name=name,
                order_reference=metadata.order_reference))
            await self.session.commit()
        except Exception:
            await self.session.rollback()
            try:
                await asyncio.to_thread(self.storage.delete_pdf, path)
            except Exception:
                logger.exception('Failed to clean up client history upload', extra={'tenant_id': str(tenant_id)})
            raise
        return row, False

    async def file(self, tenant_id: UUID, file_id: UUID) -> Archive:
        row = await self.session.scalar(select(Archive).join(ClientModel, ClientModel.id == Archive.client_id).where(
            Archive.id == file_id, Archive.tenant_id == tenant_id, Archive.is_deleted.is_(False),
            ClientModel.tenant_id == tenant_id, ClientModel.is_deleted.is_(False)))
        if row is None:
            raise ValueError('File not found')
        return row

    async def reuse(self, tenant_id: UUID, source_id: UUID, target_client: UUID,
                    actor: UUID, metadata: ArchiveMetadata) -> tuple[Archive, bool]:
        source = await self.file(tenant_id, source_id)
        if not source.reusable:
            raise ValueError('This design is client-specific and is not approved for reuse')
        await self.client(tenant_id, target_client, lock=True)
        await self.validate_metadata(tenant_id, target_client, metadata)
        dedup = hashlib.sha256((str(source.id) + str(metadata)).encode()).hexdigest()
        existing = await self.session.scalar(select(Archive).where(Archive.tenant_id == tenant_id,
            Archive.client_id == target_client, Archive.dedup_key == dedup, Archive.is_deleted.is_(False)))
        if existing:
            return existing, True
        row = Archive(id=uuid4(), tenant_id=tenant_id, client_id=target_client, source_file_id=source.id,
            **metadata.__dict__, file_name=source.file_name, file_size_bytes=source.file_size_bytes,
            content_type=source.content_type, storage_path=source.storage_path, dedup_key=dedup,
            created_by=actor, updated_by=actor)
        self.session.add(row)
        await self.session.flush()
        await AuditLogService(self.session).log_action(tenant_id, actor, 'CLIENT_HISTORY_REUSE',
            'client_history_file', row.id, {}, {'client_id': str(target_client), 'source_file_id': str(source.id)})
        await self.session.commit()
        return row, False
