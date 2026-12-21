import sqlalchemy as sa
from alembic import op

revision = "access_0008"
down_revision = "access_0007"


def upgrade() -> None:
    op.create_table("retired_permissions", sa.Column("code", sa.String(100), primary_key=True))


def downgrade() -> None:
    op.drop_table("retired_permissions")
