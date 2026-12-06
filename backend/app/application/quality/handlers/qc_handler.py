"""QC Handler for approve/reject/rework operations."""
from __future__ import annotations

import uuid
from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.application.quality.commands.qc_commands import (
    ApproveInspectionCommand,
    RejectInspectionCommand,
    SendToReworkCommand,
    ScrapBatchCommand,
)
from backend.app.application.quality.services.qc_service import QCService
from backend.app.application.quality.handlers.fg_receive_command_handler import (
    FGReceiveCommandHandler,
)
from backend.app.application.manufacturing.services.inventory_service import InventoryService
from backend.app.domain.quality.entities.quality_inspection import (
    QualityInspection,
    InspectionResult,
    InspectionDetail,
)
from backend.app.domain.manufacturing.entities.work_order import (
    WorkOrder,
    WorkOrderStatus,
    InvalidStatusTransitionError,
)
from backend.app.infrastructure.persistence.models.quality_model import (
    QualityInspectionModel,
    InspectionDetailModel,
)
from backend.app.infrastructure.persistence.models.work_order_model import WorkOrderModel


class QCHandler:
    """Handler for QC operational actions.
    
    Responsibilities:
    - Approve inspection (WO: QC_PENDING → QC_APPROVED)
    - Reject inspection (WO: QC_PENDING → QC_REJECTED)
    - Send to rework (WO: QC_REJECTED → REWORK)
    - Scrap batch (WO: QC_REJECTED → REJECTED → CLOSED)
    - Integrate with WO status transitions
    - Trigger FG inventory increase on approval
    """

    def __init__(self, session: AsyncSession):
        self._session = session
        self._inventory = InventoryService(session)

    async def approve_inspection(self, command: ApproveInspectionCommand) -> QualityInspection:
        """Approve QC inspection and transition WO to QC_APPROVED."""
        # Load WO
        stmt = select(WorkOrderModel).where(
            WorkOrderModel.id == command.work_order_id,
            WorkOrderModel.tenant_id == command.tenant_id,
            WorkOrderModel.is_deleted.is_(False),
        ).with_for_update()
        result = await self._session.execute(stmt)
        wo_model = result.scalar_one_or_none()
        
        if not wo_model:
            raise ValueError(f"Work Order {command.work_order_id} not found")

        if wo_model.status == WorkOrderStatus.FG_RECEIVED.value:
            previous = await self._session.scalar(
                select(QualityInspectionModel).where(
                    QualityInspectionModel.tenant_id == command.tenant_id,
                    QualityInspectionModel.reference_type == "work_order",
                    QualityInspectionModel.reference_id == command.work_order_id,
                    QualityInspectionModel.result == InspectionResult.PASSED.value,
                ).order_by(QualityInspectionModel.created_at.desc()).limit(1)
            )
            if previous is not None:
                details = await self._session.scalars(
                    select(InspectionDetailModel).where(
                        InspectionDetailModel.tenant_id == command.tenant_id,
                        InspectionDetailModel.inspection_id == previous.id,
                    )
                )
                return QualityInspection(
                    id=previous.id,
                    tenant_id=previous.tenant_id,
                    reference_type=previous.reference_type,
                    reference_id=previous.reference_id,
                    inspection_date=previous.inspection_date,
                    inspector_id=previous.inspector_id,
                    result=InspectionResult.PASSED,
                    remarks=previous.remarks,
                    details=[
                        InspectionDetail(
                            parameter=detail.parameter,
                            measured_value=detail.measured_value,
                            tolerance_min=detail.tolerance_min,
                            tolerance_max=detail.tolerance_max,
                            is_passed=detail.is_passed,
                        )
                        for detail in details
                    ],
                )
        
        # Validate WO is in QC_PENDING
        if wo_model.status != WorkOrderStatus.QC_PENDING.value:
            raise InvalidStatusTransitionError(
                f"Cannot approve: WO must be in QC_PENDING, current: {wo_model.status}"
            )
        
        # Create domain inspection
        inspection = QualityInspection(
            tenant_id=command.tenant_id,
            reference_type="work_order",
            reference_id=command.work_order_id,
            inspection_date=command.inspection_date,
            inspector_id=command.inspector_id,
            result=InspectionResult.PASSED,
            remarks=command.remarks,
        )
        
        # Add details if provided
        if command.details:
            for detail_data in command.details:
                detail = InspectionDetail(
                    parameter=detail_data.get("parameter", ""),
                    measured_value=detail_data.get("measured_value"),
                    tolerance_min=detail_data.get("tolerance_min"),
                    tolerance_max=detail_data.get("tolerance_max"),
                    is_passed=detail_data.get("is_passed", True),
                )
                inspection.add_detail(detail)
        
        # Persist inspection
        inspection_model = QualityInspectionModel(
            id=inspection.id,
            tenant_id=inspection.tenant_id,
            reference_type=inspection.reference_type,
            reference_id=inspection.reference_id,
            inspection_date=inspection.inspection_date,
            inspector_id=inspection.inspector_id,
            result=inspection.result.value,
            remarks=inspection.remarks,
        )
        self._session.add(inspection_model)
        
        # Persist details
        for detail in inspection.details:
            detail_model = InspectionDetailModel(
                tenant_id=inspection.tenant_id,
                inspection_id=inspection.id,
                parameter=detail.parameter,
                measured_value=detail.measured_value,
                tolerance_min=detail.tolerance_min,
                tolerance_max=detail.tolerance_max,
                is_passed=detail.is_passed,
            )
            self._session.add(detail_model)
        
        # Transition WO to QC_APPROVED, then fire FGReceiveCommandHandler (Gap #3).
        wo_model.status = WorkOrderStatus.QC_APPROVED.value
        wo_model.updated_at = datetime.now(timezone.utc)

        await FGReceiveCommandHandler(self._session).handle(
            wo_id=command.work_order_id,
            tenant_id=command.tenant_id,
            received_by=command.inspector_id,
        )
        
        await self._session.flush()
        return inspection

    async def reject_inspection(self, command: RejectInspectionCommand) -> QualityInspection:
        """Reject QC inspection and transition WO to QC_REJECTED."""
        # Load WO
        stmt = select(WorkOrderModel).where(
            WorkOrderModel.id == command.work_order_id,
            WorkOrderModel.tenant_id == command.tenant_id,
            WorkOrderModel.is_deleted.is_(False),
        )
        result = await self._session.execute(stmt.with_for_update())
        wo_model = result.scalar_one_or_none()
        
        if not wo_model:
            raise ValueError(f"Work Order {command.work_order_id} not found")
        
        # Validate WO is in QC_PENDING
        if wo_model.status != WorkOrderStatus.QC_PENDING.value:
            raise InvalidStatusTransitionError(
                f"Cannot reject: WO must be in QC_PENDING, current: {wo_model.status}"
            )
        
        # Create domain inspection
        inspection = QualityInspection(
            tenant_id=command.tenant_id,
            reference_type="work_order",
            reference_id=command.work_order_id,
            inspection_date=command.inspection_date,
            inspector_id=command.inspector_id,
            result=InspectionResult.FAILED,
            remarks=command.reason,
            defect_details=command.defect_details,
            rework_required=command.rework_required,
            scrap_quantity=command.scrap_quantity,
        )
        
        # Add details if provided
        if command.details:
            for detail_data in command.details:
                detail = InspectionDetail(
                    parameter=detail_data.get("parameter", ""),
                    measured_value=detail_data.get("measured_value"),
                    tolerance_min=detail_data.get("tolerance_min"),
                    tolerance_max=detail_data.get("tolerance_max"),
                    is_passed=detail_data.get("is_passed", False),
                )
                inspection.add_detail(detail)
        
        # Persist inspection
        inspection_model = QualityInspectionModel(
            id=inspection.id,
            tenant_id=inspection.tenant_id,
            reference_type=inspection.reference_type,
            reference_id=inspection.reference_id,
            inspection_date=inspection.inspection_date,
            inspector_id=inspection.inspector_id,
            result=inspection.result.value,
            remarks=inspection.remarks,
        )
        self._session.add(inspection_model)
        
        # Persist details
        for detail in inspection.details:
            detail_model = InspectionDetailModel(
                tenant_id=inspection.tenant_id,
                inspection_id=inspection.id,
                parameter=detail.parameter,
                measured_value=detail.measured_value,
                tolerance_min=detail.tolerance_min,
                tolerance_max=detail.tolerance_max,
                is_passed=detail.is_passed,
            )
            self._session.add(detail_model)
        
        # Transition WO to QC_REJECTED
        wo_model.status = WorkOrderStatus.QC_REJECTED.value
        wo_model.updated_at = datetime.now(timezone.utc)
        
        await self._session.flush()
        return inspection

    async def send_to_rework(self, command: SendToReworkCommand) -> None:
        """Send rejected batch to rework.
        
        Triggers WO transition: QC_REJECTED → REWORK.
        """
        # Load WO
        stmt = select(WorkOrderModel).where(
            WorkOrderModel.id == command.work_order_id,
            WorkOrderModel.tenant_id == command.tenant_id,
            WorkOrderModel.is_deleted.is_(False),
        )
        result = await self._session.execute(stmt.with_for_update())
        wo_model = result.scalar_one_or_none()
        
        if not wo_model:
            raise ValueError(f"Work Order {command.work_order_id} not found")
        
        # Validate WO is in QC_REJECTED
        if wo_model.status != WorkOrderStatus.QC_REJECTED.value:
            raise InvalidStatusTransitionError(
                f"Cannot send to rework: WO must be in QC_REJECTED, current: {wo_model.status}"
            )
        
        # Transition WO to REWORK
        wo_model.status = WorkOrderStatus.REWORK.value
        wo_model.updated_at = datetime.now(timezone.utc)
        
        if reason := command.rework_reason.strip():
            inspection = await self._session.scalar(
                select(QualityInspectionModel).where(
                    QualityInspectionModel.tenant_id == command.tenant_id,
                    QualityInspectionModel.reference_type == "work_order",
                    QualityInspectionModel.reference_id == wo_model.id,
                    QualityInspectionModel.result == InspectionResult.FAILED.value,
                ).order_by(QualityInspectionModel.created_at.desc()).limit(1)
            )
            if inspection is not None:
                inspection.remarks = "\n".join(filter(None, (inspection.remarks, f"Rework instructions: {reason}")))

        await self._session.flush()

    async def scrap_batch(self, command: ScrapBatchCommand) -> None:
        """Scrap rejected batch.
        
        Triggers WO transition: QC_REJECTED → REJECTED → CLOSED.
        Inventory impact: 
          - ISSUED → REJECTED (via InventoryService)
          - Release remaining unreserved materials (reserved > issued) via RESERVATION_RELEASE (Req 18.3)
        """
        # Load WO
        stmt = select(WorkOrderModel).where(
            WorkOrderModel.id == command.work_order_id,
            WorkOrderModel.tenant_id == command.tenant_id,
            WorkOrderModel.is_deleted.is_(False),
        )
        result = await self._session.execute(stmt.with_for_update())
        wo_model = result.scalar_one_or_none()
        
        if not wo_model:
            raise ValueError(f"Work Order {command.work_order_id} not found")
        
        # Validate WO is in QC_REJECTED
        if wo_model.status != WorkOrderStatus.QC_REJECTED.value:
            raise InvalidStatusTransitionError(
                f"Cannot scrap: WO must be in QC_REJECTED, current: {wo_model.status}"
            )
        
        produced_quantity = Decimal(str(wo_model.produced_quantity or 0))
        scrap_quantity = command.scrap_quantity if command.scrap_quantity is not None else produced_quantity
        if not Decimal(0) <= scrap_quantity <= produced_quantity:
            raise ValueError("Scrap quantity must be between zero and the produced quantity")
        wo_model.scrap_quantity = scrap_quantity
        if reason := command.scrap_reason.strip():
            wo_model.notes = "\n".join(filter(None, (wo_model.notes, f"QC scrap: {reason}")))

        # A batch rejected by QC has no finished-goods receipt. Only release
        # unissued reservations for its input materials.
        from backend.app.infrastructure.persistence.models.work_order_model import WorkOrderMaterialModel
        wo_materials_stmt = select(WorkOrderMaterialModel).where(
            WorkOrderMaterialModel.work_order_id == command.work_order_id,
        )
        wo_materials = (await self._session.execute(wo_materials_stmt)).scalars().all()
        if scrap_quantity > 0:
            from backend.app.application.manufacturing.services.inventory_service import InventoryService

            inventory = self._inventory or InventoryService(self._session)
            await inventory.reject_stock(
                tenant_id=command.tenant_id,
                material_id=wo_model.product_id,
                quantity=scrap_quantity,
                work_order_id=command.work_order_id,
                created_by=command.inspector_id,
                reason=command.scrap_reason,
            )
        for wom in wo_materials:
            await self._inventory.cancel_work_order_reservation(
                tenant_id=command.tenant_id,
                material_id=wom.material_id,
                work_order_id=command.work_order_id,
                unit_id=wom.unit_id,
                created_by=command.inspector_id,
                remarks=f"WO scrapped - releasing remaining unreserved material",
            )
        
        # Close WO after scrap
        wo_model.status = WorkOrderStatus.CLOSED.value
        wo_model.updated_at = datetime.now(timezone.utc)
        
        await self._session.flush()
