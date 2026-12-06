"""Create a fully linked, tenant-scoped sales order for dispatch and finance tests."""
from datetime import date, datetime, timezone
from decimal import Decimal
from uuid import uuid4, uuid5
from sqlalchemy.ext.asyncio import AsyncSession
from backend.app.infrastructure.persistence.models.sales_models import ClientModel, SalesOrderModel, SalesOrderLineModel
from backend.app.infrastructure.persistence.models.unit_of_measure_model import UnitOfMeasureModel
from backend.app.infrastructure.persistence.models.item_template_model import ItemTemplateModel
from backend.app.infrastructure.persistence.models.item_variant_model import ItemVariantModel
from backend.app.infrastructure.persistence.models.material_model import MaterialModel
from backend.app.infrastructure.persistence.models.stock_level_model import StockLevelModel
from backend.app.infrastructure.persistence.models.inventory_reservation_model import InventoryReservationModel


async def sales_order_with_stock(session: AsyncSession, tenant, actor, *, delivered=False):
    unit = UnitOfMeasureModel(id=uuid4(), tenant_id=tenant.id, code='EA-' + uuid4().hex[:8], name='Each', is_active=True, created_at=datetime.now(timezone.utc), updated_at=datetime.now(timezone.utc))
    material = MaterialModel(id=uuid4(), tenant_id=tenant.id, code='FG-' + uuid4().hex[:8], name='Finished goods',
        material_type='finished', base_unit_id=unit.id, current_stock=100, reserved_stock=0 if delivered else 10, created_by=actor)
    template = ItemTemplateModel(id=uuid4(), tenant_id=tenant.id, code='T-' + uuid4().hex[:8], name='Finished product', base_unit_id=unit.id)
    variant = ItemVariantModel(id=uuid4(), tenant_id=tenant.id, template_id=template.id, variant_key='DEFAULT',
        code='V-' + uuid4().hex[:8], name='Finished product', material_id=material.id, base_unit_id=unit.id, attribute_values={})
    client = ClientModel(id=uuid4(), tenant_id=tenant.id, code='C-' + uuid4().hex[:8], name='Test client', credit_limit=1000000)
    session.add_all([unit, material, template, variant, client]); await session.flush()
    session.add(StockLevelModel(tenant_id=tenant.id, material_id=material.id, location_id=uuid5(tenant.id, 'e2e-warehouse'), stock_status='available', quantity=100))
    order = SalesOrderModel(id=uuid4(), tenant_id=tenant.id, order_number='SO-' + uuid4().hex[:10], client_id=client.id,
        status='DELIVERED' if delivered else 'READY_FOR_DISPATCH', order_date=date.today().isoformat(),
        delivery_date=date.today().isoformat(), subtotal=1000, tax_amount=100, grand_total=1100, created_by=str(actor))
    session.add(order); await session.flush()
    line = SalesOrderLineModel(id=uuid4(), sales_order_id=order.id, product_id=variant.id, product_type='variant', uom_id=unit.id,
        quantity=10, unit_price=100, line_total=1000, tax_rate=10, tax_amount=100, allocated_quantity=10, dispatched_quantity=10 if delivered else 0, shipped_quantity=10 if delivered else 0, line_status='COMPLETED')
    session.add(line)
    if not delivered:
        session.add(InventoryReservationModel(tenant_id=tenant.id, material_id=material.id, reference_type='sales_order', reference_id=order.id,
            quantity=10, unit_id=unit.id, status='RESERVED'))
    await session.flush()
    return order.id, [{'sales_order_line_id': line.id, 'quantity': Decimal('10')}]


async def complete_for_qc(client, token, work_order_id, produced_quantity=100, scrap_quantity=0):
    """Reach QC through the real release/issue/start/record-production API steps."""
    headers = {'Authorization': 'Bearer ' + token}
    prefix = '/api/v1/work-orders/' + str(work_order_id)
    response = await client.post(prefix + '/release', headers=headers)
    assert response.status_code == 200, response.text
    response = await client.get(prefix, headers=headers)
    assert response.status_code == 200, response.text
    for material in response.json()['materials']:
        remaining = Decimal(str(material['required_quantity'])) - Decimal(str(material['issued_quantity']))
        if remaining <= 0:
            continue
        response = await client.post('/api/v1/storekeeper/issue-material', headers=headers, json={
            'work_order_id': str(work_order_id), 'material_id': material['material_id'],
            'unit_id': material['unit_id'], 'quantity': str(remaining),
        })
        assert response.status_code == 200, response.text
    response = await client.post(prefix + '/start', headers=headers)
    assert response.status_code == 200, response.text
    response = await client.post(prefix + '/record-production', headers=headers, json={
        'produced_quantity': produced_quantity, 'scrap_quantity': scrap_quantity,
    })
    assert response.status_code == 200, response.text
    return await client.post(prefix + '/complete', headers=headers)
