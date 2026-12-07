"""allow work order product lines without legacy operation metadata

Revision ID: 20261207_1300
Revises: 20261207_1200
Create Date: 2026-12-07 19:15:00.000000

"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa


revision: str = "20261207_1300"
down_revision: str | None = "20261207_1200"
branch_labels = None
depends_on = None


def upgrade() -> None:
    connection = op.get_bind()
    inspector = sa.inspect(connection)
    if not inspector.has_table("work_order_lines"):
        return

    columns = {
        column["name"]: column
        for column in inspector.get_columns("work_order_lines")
    }
    operation_name = columns.get("operation_name")
    if operation_name is not None and not operation_name.get("nullable", True):
        op.alter_column(
            "work_order_lines",
            "operation_name",
            existing_type=operation_name["type"],
            nullable=True,
        )


def downgrade() -> None:
    # Intentionally irreversible: product-line rows may legitimately have no
    # operation metadata, so making this legacy column NOT NULL can break them.
    pass
