"""Reusable die master and immutable work-order die specifications."""
from datetime import datetime, timezone
from decimal import Decimal
from uuid import UUID, uuid4
from sqlalchemy import Boolean, DateTime, ForeignKey, Index, JSON, Numeric, String, UniqueConstraint, CheckConstraint, text
from sqlalchemy.orm import Mapped, mapped_column
from backend.app.infrastructure.persistence.database import Base


class DieAudit:
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(ForeignKey('tenants.id', ondelete='RESTRICT'), nullable=False, index=True)
    created_by: Mapped[UUID] = mapped_column(ForeignKey('users.id', ondelete='RESTRICT'), nullable=False, index=True)
    updated_by: Mapped[UUID] = mapped_column(ForeignKey('users.id', ondelete='RESTRICT'), nullable=False, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False, index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc), nullable=False)
    is_deleted: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class DieModel(DieAudit, Base):
    __tablename__ = 'manufacturing_dies'
    code: Mapped[str] = mapped_column(String(50), nullable=False)
    description: Mapped[str] = mapped_column(String(1000), nullable=False)
    id1: Mapped[Decimal | None] = mapped_column(Numeric(18, 3))
    id2: Mapped[Decimal | None] = mapped_column(Numeric(18, 3))
    length: Mapped[Decimal | None] = mapped_column(Numeric(18, 3))
    raw_model: Mapped[str] = mapped_column(String(255), default='', nullable=False)
    price: Mapped[Decimal] = mapped_column(Numeric(18, 2), default=0, nullable=False)
    glass_size: Mapped[str] = mapped_column(String(100), default='', nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    image_path: Mapped[str | None] = mapped_column(String(500))
    image_name: Mapped[str | None] = mapped_column(String(255))
    image_type: Mapped[str | None] = mapped_column(String(100))
    __table_args__ = (
        UniqueConstraint('tenant_id', 'code', name='uq_die_tenant_code'),
        Index('ix_die_tenant_deleted', 'tenant_id', 'is_deleted'),
        Index('ix_die_active', 'is_active', postgresql_where=text('is_deleted = false')),
        CheckConstraint('price >= 0 AND (id1 IS NULL OR id1 >= 0) AND (id2 IS NULL OR id2 >= 0) AND (length IS NULL OR length >= 0)', name='ck_die_nonnegative'),
    )


class WorkOrderDieModel(DieAudit, Base):
    __tablename__ = 'work_order_dies'
    work_order_id: Mapped[UUID] = mapped_column(ForeignKey('work_orders.id', ondelete='RESTRICT'), nullable=False, index=True)
    die_id: Mapped[UUID] = mapped_column(ForeignKey('manufacturing_dies.id', ondelete='RESTRICT'), nullable=False, index=True)
    specification: Mapped[dict] = mapped_column(JSON, nullable=False)
    __table_args__ = (
        UniqueConstraint('tenant_id', 'work_order_id', 'die_id', name='uq_work_order_die'),
        Index('ix_work_order_die_tenant_deleted', 'tenant_id', 'is_deleted'),
    )
