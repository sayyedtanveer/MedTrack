"""Read the supported ERP record types using a fixed projection."""

from uuid import UUID
from datetime import date

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.infrastructure.persistence.models.bom_model import BOMModel
from backend.app.infrastructure.persistence.models.material_model import MaterialModel
from backend.app.infrastructure.persistence.models.purchase_order_model import PurchaseOrderModel
from backend.app.infrastructure.persistence.models.sales_models import SalesOrderModel
from backend.app.infrastructure.persistence.models.work_order_model import WorkOrderModel
from backend.app.domain.sales.value_objects.order_status import OrderStatus


async def pending_sales_orders(
    session: AsyncSession, tenant_id: UUID, start: date | None, end: date | None,
) -> tuple[int, list[str]]:
    order = SalesOrderModel
    conditions = [order.tenant_id == tenant_id, order.is_deleted.is_(False),
                  order.status == OrderStatus.PENDING_APPROVAL.value]
    if start and end:
        conditions.extend((order.order_date >= start.isoformat(), order.order_date <= end.isoformat()))
    count = await session.scalar(select(func.count()).select_from(order).where(*conditions))
    numbers = await session.scalars(select(order.order_number).where(*conditions)
                                    .order_by(order.order_date.desc(), order.order_number).limit(10))
    return count or 0, list(numbers)


RECORDS = {
    "bom": (BOMModel, BOMModel.version, "BOM versions"),
    "manufacturing": (WorkOrderModel, WorkOrderModel.wo_number, "work orders"),
    "inventory": (MaterialModel, MaterialModel.name, "materials"),
    "sales": (SalesOrderModel, SalesOrderModel.order_number, "sales orders"),
    "procurement": (PurchaseOrderModel, PurchaseOrderModel.po_number, "purchase orders"),
}


async def assistant_records(
    session: AsyncSession, tenant_id: UUID, scope: str, *, limit: int = 0,
) -> tuple[int, list[dict[str, str]]]:
    model, label, _ = RECORDS[scope]
    conditions = (model.tenant_id == tenant_id, model.is_deleted.is_(False))
    count = await session.scalar(select(func.count()).select_from(model).where(*conditions))
    if not limit:
        return count or 0, []
    rows = await session.execute(
        select(model.id, label).where(*conditions).order_by(model.created_at.desc(), model.id).limit(limit)
    )
    return count or 0, [{"id": str(row_id), "name": name} for row_id, name in rows]
