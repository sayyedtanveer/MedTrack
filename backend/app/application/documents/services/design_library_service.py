"""Tenant-scoped design archive using existing document revision/association tables."""
import asyncio
import hashlib
import json
from typing import Protocol
import structlog
from pathlib import Path
from uuid import UUID, uuid4
from sqlalchemy import select, func, or_
from sqlalchemy.ext.asyncio import AsyncSession
from fastapi import UploadFile
from backend.app.infrastructure.persistence.models.technical_document_model import TechnicalDocumentModel as Doc, DocumentRevisionModel as Rev, FileAttachmentModel as File, DocumentAssociationModel as Link
from backend.app.infrastructure.persistence.models.work_order_model import WorkOrderModel as WO, WorkOrderLineModel as Line
from backend.app.application.documents.services.document_storage_service import DocumentStorageService
from backend.app.utils.file_validation import ALLOWED_MIME_TYPES, sanitize_filename, validate_upload
from backend.app.services.audit_log_service import AuditLogService


logger = structlog.get_logger(__name__)


class LibraryMetadataInput(Protocol):
    title: str
    category: str
    revision: str
    reference: str


class LibraryLinkInput(Protocol):
    work_order_id: UUID
    work_order_line_id: UUID | None
    show_on_wo: bool
    include_in_package: bool
    permission_confirmed: bool


def pattern(value: str) -> str:
    return '%' + value.strip().replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_') + '%'


