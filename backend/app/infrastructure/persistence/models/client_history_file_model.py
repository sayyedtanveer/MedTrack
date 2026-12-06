"""Client archive files, independent of operational stock and order creation."""
from datetime import datetime, timezone
from uuid import UUID, uuid4

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, Integer, String, UniqueConstraint, CheckConstraint
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column

from backend.app.infrastructure.persistence.database import Base


class ClientHistoryFileModel(Base):
    __tablename__ = 'client_history_files'
    __table_args__ = (
        UniqueConstraint('tenant_id', 'client_id', 'dedup_key', name='uq_client_history_file_content'),
        Index('ix_client_history_files_client', 'tenant_id', 'client_id', 'is_deleted'),
        Index('ix_client_history_files_order', 'sales_order_id'),
        Index('ix_client_history_files_created', 'created_at'),
        Index('ix_client_history_files_created_by', 'created_by'),
        Index('ix_client_history_files_updated_by', 'updated_by'),
        Index('ix_client_history_files_source', 'source_file_id'),
        CheckConstraint('historical_year IS NULL OR historical_year BETWEEN 1900 AND 9999', name='ck_client_history_year'),
        CheckConstraint('file_size_bytes > 0', name='ck_client_history_file_size'),
    )
    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(ForeignKey('tenants.id', ondelete='RESTRICT'), nullable=False)
    client_id: Mapped[UUID] = mapped_column(ForeignKey('sales_clients.id', ondelete='RESTRICT'), nullable=False)
    sales_order_id: Mapped[UUID | None] = mapped_column(ForeignKey('sales_orders.id', ondelete='RESTRICT'))
    source_file_id: Mapped[UUID | None] = mapped_column(ForeignKey('client_history_files.id', ondelete='RESTRICT'))
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    product_name: Mapped[str] = mapped_column(String(255), nullable=False, default='')
    order_reference: Mapped[str] = mapped_column(String(100), nullable=False, default='')
    historical_year: Mapped[int | None] = mapped_column(Integer)
    revision: Mapped[str] = mapped_column(String(20), nullable=False, default='A')
    reusable: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    file_name: Mapped[str] = mapped_column(String(255), nullable=False)
    content_type: Mapped[str] = mapped_column(String(100), nullable=False)
    file_size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    storage_path: Mapped[str] = mapped_column(String(500), nullable=False)
    dedup_key: Mapped[str] = mapped_column(String(64), nullable=False)
    created_by: Mapped[UUID] = mapped_column(ForeignKey('users.id', ondelete='RESTRICT'), nullable=False)
    updated_by: Mapped[UUID] = mapped_column(ForeignKey('users.id', ondelete='RESTRICT'), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)
    is_deleted: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
