"""Создаёт комплекты и выданные бланки."""

import sqlalchemy as sa
from alembic import op

revision = "tasks_print_0003"
down_revision = "tasks_print_0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "print_sets",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("team_number", sa.BigInteger(), nullable=False),
        sa.Column("format", sa.Text(), nullable=False),
    )
    op.create_table(
        "print_sheets",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "set_id", sa.Uuid(), sa.ForeignKey("print_sets.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("task_id", sa.Uuid(), sa.ForeignKey("tasks.id")),
        sa.Column("task_number", sa.Integer()),
        sa.Column("attempt_number", sa.Integer()),
        sa.Column("bonus", sa.Text()),
        sa.Column("qr_data", sa.Text(), nullable=False),
        sa.UniqueConstraint("set_id", "position"),
        sa.CheckConstraint(
            "(task_id IS NOT NULL AND task_number IS NOT NULL AND bonus IS NULL) OR "
            "(task_id IS NULL AND task_number IS NULL AND attempt_number IS NULL "
            "AND bonus IS NOT NULL)",
            name="ck_print_sheet_content",
        ),
    )


def downgrade() -> None:
    op.drop_table("print_sheets")
    op.drop_table("print_sets")
