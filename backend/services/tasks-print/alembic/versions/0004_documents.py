import sqlalchemy as sa
from alembic import op

revision = "tasks_print_0004"
down_revision = "tasks_print_0003"


def upgrade() -> None:
    op.add_column("print_sets", sa.Column("document", sa.LargeBinary()))
    op.create_index("team_sets", "print_sets", ["team_number", "id"])


def downgrade() -> None:
    op.drop_index("team_sets", table_name="print_sets")
    op.drop_column("print_sets", "document")
