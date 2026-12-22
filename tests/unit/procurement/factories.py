"""Persist complete purchasing relationships for pricing regression tests."""
from datetime import date
from uuid import uuid4
from sqlalchemy.ext.asyncio import AsyncSession
from backend.app.infrastructure.persistence.models.grn_model import GoodsReceiptNoteModel, GRNLineModel
from backend.app.infrastructure.persistence.models.purchase_order_model import PurchaseOrderModel, PurchaseOrderLineModel


async def receipt(session: AsyncSession, **fields) -> GoodsReceiptNoteModel:
    po = PurchaseOrderModel(id=uuid4(), tenant_id=fields['tenant_id'], supplier_id=fields['supplier_id'],
        po_number='PO-' + uuid4().hex[:12], order_date=date.today(), status='completed', created_by=fields['created_by'])
    session.add(po)
    await session.flush()
    return GoodsReceiptNoteModel(purchase_order_id=po.id, **fields)


async def receipt_line(session: AsyncSession, **fields) -> GRNLineModel:
    await session.flush()
    grn = await session.get(GoodsReceiptNoteModel, fields['grn_id'])
    quantity = fields['received_quantity']
    fields.setdefault('accepted_quantity', quantity - fields.get('rejected_quantity', 0))
    line = PurchaseOrderLineModel(id=uuid4(), tenant_id=fields['tenant_id'], purchase_order_id=grn.purchase_order_id,
        material_id=fields['material_id'], quantity=quantity, unit_price=fields['unit_price'])
    session.add(line)
    await session.flush()
    return GRNLineModel(po_line_id=line.id, po_quantity=quantity, **fields)
