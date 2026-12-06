"""Die catalog with private photos/charts; independent of stock and BOM consumption."""
import asyncio
from uuid import UUID, uuid4
from sqlalchemy import select, or_, func, cast, String
from sqlalchemy.ext.asyncio import AsyncSession
from fastapi import UploadFile
import structlog
from backend.app.infrastructure.persistence.models.die_model import DieModel, WorkOrderDieModel
from backend.app.infrastructure.persistence.models.work_order_model import WorkOrderModel
from backend.app.application.documents.services.document_storage_service import DocumentStorageService
from backend.app.application.documents.services.design_library_service import pattern
from backend.app.services.audit_log_service import AuditLogService
from backend.app.utils.file_validation import validate_upload, sanitize_filename
logger = structlog.get_logger(__name__)


class DieService:
    def __init__(self, session: AsyncSession, storage: DocumentStorageService | None = None) -> None:
        self.session = session
        self.storage = storage

    async def search(self, tenant: UUID, query: str, offset: int) -> tuple[list[DieModel], int]:
        filters = [DieModel.tenant_id == tenant, DieModel.is_deleted.is_(False), DieModel.is_active.is_(True),
            or_(*(column.ilike(pattern(query), escape='\\') for column in (DieModel.code, DieModel.description,
                DieModel.raw_model, DieModel.glass_size, cast(DieModel.id1, String), cast(DieModel.id2, String), cast(DieModel.length, String))))]
        count = await self.session.scalar(select(func.count()).select_from(DieModel).where(*filters))
        rows = list((await self.session.scalars(select(DieModel).where(*filters).order_by(DieModel.code, DieModel.id).offset(offset).limit(30))).all())
        return rows, count or 0

    async def get(self, tenant: UUID, die_id: UUID) -> DieModel:
        row = await self.session.scalar(select(DieModel).where(DieModel.id == die_id, DieModel.tenant_id == tenant, DieModel.is_deleted.is_(False)))
        if row is None:
            raise ValueError('Die not found')
        return row

    async def create(self, tenant: UUID, actor: UUID, data: dict, file: UploadFile | None) -> DieModel:
        data = dict(data, code=data['code'].upper())
        if await self.session.scalar(select(DieModel.id).where(DieModel.tenant_id == tenant, DieModel.code == data['code'])):
            raise ValueError('Die code already exists')
        identifier = uuid4()
        content = None
        if file:
            content = await validate_upload(file, allowed_types={'image/jpeg', 'image/png', 'image/webp', 'application/pdf'})
            if not content:
                raise ValueError('Die photo/chart cannot be empty')
            name = sanitize_filename(file.filename or 'chart')[:255]
            if self.storage is None:
                raise RuntimeError('File storage is not configured')
            data.update(image_path=self.storage.generate_file_path(tenant, 'die_charts', identifier, 1,
                'pdf' if file.content_type == 'application/pdf' else {'image/jpeg':'jpg','image/png':'png','image/webp':'webp'}[file.content_type]),
                image_name=name, image_type=file.content_type)
        row = DieModel(id=identifier, tenant_id=tenant, **data, created_by=actor, updated_by=actor)
        try:
            if content is not None:
                await asyncio.to_thread(self.storage.save_pdf, content, row.image_path)
            self.session.add(row)
            await self.session.flush()
            await AuditLogService(self.session).log_action(tenant, actor, 'DIE_CREATED', 'manufacturing_die', identifier, {}, {'code': row.code})
            await self.session.commit()
        except Exception:
            await self.session.rollback()
            if content is not None:
                try:
                    await asyncio.to_thread(self.storage.delete_pdf, row.image_path)
                except Exception:
                    logger.exception('die_chart_cleanup_failed', tenant_id=str(tenant), user_id=str(actor))
            raise
        return row

    async def for_work_order(self, tenant: UUID, work_order: UUID) -> list[WorkOrderDieModel]:
        exists = await self.session.scalar(select(WorkOrderModel.id).where(WorkOrderModel.id == work_order,
            WorkOrderModel.tenant_id == tenant, WorkOrderModel.is_deleted.is_(False)))
        if exists is None:
            raise ValueError('Work order not found')
        return list((await self.session.scalars(select(WorkOrderDieModel).where(WorkOrderDieModel.tenant_id == tenant,
            WorkOrderDieModel.work_order_id == work_order, WorkOrderDieModel.is_deleted.is_(False))
            .order_by(WorkOrderDieModel.created_at, WorkOrderDieModel.id))).all())
