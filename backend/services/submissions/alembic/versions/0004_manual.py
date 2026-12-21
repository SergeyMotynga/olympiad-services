import sqlalchemy as sa
from alembic import op

revision = "submissions_0004"
down_revision = "submissions_0003"


def upgrade() -> None:
    op.add_column(
        "submissions", sa.Column("manual", sa.Boolean(), nullable=False, server_default=sa.false())
    )


def downgrade() -> None:
    op.drop_column("submissions", "manual")
