"""
Delivery Service - Queue-First Operational Workspace for Delivery Team

Provides operational queue-first dashboard for delivery team with:
- Dispatch Queue: Orders ready for dispatch
- Delivery Queue: Orders in transit
- Completed Queue: Recently delivered orders
- Integration with WorkflowOrchestrationService for sales order updates
"""
from __future__ import annotations

import uuid
import logging
from datetime import datetime, timezone, timedelta
from typing import Dict, Any, List

from sqlalchemy import select, func, and_
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import raiseload

from backend.app.infrastructure.persistence.models.delivery_model import DeliveryOrderModel
from backend.app.infrastructure.persistence.models.sales_models import SalesOrderModel
from backend.app.application.manufacturing.services.workflow_orchestration_service import WorkflowOrchestrationService

logger = logging.getLogger(__name__)


class DeliveryService:
    """
    Service for Delivery operational workspace with queue-first design.
    """
    
    def __init__(self, session: AsyncSession):
        self.session = session
        self.workflow_service = WorkflowOrchestrationService(session)
    
    async def get_delivery_dashboard(
        self,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
    ) -> Dict[str, Any]:
        """
        Get comprehensive delivery dashboard with all operational queues.
        
        Returns:
        - Dispatch Queue: Orders ready for dispatch
        - In Transit Queue: Orders currently being delivered
        - Completed Queue: Recently delivered orders
        - Delivery metrics
        """
        return {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "dispatch_queue": await self._get_dispatch_queue(tenant_id),
            "in_transit_queue": await self._get_in_transit_queue(tenant_id),
            "completed_queue": await self._get_completed_queue(tenant_id),
            "metrics": await self._get_delivery_metrics(tenant_id),
        }
    
    _DISPATCH_STATUSES = ("READY_TO_SHIP", "PACKING")
    # The canonical delivery service uses SHIPPED; the operational workspace
    # also has legacy IN_TRANSIT shipments.
    _TRANSIT_STATUSES = ("SHIPPED", "IN_TRANSIT")

    @staticmethod
    def _sales_order_join(tenant_id: uuid.UUID):
        return and_(
            SalesOrderModel.id == DeliveryOrderModel.sales_order_id,
            SalesOrderModel.tenant_id == tenant_id,
            SalesOrderModel.is_deleted.is_(False),
        )

    def _queue_query(self, tenant_id: uuid.UUID):
        return (
            select(
                DeliveryOrderModel, SalesOrderModel.order_number,
                SalesOrderModel.client_id, SalesOrderModel.priority,
                SalesOrderModel.expected_delivery_date,
            )
            .select_from(DeliveryOrderModel)
            .options(raiseload(DeliveryOrderModel.lines))
            .outerjoin(SalesOrderModel, self._sales_order_join(tenant_id))
            .where(
                DeliveryOrderModel.tenant_id == tenant_id,
                DeliveryOrderModel.is_deleted.is_(False),
            )
        )

    @staticmethod
    def _queue_item(delivery, order_number, client_id) -> dict:
        return {
            "delivery_order_id": str(delivery.id),
            "delivery_number": delivery.delivery_number,
            "sales_order_id": str(delivery.sales_order_id) if delivery.sales_order_id else None,
            "sales_order_number": order_number,
            "status": delivery.status,
            "client_id": str(client_id) if client_id else None,
        }

    async def _get_dispatch_queue(self, tenant_id: uuid.UUID) -> List[Dict[str, Any]]:
        """Get orders ready for dispatch."""
        stmt = (
            self._queue_query(tenant_id)
            .where(DeliveryOrderModel.status.in_(self._DISPATCH_STATUSES))
            .order_by(DeliveryOrderModel.created_at.asc())
            .limit(20)
        )
        rows = (await self.session.execute(stmt)).all()
        return [
            {
                **self._queue_item(delivery, order_number, client_id),
                # There is no order-specific shipping address on this model.
                "shipping_address": None,
                "created_at": delivery.created_at.isoformat() if delivery.created_at else None,
                "priority": priority or "NORMAL",
            }
            for delivery, order_number, client_id, priority, _ in rows
        ]

    async def _get_in_transit_queue(self, tenant_id: uuid.UUID) -> List[Dict[str, Any]]:
        """Get orders currently in transit."""
        stmt = (
            self._queue_query(tenant_id)
            .where(DeliveryOrderModel.status.in_(self._TRANSIT_STATUSES))
            .order_by(DeliveryOrderModel.shipped_at.asc())
            .limit(20)
        )
        rows = (await self.session.execute(stmt)).all()
        return [
            {
                **self._queue_item(delivery, order_number, client_id),
                "tracking_number": delivery.tracking_number,
                "shipped_at": delivery.shipped_at.isoformat() if delivery.shipped_at else None,
                "estimated_delivery": expected_delivery.isoformat() if expected_delivery else None,
            }
            for delivery, order_number, client_id, _, expected_delivery in rows
        ]

    async def _get_completed_queue(self, tenant_id: uuid.UUID) -> List[Dict[str, Any]]:
        """Get recently completed deliveries (last 30 days)."""
        since = datetime.now(timezone.utc) - timedelta(days=30)
        stmt = (
            self._queue_query(tenant_id)
            .where(DeliveryOrderModel.status == "DELIVERED", DeliveryOrderModel.delivered_at >= since)
            .order_by(DeliveryOrderModel.delivered_at.desc())
            .limit(20)
        )
        rows = (await self.session.execute(stmt)).all()
        return [
            {
                **self._queue_item(delivery, order_number, client_id),
                "delivery_date": delivery.delivered_at.isoformat() if delivery.delivered_at else None,
            }
            for delivery, order_number, client_id, _, _ in rows
        ]

    async def _get_delivery_metrics(self, tenant_id: uuid.UUID) -> Dict[str, Any]:
        """Calculate all dashboard counts in one tenant-scoped SQL query."""
        now = datetime.now(timezone.utc)
        month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        in_transit = DeliveryOrderModel.status.in_(self._TRANSIT_STATUSES)
        stmt = (
            select(
                func.count(DeliveryOrderModel.id).filter(
                    DeliveryOrderModel.status == "DELIVERED", DeliveryOrderModel.delivered_at >= month_start
                ),
                func.count(DeliveryOrderModel.id).filter(DeliveryOrderModel.status.in_(self._DISPATCH_STATUSES)),
                func.count(DeliveryOrderModel.id).filter(in_transit),
                func.count(DeliveryOrderModel.id).filter(
                    in_transit, SalesOrderModel.expected_delivery_date < now.date()
                ),
            )
            .select_from(DeliveryOrderModel)
            .outerjoin(SalesOrderModel, self._sales_order_join(tenant_id))
            .where(
                DeliveryOrderModel.tenant_id == tenant_id,
                DeliveryOrderModel.is_deleted.is_(False),
            )
        )
        total, pending, transit, overdue = (await self.session.execute(stmt)).one()
        return {
            "total_deliveries_this_month": total,
            "pending_dispatch": pending,
            "in_transit": transit,
            "overdue_deliveries": overdue,
        }

    async def dispatch_order(
        self,
        tenant_id: uuid.UUID,
        delivery_order_id: uuid.UUID,
        tracking_number: str,
        dispatched_by: uuid.UUID,
    ) -> Dict[str, Any]:
        """
        Dispatch a delivery order.
        
        Transition: READY_TO_SHIP → IN_TRANSIT
        Action: Update delivery order status, trigger sales order SHIPPED status
        """
        stmt = select(DeliveryOrderModel).where(
            and_(
                DeliveryOrderModel.id == delivery_order_id,
                DeliveryOrderModel.tenant_id == tenant_id,
                DeliveryOrderModel.is_deleted.is_(False),
            )
        )
        
        result = await self.session.execute(stmt)
        do = result.scalar_one_or_none()
        
        if not do:
            raise ValueError(f"Delivery order {delivery_order_id} not found")
        
        if do.status not in ["READY_TO_SHIP", "PACKING"]:
            raise ValueError(f"Cannot dispatch order in {do.status} status")
        
        do.status = "IN_TRANSIT"
        do.shipped_at = datetime.now(timezone.utc)
        do.tracking_number = tracking_number
        do.updated_at = datetime.now(timezone.utc)
        
        # Update linked sales order to SHIPPED if exists
        if do.sales_order_id:
            so_stmt = select(SalesOrderModel).where(
                and_(
                    SalesOrderModel.id == do.sales_order_id,
                    SalesOrderModel.tenant_id == tenant_id,
                    SalesOrderModel.is_deleted.is_(False),
                )
            )
            so_result = await self.session.execute(so_stmt)
            sales_order = so_result.scalar_one_or_none()
            if sales_order and sales_order.status not in ("SHIPPED", "DELIVERED", "INVOICED", "PAYMENT_RECEIVED", "COMPLETED"):
                sales_order.status = "SHIPPED"
                sales_order.updated_at = datetime.now(timezone.utc)
        
        return {
            "delivery_order_id": str(delivery_order_id),
            "status": do.status,
            "tracking_number": tracking_number,
            "message": "Order dispatched successfully",
        }
    
    async def confirm_delivery(
        self,
        tenant_id: uuid.UUID,
        delivery_order_id: uuid.UUID,
        delivery_notes: str,
        confirmed_by: uuid.UUID,
    ) -> Dict[str, Any]:
        """
        Confirm delivery of an order.
        
        Transition: IN_TRANSIT → DELIVERED
        Action: Update delivery order status, trigger sales order DELIVERED status
        """
        stmt = select(DeliveryOrderModel).where(
            and_(
                DeliveryOrderModel.id == delivery_order_id,
                DeliveryOrderModel.tenant_id == tenant_id,
                DeliveryOrderModel.is_deleted.is_(False),
            )
        )
        
        result = await self.session.execute(stmt)
        do = result.scalar_one_or_none()
        
        if not do:
            raise ValueError(f"Delivery order {delivery_order_id} not found")
        
        if do.status != "IN_TRANSIT":
            raise ValueError(f"Cannot confirm delivery for order in {do.status} status")
        
        do.status = "DELIVERED"
        do.delivered_at = datetime.now(timezone.utc)
        if delivery_notes:
            do.notes = f"{do.notes}\n{delivery_notes}" if do.notes else delivery_notes
        do.updated_at = datetime.now(timezone.utc)
        
        # Update linked sales order to DELIVERED, then trigger auto-invoice (Gap #7)
        if do.sales_order_id:
            so_stmt = select(SalesOrderModel).where(
                and_(
                    SalesOrderModel.id == do.sales_order_id,
                    SalesOrderModel.tenant_id == tenant_id,
                    SalesOrderModel.is_deleted.is_(False),
                )
            )
            so_result = await self.session.execute(so_stmt)
            sales_order = so_result.scalar_one_or_none()
            if sales_order and sales_order.status not in ("DELIVERED", "INVOICED", "PAYMENT_RECEIVED", "COMPLETED"):
                sales_order.status = "DELIVERED"
                sales_order.updated_at = datetime.now(timezone.utc)
            # Flush so on_order_delivered sees SO in DELIVERED state
            await self.session.flush()
            # Trigger auto-invoice via WorkflowOrchestrationService (Req 36.3, 37.1–37.5)
            await self.workflow_service.on_order_delivered(
                tenant_id=tenant_id,
                sales_order_id=do.sales_order_id,
            )
        
        return {
            "delivery_order_id": str(delivery_order_id),
            "status": do.status,
            "delivery_date": do.delivered_at.isoformat(),
            "message": "Delivery confirmed successfully",
        }
