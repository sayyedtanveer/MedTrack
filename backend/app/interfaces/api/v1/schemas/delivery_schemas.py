from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import List, Optional
from uuid import UUID

from pydantic import BaseModel, Field, ConfigDict, field_validator


class DeliveryLineCreate(BaseModel):
    sales_order_line_id: UUID
    quantity: Decimal = Field(gt=0)


class ShippingDetails(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    carrier: str = Field(min_length=1, max_length=120)
    tracking_number: str = Field(min_length=1, max_length=120)
    notes: str = Field(min_length=1)


class DeliveryCreate(ShippingDetails):
    sales_order_id: UUID
    lines: List[DeliveryLineCreate] = Field(min_length=1)

    @field_validator("lines")
    @classmethod
    def distinct_lines(cls, lines):
        if len({line.sales_order_line_id for line in lines}) != len(lines):
            raise ValueError("Enter each sales order line once")
        return lines


class DeliveryShipRequest(ShippingDetails):
    pass


class DeliveryCancelRequest(BaseModel):
    reason: str = Field(min_length=1, max_length=500, pattern=r"\S")


class DeliveryLineResponse(BaseModel):
    id: UUID
    sales_order_line_id: UUID
    variant_id: UUID
    quantity: Decimal
    created_at: datetime

    class Config:
        from_attributes = True


class DeliveryResponse(BaseModel):
    id: UUID
    delivery_number: str
    sales_order_id: UUID
    status: str
    carrier: Optional[str] = None
    tracking_number: Optional[str] = None
    shipped_at: Optional[datetime] = None
    delivered_at: Optional[datetime] = None
    cancelled_at: Optional[datetime] = None
    cancelled_by: Optional[UUID] = None
    cancellation_reason: Optional[str] = None
    notes: Optional[str] = None
    lines: List[DeliveryLineResponse] = []
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True
