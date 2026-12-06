"""Attach chosen resources in the work order creation transaction; never commit here."""
from uuid import UUID
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from backend.app.infrastructure.persistence.models.die_model import DieModel, WorkOrderDieModel
from backend.app.infrastructure.persistence.models.technical_document_model import TechnicalDocumentModel as Doc, DocumentRevisionModel as Rev, DocumentAssociationModel as Association, FileAttachmentModel as File
from backend.app.infrastructure.persistence.models.work_order_model import WorkOrderModel
from backend.app.services.audit_log_service import AuditLogService


def die_specification(die: DieModel) -> dict:
    return {name: (str(getattr(die, name)) if getattr(die, name) is not None else None)
            for name in ('code', 'description', 'id1', 'id2', 'length', 'raw_model', 'price', 'glass_size')}


class WorkOrderResourcesService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def attach(self, tenant: UUID, actor: UUID, work_order: UUID,
                     revision_ids: list[UUID], die_ids: list[UUID], document_permission_confirmed: bool = False) -> None:
        revisions = set(revision_ids)
        dies = set(die_ids)
        if revisions and not document_permission_confirmed:
            raise ValueError('Confirm permission to use selected documents for this work order')
        if revisions:
            approved = set((await self.session.scalars(select(Rev.id).join(Doc, Doc.id == Rev.document_id).join(File, File.id == Rev.file_attachment_id).where(
                Rev.id.in_(revisions), Rev.tenant_id == tenant, Rev.status == 'APPROVED',
                Doc.tenant_id == tenant, Doc.is_active.is_(True), File.tenant_id == tenant).order_by(Rev.id).with_for_update(of=Rev))).all())
            if approved != revisions:
                raise ValueError('A selected document is missing, inactive or not approved')
        selected_dies = []
        if dies:
            selected_dies = list((await self.session.scalars(select(DieModel).where(DieModel.id.in_(dies),
                DieModel.tenant_id == tenant, DieModel.is_deleted.is_(False), DieModel.is_active.is_(True))
                .order_by(DieModel.id).with_for_update(of=DieModel))).all())
            if {die.id for die in selected_dies} != dies:
                raise ValueError('A selected die is missing or inactive')
        target = await self.session.scalar(select(WorkOrderModel.id).where(WorkOrderModel.id == work_order,
            WorkOrderModel.tenant_id == tenant, WorkOrderModel.is_deleted.is_(False)))
        if target is None:
            raise ValueError('Work order not found')
        # Validate the complete selection before adding either kind of link.
        for revision in sorted(revisions, key=str):
            self.session.add(Association(tenant_id=tenant, revision_id=revision, work_order_id=work_order,
                show_on_wo=True, is_print_package_included=False))
        for die in selected_dies:
            self.session.add(WorkOrderDieModel(tenant_id=tenant, work_order_id=work_order, die_id=die.id,
                specification=die_specification(die), created_by=actor, updated_by=actor))
        if revisions or dies:
            await self.session.flush()
            await AuditLogService(self.session).log_action(tenant, actor, 'WORK_ORDER_RESOURCES_LINKED',
                'work_order', work_order, {}, {'revision_ids': sorted(map(str, revisions)), 'die_ids': sorted(map(str, dies))})
