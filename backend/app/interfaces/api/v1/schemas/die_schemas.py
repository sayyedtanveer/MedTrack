from datetime import datetime
from decimal import Decimal
from uuid import UUID
from typing import Annotated
from pydantic import BaseModel, ConfigDict, Field, field_validator


Dimension = Annotated[Decimal, Field(ge=0, max_digits=18, decimal_places=3)]


class DieCreate(BaseModel):
    code: str = Field(min_length=1, max_length=50, pattern=r'^[A-Za-z0-9][A-Za-z0-9._/-]*$')
    description: str = Field(min_length=1, max_length=1000)
    id1: Dimension | None = None
    id2: Dimension | None = None
    length: Dimension | None = None
    raw_model: str = Field(default='', max_length=255)
    price: Decimal = Field(default=Decimal('0'), ge=0, max_digits=18, decimal_places=2)
    glass_size: str = Field(default='', max_length=100)

    @field_validator('description')
    @classmethod
    def nonblank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError('Description is required')
        return value.strip()


class DieResponse(DieCreate):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    is_active: bool
    created_at: datetime
    has_image: bool = False
    image_type: str | None = None


class DiePage(BaseModel):
    items: list[DieResponse]
    total: int


class WorkOrderDieResponse(BaseModel):
    id: UUID
    die_id: UUID
    specification: DieCreate
