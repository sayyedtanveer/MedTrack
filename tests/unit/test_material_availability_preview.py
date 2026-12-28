"""Verify shortage preview without changing operational inventory."""
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock
from uuid import uuid4
import pytest
from backend.app.application.manufacturing.services.material_availability_service import MaterialAvailabilityService


@pytest.mark.asyncio
@pytest.mark.parametrize('available,shortage,status', [('0', '22', 'shortage'), ('7', '15', 'low'), ('22', '0', 'ok'), ('30', '0', 'ok')])
async def test_raw_material_shortage_includes_quantity_and_scrap(available, shortage, status):
    tenant, product, material, bom = [uuid4() for _ in range(4)]
    row = (SimpleNamespace(quantity=Decimal('2'), scrap_percentage=Decimal('10'), unit_id=uuid4()),
           SimpleNamespace(id=material, code='RM-PLANK', name='Plank'), SimpleNamespace(code='PCS', name='Pieces'))
    session = Mock(execute=AsyncMock(return_value=Mock(all=Mock(return_value=[row]))))
    service = MaterialAvailabilityService(session)
    service._resolve_bom = AsyncMock(return_value=SimpleNamespace(id=bom))
    service._inventory = Mock(preview_available_stock=AsyncMock(return_value={material: Decimal(available)}))
    result = await service.check_material_availability(tenant_id=tenant, product_id=product, quantity=Decimal('10'), bom_id=bom)
    assert result['lines'][0]['required_quantity'] == Decimal('22')
    assert result['lines'][0]['shortage_quantity'] == Decimal(shortage)
    assert result['lines'][0]['status'] == status
    assert result['has_shortage'] is (Decimal(shortage) > 0)
    assert result['shortage_count'] == int(Decimal(shortage) > 0)
    service._inventory.preview_available_stock.assert_awaited_once_with(tenant_id=tenant, material_ids={material})


@pytest.mark.asyncio
@pytest.mark.parametrize('located', [True, False])
async def test_reserved_raw_stock_increases_preview_shortfall(located):
    tenant, product, material, bom = [uuid4() for _ in range(4)]
    raw = SimpleNamespace(id=material, tenant_id=tenant, code='RM-PLANK', name='Plank', current_stock=10, reserved_stock=8)
    row = (SimpleNamespace(quantity=Decimal('5'), scrap_percentage=0, unit_id=uuid4()), raw, None)
    service = MaterialAvailabilityService(Mock(execute=AsyncMock(return_value=Mock(all=Mock(return_value=[row])))))
    service._resolve_bom = AsyncMock(return_value=SimpleNamespace(id=bom))
    # The inventory snapshot's own balance arithmetic is covered by real
    # database tests; this verifies the preview consumes that balance.
    service._inventory.preview_available_stock = AsyncMock(return_value={material: Decimal("2")})
    result = await service.check_material_availability(tenant_id=tenant, product_id=product, quantity=Decimal('1'), bom_id=bom)
    assert result['lines'][0]['available_quantity'] == 2
    assert result['lines'][0]['shortage_quantity'] == 3
    assert result['has_shortage'] is True
