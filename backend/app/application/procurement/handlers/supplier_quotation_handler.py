"""
Supplier Quotation application handler with domain entity integration.

Coordinates quotation lifecycle transitions using SupplierQuotation domain entity.
"""
from __future__ import annotations

import uuid
from typing import Optional
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.infrastructure.persistence.models.quality_model import SupplierQuotationModel
from backend.app.domain.procurement.entities import (
    SupplierQuotation,
    SupplierQuotationStatus,
    InvalidQuotationTransitionError,
    QuotationRejectedError,
)
from backend.app.infrastructure.persistence.unit_of_work import SQLAlchemyUnitOfWork


class SupplierQuotationHandler:
    """Handler for supplier quotation business logic with state machine validation."""

    def __init__(self, session: AsyncSession):
        self.session = session
        self.uow: Optional[SQLAlchemyUnitOfWork] = None

    def with_uow(self, uow: SQLAlchemyUnitOfWork) -> SupplierQuotationHandler:
        """Fluent setter for UnitOfWork (for event dispatch)."""
        self.uow = uow
        return self

    async def submit_quotation(self, quotation_id: uuid.UUID, tenant_id: uuid.UUID) -> dict[str, str]:
        await self._transition(quotation_id, tenant_id, SupplierQuotationStatus.SUBMITTED)
        return {"status": "ok", "quotation_id": str(quotation_id)}

    async def approve_quotation(self, quotation_id: uuid.UUID, tenant_id: uuid.UUID) -> dict[str, str]:
        await self._transition(quotation_id, tenant_id, SupplierQuotationStatus.APPROVED)
        return {"status": "ok", "quotation_id": str(quotation_id)}

    async def reject_quotation(self, quotation_id: uuid.UUID, tenant_id: uuid.UUID) -> dict[str, str]:
        await self._transition(quotation_id, tenant_id, SupplierQuotationStatus.REJECTED)
        return {"status": "rejected", "quotation_id": str(quotation_id)}

    async def _transition(
        self,
        quotation_id: uuid.UUID,
        tenant_id: uuid.UUID,
        new_status: SupplierQuotationStatus,
    ) -> None:
        quotation = await self.session.scalar(
            select(SupplierQuotationModel).where(
                SupplierQuotationModel.id == quotation_id,
                SupplierQuotationModel.tenant_id == tenant_id,
                SupplierQuotationModel.is_deleted.is_(False),
            ).with_for_update(of=SupplierQuotationModel)
        )
        if quotation is None:
            raise ValueError(f"Quotation {quotation_id} not found")
        try:
            SupplierQuotation.validate_transition(SupplierQuotationStatus(quotation.status.upper()), new_status)
        except (InvalidQuotationTransitionError, QuotationRejectedError) as exc:
            raise ValueError(str(exc)) from exc
        quotation.status = new_status.value.lower()
        quotation.updated_at = datetime.now(timezone.utc)
        await self.session.flush()