class DesignLibraryService:
    def __init__(self, session: AsyncSession, storage: DocumentStorageService | None = None) -> None:
        self.session = session
        self.storage = storage

    async def search(self, tenant: UUID, query: str, offset: int) -> dict:
        term = pattern(query)
        wo_match = select(Link.id).join(WO, WO.id == Link.work_order_id).where(
            Link.revision_id == Rev.id, Link.tenant_id == tenant, WO.tenant_id == tenant,
            WO.is_deleted.is_(False), WO.wo_number.ilike(term, escape='\\')).exists()
        filters = [Rev.tenant_id == tenant, Doc.tenant_id == tenant, Doc.is_active.is_(True), File.tenant_id == tenant,
            or_(Doc.name.ilike(term, escape='\\'), Doc.document_number.ilike(term, escape='\\'),
                Doc.document_category.ilike(term, escape='\\'), File.file_name.ilike(term, escape='\\'),
                Rev.notes.ilike(term, escape='\\'), wo_match)]
        base = select(Rev, Doc, File).join(Doc, Doc.id == Rev.document_id).join(File, File.id == Rev.file_attachment_id).where(*filters)
        total = await self.session.scalar(select(func.count()).select_from(base.subquery()))
        rows = (await self.session.execute(base.order_by(Rev.created_at.desc(), Rev.id).offset(offset).limit(30))).all()
        ids = [rev.id for rev, _, _ in rows]
        links = (await self.session.execute(select(Link.revision_id, WO.id, WO.wo_number).join(WO, WO.id == Link.work_order_id).where(
            Link.tenant_id == tenant, Link.revision_id.in_(ids), WO.tenant_id == tenant, WO.is_deleted.is_(False)))).all()
        return dict(total=total, items=[dict(id=str(rev.id), title=doc.name, file_name=file.file_name,
            content_type=file.content_type, revision=rev.revision_code, category=doc.document_category,
            reference=rev.notes or '', status=rev.status, created_at=rev.created_at, source='Design Library',
            download_url=f'/technical-documents/revisions/{rev.id}/download',
            work_orders=[dict(id=id, number=number) for revision, id, number in set(links) if revision == rev.id])
            for rev, doc, file in rows])

    async def work_orders(self, tenant: UUID, query: str) -> list[dict]:
        rows = (await self.session.execute(select(WO.id, WO.wo_number).where(WO.tenant_id == tenant,
            WO.is_deleted.is_(False), WO.wo_number.ilike(pattern(query), escape='\\')).order_by(WO.created_at.desc(), WO.id).limit(30))).all()
        return [dict(id=id, number=number) for id, number in rows]

    async def upload(self, tenant: UUID, actor: UUID, metadata: LibraryMetadataInput, file: UploadFile) -> bool:
        if not metadata.title.strip() or not metadata.revision.strip() or not metadata.category.strip():
            raise ValueError('Title, category and revision are required')
        extension = Path(file.filename or '').suffix.lower()
        extra = {'application/octet-stream', 'application/acad', 'application/dxf', 'image/vnd.dwg', 'image/vnd.dxf', 'model/step'} if extension in {'.dwg', '.dxf', '.stp', '.step'} else set()
        content = await validate_upload(file, allowed_types=ALLOWED_MIME_TYPES | extra | {'application/msword', 'application/vnd.openxmlformats-officedocument.wordprocessingml.document'})
        if not content:
            raise ValueError('Empty files cannot be uploaded')
        key = hashlib.sha256(content + json.dumps([metadata.title, metadata.category, metadata.revision, metadata.reference]).encode() + (file.filename or '').encode()).hexdigest()[:40]
        number = 'DL-' + key
        if await self.session.scalar(select(Doc.id).where(Doc.tenant_id == tenant, Doc.document_number == number, Doc.is_active.is_(True))):
            return True
        if self.storage is None:
            raise RuntimeError('File storage is not configured')
        doc_id, rev_id = uuid4(), uuid4()
        path = self.storage.generate_file_path(tenant, 'technical_documents', rev_id, 1, extension.lstrip('.') or 'bin')
        try:
            await asyncio.to_thread(self.storage.save_pdf, content, path)
            doc = Doc(id=doc_id, tenant_id=tenant, document_number=number, name=metadata.title.strip(), document_category=metadata.category.strip())
            attachment = File(id=uuid4(), tenant_id=tenant, file_name=sanitize_filename(file.filename or 'document')[:255],
                file_size_bytes=len(content), content_type=file.content_type or 'application/octet-stream', cloudinary_public_id=path, uploaded_by_id=actor)
            self.session.add_all([doc, attachment])
            await self.session.flush()
            self.session.add(Rev(id=rev_id, tenant_id=tenant, document_id=doc_id, file_attachment_id=attachment.id,
                revision_code=metadata.revision.strip(), status='APPROVED', notes=metadata.reference, created_by_id=actor))
            await self.session.flush()
            await AuditLogService(self.session).log_action(tenant, actor, 'DESIGN_LIBRARY_UPLOAD', 'technical_document', doc_id, {}, {'title': metadata.title})
            await self.session.commit()
        except Exception:
            await self.session.rollback()
            try:
                await asyncio.to_thread(self.storage.delete_pdf, path)
            except Exception:
                logger.exception('design_library_cleanup_failed', tenant_id=str(tenant), user_id=str(actor))
            raise
        return False

    async def link(self, tenant: UUID, actor: UUID, revision: UUID, data: LibraryLinkInput) -> bool:
        if not data.permission_confirmed:
            raise ValueError('Confirm permission to use this design for this work order')
        source = await self.session.scalar(select(Rev.id).join(Doc, Doc.id == Rev.document_id).where(
            Rev.id == revision, Rev.tenant_id == tenant, Rev.status == 'APPROVED', Doc.tenant_id == tenant, Doc.is_active.is_(True)).with_for_update(of=Rev))
        if source is None:
            raise ValueError('Approved design not found')
        target = await self.session.scalar(select(WO.id).where(WO.id == data.work_order_id, WO.tenant_id == tenant, WO.is_deleted.is_(False)))
        if target is None:
            raise ValueError('Work order not found')
        if data.work_order_line_id and not await self.session.scalar(select(Line.id).where(Line.id == data.work_order_line_id,
                Line.work_order_id == target, Line.is_deleted.is_(False))):
            raise ValueError('Product line does not belong to this work order')
        existing = await self.session.scalar(select(Link.id).where(Link.tenant_id == tenant, Link.revision_id == revision,
            Link.work_order_id == target, Link.work_order_line_id == data.work_order_line_id))
        if existing:
            return True
        link = Link(tenant_id=tenant, revision_id=revision, work_order_id=target, work_order_line_id=data.work_order_line_id,
            show_on_wo=data.show_on_wo, is_print_package_included=data.include_in_package)
        self.session.add(link)
        await self.session.flush()
        await AuditLogService(self.session).log_action(tenant, actor, 'DESIGN_LIBRARY_LINK', 'document_association', link.id, {},
            {'revision_id': str(revision), 'work_order_id': str(target)})
        await self.session.commit()
        return False
