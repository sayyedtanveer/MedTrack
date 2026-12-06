from datetime import datetime
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class ClientHistorySearchItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    code: str
    name: str
    email: str | None
    phone: str | None
    is_active: bool


class HistoryFileMetadata(BaseModel):
    title: str = Field(min_length=1, max_length=255)
    product_name: str = Field(default='', max_length=255)
    order_reference: str = Field(default='', max_length=100)
    sales_order_id: UUID | None = None
    historical_year: int | None = Field(default=None, ge=1900, le=9999)
    revision: str = Field(default='A', min_length=1, max_length=20)
    reusable: bool = False


class HistoryFileItem(BaseModel):
    id: str
    title: str
    file_name: str
    content_type: str
    revision: str
    source: str
    order_reference: str = ''
    product_name: str = ''
    historical_year: int | None = None
    created_at: datetime | None = None
    reusable: bool = False
    download_url: str


class HistoryUploadResult(BaseModel):
    item: HistoryFileItem
    duplicate: bool


class HistoryProduct(BaseModel):
    id: UUID
    name: str
    code: str
    quantity: Decimal
    unit_price: Decimal
    status: str


class HistoryOrder(BaseModel):
    id: UUID
    number: str
    order_date: str
    status: str
    total: Decimal
    products: list[HistoryProduct]
    files: list[HistoryFileItem]


class HistoryInvoice(BaseModel):
    id: UUID
    number: str
    status: str
    total: Decimal
    paid: Decimal


class ClientHistoryResponse(BaseModel):
    client: ClientHistorySearchItem
    address: str | None
    gst_number: str | None
    credit_limit: Decimal
    credit_used: Decimal
    total_orders: int
    matching_orders: int
    total_sales: Decimal
    orders: list[HistoryOrder]
    orders_offset: int
    orders_limit: int
    archive: list[HistoryFileItem]
    archive_total: int
    invoices: list[HistoryInvoice]
    invoice_total: int


class ReuseHistoryFileRequest(BaseModel):
    client_id: UUID
    metadata: HistoryFileMetadata
