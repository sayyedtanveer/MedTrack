"""add sales order documents and dies tables

Revision ID: 7a9e4c1d2b30
Revises: 536751cb60d3
Create Date: 2026-11-29 16:55:00.000000

"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


# revision identifiers, used by Alembic.
revision: str = '7a9e4c1d2b30'
down_revision = '536751cb60d3'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'sales_order_documents',
        sa.Column('id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('tenant_id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('sales_order_id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('revision_id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('show_on_wo', sa.Boolean(), nullable=False, server_default=sa.text('true')),
        sa.Column('is_print_package_included', sa.Boolean(), nullable=False, server_default=sa.text('false')),
        sa.Column('created_by', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('updated_by', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('is_deleted', sa.Boolean(), nullable=False, server_default=sa.text('false')),
        sa.Column('deleted_at', sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(['created_by'], ['users.id'], ondelete='RESTRICT'),
        sa.ForeignKeyConstraint(['revision_id'], ['document_revisions.id'], ondelete='RESTRICT'),
        sa.ForeignKeyConstraint(['sales_order_id'], ['sales_orders.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], ondelete='RESTRICT'),
        sa.ForeignKeyConstraint(['updated_by'], ['users.id'], ondelete='RESTRICT'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('tenant_id', 'sales_order_id', 'revision_id', name='uq_sales_order_document'),
    )
    op.create_index('ix_sales_order_documents_tenant_deleted', 'sales_order_documents', ['tenant_id', 'is_deleted'], unique=False)
    op.create_index('ix_sales_order_documents_order', 'sales_order_documents', ['sales_order_id'], unique=False)
    op.create_index('ix_sales_order_documents_revision', 'sales_order_documents', ['revision_id'], unique=False)

    op.create_table(
        'sales_order_dies',
        sa.Column('id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('tenant_id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('sales_order_id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('die_id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('specification', sa.JSON(), nullable=False),
        sa.Column('created_by', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('updated_by', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('is_deleted', sa.Boolean(), nullable=False, server_default=sa.text('false')),
        sa.Column('deleted_at', sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(['created_by'], ['users.id'], ondelete='RESTRICT'),
        sa.ForeignKeyConstraint(['die_id'], ['manufacturing_dies.id'], ondelete='RESTRICT'),
        sa.ForeignKeyConstraint(['sales_order_id'], ['sales_orders.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], ondelete='RESTRICT'),
        sa.ForeignKeyConstraint(['updated_by'], ['users.id'], ondelete='RESTRICT'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('tenant_id', 'sales_order_id', 'die_id', name='uq_sales_order_die'),
    )
    op.create_index('ix_sales_order_dies_tenant_deleted', 'sales_order_dies', ['tenant_id', 'is_deleted'], unique=False)
    op.create_index('ix_sales_order_dies_order', 'sales_order_dies', ['sales_order_id'], unique=False)
    op.create_index('ix_sales_order_dies_die', 'sales_order_dies', ['die_id'], unique=False)


def downgrade() -> None:
    op.drop_index('ix_sales_order_dies_die', table_name='sales_order_dies')
    op.drop_index('ix_sales_order_dies_order', table_name='sales_order_dies')
    op.drop_index('ix_sales_order_dies_tenant_deleted', table_name='sales_order_dies')
    op.drop_table('sales_order_dies')

    op.drop_index('ix_sales_order_documents_revision', table_name='sales_order_documents')
    op.drop_index('ix_sales_order_documents_order', table_name='sales_order_documents')
    op.drop_index('ix_sales_order_documents_tenant_deleted', table_name='sales_order_documents')
    op.drop_table('sales_order_documents')
