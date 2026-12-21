from alembic import op

revision = "submissions_0002"
down_revision = "submissions_0001"


def upgrade() -> None:
    op.execute("""
        CREATE TABLE periods (
            id uuid PRIMARY KEY,
            opened_at timestamptz NOT NULL,
            deadline timestamptz NOT NULL CHECK (deadline > opened_at),
            author_id uuid NOT NULL,
            EXCLUDE USING gist (tstzrange(opened_at, deadline, '[)') WITH &&)
        )
    """)


def downgrade() -> None:
    op.drop_table("periods")
