"""Sales Order Docs & Design and Die resource search, validation, and linking service."""
from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from uuid import UUID, uuid4

from sqlalchemy import String, cast, func, inspect, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.application.documents.services.document_storage_service import (
    DocumentStorageService,
)
from backend.app.infrastructure.persistence.models.die_model import DieModel
from backend.app.infrastructure.persistence.models.sales_models import (
    SalesOrderDieModel,
    SalesOrderDocumentModel,
    SalesOrderModel,
)
from backend.app.infrastructure.persistence.models.technical_document_model import (
    DocumentRevisionModel as Rev,
    FileAttachmentModel as File,
    TechnicalDocumentModel as Doc,
)
from backend.app.services.audit_log_service import AuditLogService


def _like_pattern(value: str) -> str:
    cleaned = value.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{cleaned}%"


def die_specification(die: DieModel) -> dict:
    """Capture an immutable snapshot of die dimensions and metadata."""
    return {
        name: (str(getattr(die, name)) if getattr(die, name) is not None else None)
        for name in ("code", "description", "id1", "id2", "length", "raw_model", "price", "glass_size")
    }


class SalesOrderResourcesService:
    """Manages Docs & Design and Die associations on Sales Orders."""

    def __init__(
        self,
        session: AsyncSession,
        storage: DocumentStorageService | None = None,
    ) -> None:
        self.session = session
        self.storage = storage

    async def search_documents(
        self,
        tenant_id: UUID,
        query: str = "",
        offset: int = 0,
    ) -> dict:
        """Search approved, active technical documents and design library revisions."""
        term = _like_pattern(query)
        filters = [
            Rev.tenant_id == tenant_id,
            Rev.status == "APPROVED",
            Doc.tenant_id == tenant_id,
            Doc.is_active.is_(True),
            File.tenant_id == tenant_id,
            or_(
                Doc.name.ilike(term, escape="\\"),
                Doc.document_number.ilike(term, escape="\\"),
                Doc.document_category.ilike(term, escape="\\"),
                File.file_name.ilike(term, escape="\\"),
                Rev.notes.ilike(term, escape="\\"),
            ),
        ]
        base = (
            select(Rev, Doc, File)
            .join(Doc, Doc.id == Rev.document_id)
            .join(File, File.id == Rev.file_attachment_id)
            .where(*filters)
        )
        total = await self.session.scalar(select(func.count()).select_from(base.subquery()))
        rows = (
            await self.session.execute(
                base.order_by(Rev.created_at.desc(), Rev.id).offset(offset).limit(30)
            )
        ).all()

        return {
            "total": total or 0,
            "items": [
                {
                    "id": str(rev.id),
                    "title": doc.name,
                    "document_number": doc.document_number,
                    "category": doc.document_category,
                    "revision": rev.revision_code,
                    "file_name": file.file_name,
                    "content_type": file.content_type,
                    "status": rev.status,
                    "reference": rev.notes or "",
                    "source": "Design Library",
                    "created_at": rev.created_at,
                    "download_url": f"/sales/resources/documents/{rev.id}/download",
                }
                for rev, doc, file in rows
            ],
        }

    async def search_dies(
        self,
        tenant_id: UUID,
        query: str = "",
        offset: int = 0,
    ) -> dict:
        """Search active Die Master items for a tenant."""
        term = _like_pattern(query)
        filters = [
            DieModel.tenant_id == tenant_id,
            DieModel.is_deleted.is_(False),
            DieModel.is_active.is_(True),
            or_(
                *(
                    column.ilike(term, escape="\\")
                    for column in (
                        DieModel.code,
                        DieModel.description,
                        DieModel.raw_model,
                        DieModel.glass_size,
                        cast(DieModel.id1, String),
                        cast(DieModel.id2, String),
                        cast(DieModel.length, String),
                    )
                )
            ),
        ]
        total = await self.session.scalar(
            select(func.count()).select_from(DieModel).where(*filters)
        )
        rows = list(
            (
                await self.session.scalars(
                    select(DieModel)
                    .where(*filters)
                    .order_by(DieModel.code, DieModel.id)
                    .offset(offset)
                    .limit(30)
                )
            ).all()
        )
        return {
            "total": total or 0,
            "items": [
                {
                    "id": str(row.id),
                    "code": row.code,
                    "description": row.description,
                    "id1": str(row.id1) if row.id1 is not None else None,
                    "id2": str(row.id2) if row.id2 is not None else None,
                    "length": str(row.length) if row.length is not None else None,
                    "raw_model": row.raw_model,
                    "price": str(row.price),
                    "glass_size": row.glass_size,
                    "is_active": row.is_active,
                    "has_image": bool(row.image_path),
                    "image_type": row.image_type,
                    "created_at": row.created_at,
                }
                for row in rows
            ],
        }

    async def get_document_download(
        self,
        tenant_id: UUID,
        revision_id: UUID,
    ) -> tuple[bytes, str, str]:
        """Load file bytes for an approved or sales-linked document revision."""
        row = (
            await self.session.execute(
                select(Rev, Doc, File)
                .join(Doc, Doc.id == Rev.document_id)
                .join(File, File.id == Rev.file_attachment_id)
                .where(
                    Rev.id == revision_id,
                    Rev.tenant_id == tenant_id,
                    Doc.tenant_id == tenant_id,
                    File.tenant_id == tenant_id,
                )
            )
        ).first()
        if row is None:
            raise ValueError("Document revision not found")
        rev, doc, file = row

        linked_on_order = await self.session.scalar(
            select(SalesOrderDocumentModel.id).where(
                SalesOrderDocumentModel.tenant_id == tenant_id,
                SalesOrderDocumentModel.revision_id == revision_id,
                SalesOrderDocumentModel.is_deleted.is_(False),
            )
        )
        if not linked_on_order and (not doc.is_active or rev.status != "APPROVED"):
            raise ValueError("Document revision is inactive or not approved")

        storage = self.storage or DocumentStorageService()
        content = await asyncio.to_thread(storage.load_pdf, file.cloudinary_public_id)
        return content, file.file_name, file.content_type or "application/octet-stream"

    async def attach(
        self,
        tenant_id: UUID,
        actor_id: UUID,
        sales_order_id: UUID,
        revision_ids: list[UUID],
        die_ids: list[UUID],
        document_permission_confirmed: bool = False,
        *,
        replace: bool = False,
    ) -> None:
        """Validate and link approved Docs & Design and active Dies to a Sales Order."""
        order = await self.session.scalar(
            select(SalesOrderModel).where(
                SalesOrderModel.id == sales_order_id,
                SalesOrderModel.tenant_id == tenant_id,
                SalesOrderModel.is_deleted.is_(False),
            )
        )
        if order is None:
            raise ValueError("Sales order not found")
        _editable_statuses = {"DRAFT", "PENDING_APPROVAL"}
        if replace and str(order.status).upper() not in _editable_statuses:
            raise ValueError("Docs & Design and Dies can only be updated on DRAFT or PENDING_APPROVAL sales orders")

        revisions = set(revision_ids)
        dies = set(die_ids)

        if revisions and not document_permission_confirmed:
            raise ValueError("Confirm permission to use selected Docs & Design for this sales order")

        existing_doc_rows = list(
            (
                await self.session.scalars(
                    select(SalesOrderDocumentModel).where(
                        SalesOrderDocumentModel.tenant_id == tenant_id,
                        SalesOrderDocumentModel.sales_order_id == sales_order_id,
                    )
                )
            ).all()
        )
        existing_docs_by_rev = {row.revision_id: row for row in existing_doc_rows}

        if revisions:
            approved = set(
                (
                    await self.session.scalars(
                        select(Rev.id)
                        .join(Doc, Doc.id == Rev.document_id)
                        .join(File, File.id == Rev.file_attachment_id)
                        .where(
                            Rev.id.in_(revisions),
                            Rev.tenant_id == tenant_id,
                            Rev.status == "APPROVED",
                            Doc.tenant_id == tenant_id,
                            Doc.is_active.is_(True),
                            File.tenant_id == tenant_id,
                        )
                        .order_by(Rev.id)
                        .with_for_update(of=Rev)
                    )
                ).all()
            )
            already_active_revs = {
                rev_id for rev_id, row in existing_docs_by_rev.items() if not row.is_deleted
            }
            if not (revisions - already_active_revs).issubset(approved):
                raise ValueError("A selected document is missing, inactive, or not approved")

        existing_die_rows = list(
            (
                await self.session.scalars(
                    select(SalesOrderDieModel).where(
                        SalesOrderDieModel.tenant_id == tenant_id,
                        SalesOrderDieModel.sales_order_id == sales_order_id,
                    )
                )
            ).all()
        )
        existing_dies_by_id = {row.die_id: row for row in existing_die_rows}

        selected_dies: dict[UUID, DieModel] = {}
        if dies:
            die_models = list(
                (
                    await self.session.scalars(
                        select(DieModel)
                        .where(
                            DieModel.id.in_(dies),
                            DieModel.tenant_id == tenant_id,
                            DieModel.is_deleted.is_(False),
                            DieModel.is_active.is_(True),
                        )
                        .order_by(DieModel.id)
                        .with_for_update(of=DieModel)
                    )
                ).all()
            )
            selected_dies = {die.id: die for die in die_models}
            already_active_dies = {
                d_id for d_id, row in existing_dies_by_id.items() if not row.is_deleted
            }
            if not (dies - already_active_dies).issubset(selected_dies.keys()):
                raise ValueError("A selected die is missing or inactive")

        now = datetime.now(timezone.utc)

        if replace:
            for row in existing_doc_rows:
                if row.revision_id not in revisions and not row.is_deleted:
                    row.is_deleted = True
                    row.deleted_at = now
                    row.updated_by = actor_id
                    row.updated_at = now
            for row in existing_die_rows:
                if row.die_id not in dies and not row.is_deleted:
                    row.is_deleted = True
                    row.deleted_at = now
                    row.updated_by = actor_id
                    row.updated_at = now

        for revision_id in sorted(revisions, key=str):
            existing = existing_docs_by_rev.get(revision_id)
            if existing is not None:
                if existing.is_deleted:
                    existing.is_deleted = False
                    existing.deleted_at = None
                    existing.updated_by = actor_id
                    existing.updated_at = now
            else:
                self.session.add(
                    SalesOrderDocumentModel(
                        id=uuid4(),
                        tenant_id=tenant_id,
                        sales_order_id=sales_order_id,
                        revision_id=revision_id,
                        show_on_wo=True,
                        is_print_package_included=False,
                        created_by=actor_id,
                        updated_by=actor_id,
                        created_at=now,
                        updated_at=now,
                    )
                )

        for die_id in sorted(dies, key=str):
            existing = existing_dies_by_id.get(die_id)
            die_model = selected_dies.get(die_id)
            if existing is not None:
                if existing.is_deleted:
                    existing.is_deleted = False
                    existing.deleted_at = None
                    if die_model is not None:
                        existing.specification = die_specification(die_model)
                    existing.updated_by = actor_id
                    existing.updated_at = now
            elif die_model is not None:
                self.session.add(
                    SalesOrderDieModel(
                        id=uuid4(),
                        tenant_id=tenant_id,
                        sales_order_id=sales_order_id,
                        die_id=die_id,
                        specification=die_specification(die_model),
                        created_by=actor_id,
                        updated_by=actor_id,
                        created_at=now,
                        updated_at=now,
                    )
                )

        if revisions or dies or replace:
            await self.session.flush()
            await AuditLogService(self.session).log_action(
                tenant_id,
                actor_id,
                "SALES_ORDER_RESOURCES_LINKED",
                "sales_order",
                sales_order_id,
                {},
                {
                    "revision_ids": sorted(map(str, revisions)),
                    "die_ids": sorted(map(str, dies)),
                },
            )

    async def get_for_orders(
        self,
        tenant_id: UUID,
        order_ids: list[UUID],
    ) -> tuple[dict[UUID, list[dict]], dict[UUID, list[dict]]]:
        """Batch-load linked documents and dies for sales orders."""
        if not order_ids:
            return {}, {}

        connection = await self.session.connection()
        resource_tables_ready = await connection.run_sync(
            lambda sync_connection: inspect(sync_connection).has_table("sales_order_documents")
            and inspect(sync_connection).has_table("sales_order_dies")
        )
        if not resource_tables_ready:
            return {}, {}

        doc_rows = (
            await self.session.execute(
                select(SalesOrderDocumentModel, Rev, Doc, File)
                .join(Rev, Rev.id == SalesOrderDocumentModel.revision_id)
                .join(Doc, Doc.id == Rev.document_id)
                .join(File, File.id == Rev.file_attachment_id)
                .where(
                    SalesOrderDocumentModel.tenant_id == tenant_id,
                    SalesOrderDocumentModel.sales_order_id.in_(order_ids),
                    SalesOrderDocumentModel.is_deleted.is_(False),
                    Rev.tenant_id == tenant_id,
                    Doc.tenant_id == tenant_id,
                    File.tenant_id == tenant_id,
                )
                .order_by(SalesOrderDocumentModel.created_at.asc(), SalesOrderDocumentModel.id.asc())
            )
        ).all()

        docs_by_order: dict[UUID, list[dict]] = {}
        for link, rev, doc, file in doc_rows:
            docs_by_order.setdefault(link.sales_order_id, []).append(
                {
                    "id": str(link.id),
                    "revision_id": str(rev.id),
                    "title": doc.name,
                    "document_number": doc.document_number,
                    "category": doc.document_category,
                    "revision_code": rev.revision_code,
                    "file_name": file.file_name,
                    "content_type": file.content_type,
                    "status": rev.status,
                    "reference": rev.notes or "",
                    "show_on_wo": link.show_on_wo,
                    "is_print_package_included": link.is_print_package_included,
                    "download_url": f"/sales/resources/documents/{rev.id}/download",
                    "created_at": link.created_at.isoformat(),
                }
            )

        die_rows = (
            await self.session.execute(
                select(SalesOrderDieModel, DieModel)
                .outerjoin(
                    DieModel,
                    (DieModel.id == SalesOrderDieModel.die_id)
                    & (DieModel.tenant_id == tenant_id),
                )
                .where(
                    SalesOrderDieModel.tenant_id == tenant_id,
                    SalesOrderDieModel.sales_order_id.in_(order_ids),
                    SalesOrderDieModel.is_deleted.is_(False),
                )
                .order_by(SalesOrderDieModel.created_at.asc(), SalesOrderDieModel.id.asc())
            )
        ).all()

        dies_by_order: dict[UUID, list[dict]] = {}
        for link, die in die_rows:
            dies_by_order.setdefault(link.sales_order_id, []).append(
                {
                    "id": str(link.id),
                    "die_id": str(link.die_id),
                    "specification": link.specification,
                    "has_image": bool(die and die.image_path),
                    "image_type": die.image_type if die else None,
                    "created_at": link.created_at.isoformat(),
                }
            )

        return docs_by_order, dies_by_order
