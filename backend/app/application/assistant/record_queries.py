"""Read the supported ERP record types using a fixed projection."""

from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.infrastructure.persistence.models.bom_model import BOMModel
from backend.app.infrastructure.persistence.models.material_model import MaterialModel
from backend.app.infrastructure.persistence.models.purchase_order_model import PurchaseOrderModel
from backend.app.infrastructure.persistence.models.sales_models import SalesOrderModel
from backend.app.infrastructure.persistence.models.work_order_model import WorkOrderModel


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
