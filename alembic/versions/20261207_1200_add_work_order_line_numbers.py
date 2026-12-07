"""add line numbers to work order lines

Revision ID: 20261207_1200
Revises: 86b7978b2846
Create Date: 2026-12-07 18:45:00.000000

"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa


revision: str = "20261207_1200"
down_revision: str | None = "86b7978b2846"
branch_labels = None
depends_on = None


def upgrade() -> None:
    connection = op.get_bind()
    inspector = sa.inspect(connection)
    if not inspector.has_table("work_order_lines"):
        return

    columns = {column["name"] for column in inspector.get_columns("work_order_lines")}
    if "line_number" not in columns:
        op.add_column(
            "work_order_lines",
            sa.Column("line_number", sa.Integer(), nullable=True),
        )

    connection.execute(
        sa.text(
            """
            WITH ranked_lines AS (
                SELECT id,
                       row_number() OVER (
                           PARTITION BY work_order_id ORDER BY created_at, id
                       ) AS line_number
                FROM work_order_lines
            )
            UPDATE work_order_lines AS lines
            SET line_number = ranked_lines.line_number
            FROM ranked_lines
            WHERE lines.id = ranked_lines.id
              AND lines.line_number IS NULL
            """
        )
    )
    op.alter_column(
        "work_order_lines",
        "line_number",
        existing_type=sa.Integer(),
        nullable=False,
        server_default=sa.text("1"),
    )


def downgrade() -> None:
    connection = op.get_bind()
    inspector = sa.inspect(connection)
    if inspector.has_table("work_order_lines"):
        columns = {column["name"] for column in inspector.get_columns("work_order_lines")}
        if "line_number" in columns:
            op.drop_column("work_order_lines", "line_number")
