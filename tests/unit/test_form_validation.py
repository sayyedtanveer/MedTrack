from datetime import date, timedelta
from uuid import uuid4

import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
from pydantic import ValidationError

from backend.app.interfaces.api.form_validation import validate_form
from backend.app.interfaces.api.sales.schemas import ClientCreateRequest, SalesOrderCreateRequest


def test_required_name():
    app = FastAPI(dependencies=[Depends(validate_form)])

    @app.post("/clients")
    def create(body: ClientCreateRequest):
        return body.name

    with TestClient(app) as client:
        for payload in ({}, {"name": ""}, {"name": "   "}):
            assert client.post("/clients", json=payload).status_code == 422
        assert client.post("/clients", json={"name": "Acme", "phone": ""}).status_code == 200


def test_order_date():
    today = date.today()
    data = dict(client_id=uuid4(), delivery_date=today)
    assert SalesOrderCreateRequest(**data).order_date == today
    assert SalesOrderCreateRequest(**data, order_date="2000-01-01").order_date == today
    with pytest.raises(ValidationError):
        SalesOrderCreateRequest(client_id=uuid4(), delivery_date=today - timedelta(days=1))


@pytest.mark.parametrize("blank", [None, "", "   "])
def test_qc_and_cancellation_require_evidence(blank):
    from backend.app.interfaces.api.sales.schemas import CancelOrderRequest
    from backend.app.interfaces.api.v1.schemas.quality_schemas import ApproveInspectionRequest
    from backend.app.interfaces.api.v1.schemas.supply_chain_schemas import NCRCreateRequest

    for schema, data, key in [
        (ApproveInspectionRequest, dict(work_order_id=uuid4()), "remarks"),
        (NCRCreateRequest, dict(inspection_id=uuid4(), ncr_type="reject"), "reason"),
        (CancelOrderRequest, {}, "reason"),
    ]:
        with pytest.raises(ValidationError):
            schema(**data, **({key: blank} if blank is not None else {}))
        schema(**data, **{key: "Inspection recorded"})


def test_incoming_inspection_and_quotation():
    from backend.app.interfaces.api.v1.schemas.supply_chain_schemas import (
        QualityInspectRequest, SupplierQuotationCreate,
    )
    data = dict(reference_id=uuid4(), material_id=uuid4(), warehouse_location_id=uuid4(),
                quantity=1, result="pass", remarks="Measured")
    for invalid in (dict(quantity=0), dict(remarks=" "), dict(details=[{}]),
                    dict(details=[dict(measured_value="1", is_passed=False)])):
        with pytest.raises(ValidationError):
            QualityInspectRequest(**(data | invalid))
    QualityInspectRequest(**data, details=[dict(measured_value="0", is_passed=True)])
    with pytest.raises(ValidationError):
        SupplierQuotationCreate(material_id=uuid4(), quantity=1, unit_price=0)


def test_delivery_requires_explicit_lines_and_shipping_details():
    from backend.app.interfaces.api.v1.schemas.delivery_schemas import (
        DeliveryCreate, DeliveryShipRequest, DeliveryCancelRequest,
    )
    from backend.app.interfaces.api.sales.schemas import ShipOrderRequest

    line = dict(sales_order_line_id=uuid4(), quantity=1)
    shipping = dict(carrier=" Courier ", tracking_number=" ABC ", notes=" Gate 2 ")
    data = dict(sales_order_id=uuid4(), lines=[line])
    direct = dict(shipped_by="operator", line_shipments={str(uuid4()): 1})
    for model, extra in [(DeliveryCreate, data), (DeliveryShipRequest, {}), (ShipOrderRequest, direct)]:
        assert model(**shipping, **extra).carrier == "Courier"
        for key in shipping:
            for blank in (None, "", "   ", "\t"):
                with pytest.raises(ValidationError):
                    model(**extra, **(shipping | {key: blank}))
            with pytest.raises(ValidationError):
                model(**extra, **{k: v for k, v in shipping.items() if k != key})
    for lines in ([], [line, line], [line | dict(quantity=0)], [line | dict(quantity=-1)]):
        with pytest.raises(ValidationError):
            DeliveryCreate(**shipping, sales_order_id=uuid4(), lines=lines)
    with pytest.raises(ValidationError):
        DeliveryCancelRequest(reason=" ")


