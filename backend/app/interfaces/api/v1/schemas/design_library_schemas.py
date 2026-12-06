"""Standalone design library requests and responses."""
from datetime import datetime
from uuid import UUID
from pydantic import BaseModel, Field


class LibraryMetadata(BaseModel):
    title: str = Field(min_length=1, max_length=255)
    category: str = Field(default='Drawing', min_length=1, max_length=50)
    revision: str = Field(default='A', min_length=1, max_length=20)
    reference: str = Field(default='', max_length=700)


class LibraryWorkOrder(BaseModel):
    id: UUID
    number: str


class LibraryFile(BaseModel):
    id: str
    title: str
    file_name: str
    content_type: str
    revision: str
    source: str = 'Design Library'
    order_reference: str = ''
    created_at: datetime
    reusable: bool = False
    download_url: str
    category: str
    reference: str
    status: str
    work_orders: list[LibraryWorkOrder]


class LibraryPage(BaseModel):
    items: list[LibraryFile]
    total: int


class LibraryUploadResult(BaseModel):
    duplicate: bool


class LibraryLink(BaseModel):
    work_order_id: UUID
    work_order_line_id: UUID | None = None
    show_on_wo: bool = True
    include_in_package: bool = False
    permission_confirmed: bool
