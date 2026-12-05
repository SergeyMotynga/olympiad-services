"""Сохраняет каталог операций и редактируемые права ролей."""

import sqlalchemy as sa
from alembic import op

revision = "access_0004"
down_revision = "access_0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "roles",
        sa.Column("permissions_revision", sa.BigInteger(), nullable=False, server_default="0"),
    )
    op.create_table(
        "permissions",
        sa.Column("code", sa.String(100), primary_key=True),
        sa.Column("service_code", sa.String(32), nullable=False),
        sa.Column("title", sa.String(160), nullable=False),
    )
    op.create_table(
        "role_permissions",
        sa.Column("role_id", sa.SmallInteger(), sa.ForeignKey("roles.id"), primary_key=True),
        sa.Column(
            "permission_code", sa.String(100), sa.ForeignKey("permissions.code"), primary_key=True
        ),
    )


def downgrade() -> None:
    op.drop_table("role_permissions")
    op.drop_table("permissions")
    op.drop_column("roles", "permissions_revision")
