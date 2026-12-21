from alembic import op

revision = "submissions_0003"
down_revision = "submissions_0002"


def upgrade() -> None:
    op.execute("""
        CREATE TABLE submissions (
            id uuid PRIMARY KEY,
            period_id uuid NOT NULL REFERENCES periods(id),
            author_id uuid NOT NULL,
            received_at timestamptz NOT NULL,
            fingerprint bytea NOT NULL,
            team_number bigint NOT NULL CHECK(team_number>0),
            sheet_id uuid NOT NULL,
            qr text NOT NULL,
            photo bytea NOT NULL,
            media_type text NOT NULL,
            task_id uuid,
            task_number int,
            attempt_number int,
            bonus text,
            reason text,
            revision int NOT NULL DEFAULT 1,
            edited_by uuid,
            edited_at timestamptz
        )
    """)
    op.execute("""CREATE UNIQUE INDEX accepted_sheet ON submissions(period_id,sheet_id)
                  WHERE reason IS NULL""")
    op.execute("""CREATE INDEX history_time ON submissions(received_at DESC,id DESC)""")


def downgrade() -> None:
    op.drop_table("submissions")
