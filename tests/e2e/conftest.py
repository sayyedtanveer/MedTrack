"""
E2E test suite root conftest — re-exports all shared fixtures.

Fixtures defined in tests/e2e/fixtures/conftest.py are discovered here
so that every phase subdirectory (phase_0_business_config/, phase_1_company_setup/,
etc.) automatically has access to them without extra imports.
"""
# Re-export all shared fixtures by importing the fixtures module.
# pytest collects conftest.py files from the rootdir down, so this file
# is the canonical conftest for the entire tests/e2e/ tree.
from tests.e2e.fixtures.conftest import (  # noqa: F401
    event_loop,
    e2e_db_engine,
    e2e_session_factory,
    e2e_db_session,
    test_tenant,
    admin_user,
    _make_jwt,
    make_token_headers,
    seed_number_series,
    async_client,
    authenticated_client,
    NUMBER_SERIES_ENTITY_TYPES,
    _DEFAULT_NUMBER_SERIES,
)

import pytest
import uuid
from datetime import datetime, timezone
from sqlalchemy import select
from backend.app.infrastructure.persistence.models.sales_models import SalesOrderModel, SalesOrderLineModel
from backend.app.infrastructure.persistence.models.item_variant_model import ItemVariantModel
from backend.app.infrastructure.persistence.models.material_model import MaterialModel
from backend.app.infrastructure.persistence.models.bom_model import BOMModel, BOMLineModel
from backend.app.infrastructure.persistence.models.stock_level_model import StockLevelModel
from backend.app.infrastructure.persistence.models.supplier_model import SupplierModel


@pytest.fixture
async def db_session(e2e_db_session):
    yield e2e_db_session


@pytest.fixture
def test_tenant_id(test_tenant):
    return test_tenant.id


@pytest.fixture
def admin_user_id(admin_user):
    return admin_user['id']


@pytest.fixture
def admin_token(admin_user):
    return admin_user['token']


@pytest.fixture
def regular_user_token(test_tenant):
    return _make_jwt(user_id=uuid.uuid4(), tenant_id=test_tenant.id, role='viewer')


@pytest.fixture
async def seeded_materials(db_session, test_tenant, admin_user, request):
    from tests.e2e.fixtures.operational_data import sales_order_with_stock
    order_id, _ = await sales_order_with_stock(db_session, test_tenant, admin_user['id'])
    order = await db_session.get(SalesOrderModel, order_id)
    line = await db_session.scalar(select(SalesOrderLineModel).where(SalesOrderLineModel.sales_order_id == order_id))
    variant = await db_session.get(ItemVariantModel, line.product_id)
    fg = await db_session.get(MaterialModel, variant.material_id)
    order.status = 'PRODUCTION'
    line.quantity = 100; line.allocated_quantity = 0; line.production_required = True; line.shortfall_quantity = 100
    fg.current_stock = 0; fg.reserved_stock = 0
    bucket = await db_session.scalar(select(StockLevelModel).where(StockLevelModel.material_id == fg.id))
    bucket.quantity = 0
    raw = MaterialModel(id=uuid.uuid4(), tenant_id=test_tenant.id, code='RM-' + uuid.uuid4().hex[:8],
        name='Raw material', base_unit_id=line.uom_id, current_stock=1000 if 'phase_4_quality' in str(request.node.path) else 10, reserved_stock=0, created_by=admin_user['id'])
    supplier = SupplierModel(id=uuid.uuid4(), tenant_id=test_tenant.id, code='SUP-' + uuid.uuid4().hex[:8], name='Supplier')
    bom = BOMModel(id=uuid.uuid4(), tenant_id=test_tenant.id, variant_id=variant.id, version='1', is_active=True,
        valid_from=datetime.now(timezone.utc), created_by=admin_user['id'])
    db_session.add_all([raw, supplier, bom]); await db_session.flush()
    db_session.add(StockLevelModel(
        tenant_id=test_tenant.id,
        material_id=raw.id,
        location_id=uuid.uuid5(test_tenant.id, 'e2e-warehouse'),
        stock_status="available",
        quantity=raw.current_stock,
    ))
    db_session.add(BOMLineModel(id=uuid.uuid4(), tenant_id=test_tenant.id, bom_id=bom.id, material_id=raw.id,
        quantity=2, unit_id=line.uom_id, scrap_percentage=0))
    await db_session.commit()
    return dict(raw_1=raw, fg_1=fg, bom_1=bom, variant_id=variant.id, so_id=order_id, supplier_id=str(supplier.id))