def test_procurement_rejects_empty_orders_and_unpriced_lines():
    from backend.app.interfaces.api.v1.schemas.supply_chain_schemas import PurchaseOrderCreate, RFQCreate

    supplier, material = uuid4(), uuid4()
    line = dict(material_id=material, quantity=1, unit_price=2)
    PurchaseOrderCreate(supplier_id=supplier, lines=[line])
    for lines in ([], [line | dict(quantity=0)], [line | dict(unit_price=0)]):
        with pytest.raises(ValidationError):
            PurchaseOrderCreate(supplier_id=supplier, lines=lines)
    for lines, suppliers in (([], [supplier]), ([line], []), ([line | dict(quantity=0)], [supplier])):
        with pytest.raises(ValidationError):
            RFQCreate(lines=lines, supplier_ids=suppliers)


def test_finance_requires_an_amount_and_payment_method_and_valid_invoice():
    from backend.app.interfaces.api.v1.routes.finance import PaymentCreate, SupplierInvoiceCreate
    from backend.app.interfaces.api.v1.schemas.supply_chain_schemas import SupplierInvoiceSubmit

    today = date.today()
    payment = dict(invoice_id=uuid4(), payment_date=today, amount=10, payment_method="CASH")
    PaymentCreate(**payment)
    for invalid in (dict(amount=0), dict(payment_method="  ")):
        with pytest.raises(ValidationError):
            PaymentCreate(**(payment | invalid))
    invoice = dict(supplier_invoice_ref="INV-1", invoice_date=today, due_date=today,
                   subtotal=10, tax_amount=0, grand_total=10)
    for schema, fields in [(SupplierInvoiceCreate, dict(supplier_id=uuid4())), (SupplierInvoiceSubmit, {})]:
        schema(**invoice, **fields)
        for invalid in (dict(supplier_invoice_ref=" "), dict(subtotal=0), dict(tax_amount=-1),
                        dict(due_date=today-timedelta(days=1))):
            with pytest.raises(ValidationError):
                schema(**(invoice | invalid), **fields)


def test_explicit_variant_cost_and_job_card_completion():
    from backend.app.interfaces.api.v1.schemas.product_schemas import CreateItemVariantRequest
    from backend.app.interfaces.api.v1.schemas.work_order_schemas import CompleteJobCardRequest

    with pytest.raises(ValidationError):
        CreateItemVariantRequest(attribute_values={})
    assert CreateItemVariantRequest(attribute_values={}, standard_cost=0).standard_cost == 0
    for data in ({}, {"remarks": "  "}):
        with pytest.raises(ValidationError):
            CompleteJobCardRequest(**data)
    CompleteJobCardRequest(remarks="Finished assembly")


@pytest.mark.asyncio
async def test_fastapi_field_without_legacy_type_attribute():
    from types import SimpleNamespace
    from unittest.mock import AsyncMock

    request = SimpleNamespace(
        method="PATCH",
        scope={"route": SimpleNamespace(
            body_field=SimpleNamespace(field_info=SimpleNamespace(annotation=ClientCreateRequest))
        )},
        headers={"content-type": "application/json"},
        body=AsyncMock(return_value=b"{}"),
        json=AsyncMock(return_value={"name": "   "}),
    )
    from fastapi import HTTPException
    with pytest.raises(HTTPException) as exc:
        await validate_form(request)
    assert exc.value.status_code == 422
    request.json.return_value = {"name": "Acme"}
    await validate_form(request)


def test_nested_required_fields_on_put_and_patch():
    from pydantic import BaseModel

    class Line(BaseModel):
        name: str

    class Payload(BaseModel):
        lines: list[Line] | None = None

    app = FastAPI(dependencies=[Depends(validate_form)])

    @app.put("/form")
    @app.patch("/form")
    def update(body: Payload):
        return body

    with TestClient(app) as client:
        for method in (client.put, client.patch):
            assert method("/form", json={"lines": [{"name": "  "}]}).status_code == 422
            assert method("/form", json={"lines": [{"name": "valid"}]}).status_code == 200
