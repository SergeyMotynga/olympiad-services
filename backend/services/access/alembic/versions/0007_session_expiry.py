from alembic import op

revision = "access_0007"
down_revision = "access_0006"


def upgrade() -> None:
    op.create_index("ix_sessions_expiry", "sessions", ["expires_at", "id"])


def downgrade() -> None:
    op.drop_index("ix_sessions_expiry", table_name="sessions")
