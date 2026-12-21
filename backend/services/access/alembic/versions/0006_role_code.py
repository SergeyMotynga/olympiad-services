"""Добавляет генерацию кодов пользовательских ролей в PostgreSQL."""

import sqlalchemy as sa
from alembic import op

revision = "access_0006"
down_revision = "access_0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.alter_column(
        "roles",
        "code",
        server_default=sa.text("'custom_' || replace(gen_random_uuid()::text, '-', '')"),
    )


def downgrade() -> None:
    op.alter_column("roles", "code", server_default=None)
