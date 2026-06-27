"""add job ownership, metrics, caching columns + RLS policies and app role

Revision ID: b2f1a9c7d3e4
Revises: 0de1443cd0f2
Create Date: 2026-06-24

Adds per-user isolation: an owner column on ``jobs``, the RLS-subject ``billing_app``
application role, and Row-Level Security policies. The API and worker connect as
``billing_app`` (never the owner), and propagate the caller's identity via the
``app.user_id`` transaction-local setting that the policies read through
``current_setting(...)``.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "b2f1a9c7d3e4"
down_revision: Union[str, Sequence[str], None] = "0de1443cd0f2"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# Application role credentials must match APP_DB_CONNECTION_STRING in .env(.example).
APP_ROLE = "billing_app"
APP_ROLE_PASSWORD = "billing_app"


def upgrade() -> None:
    """Upgrade schema."""
    # --- New columns on jobs -------------------------------------------------
    # user_id is added with a temporary default so the (empty) table can take a NOT NULL
    # column; the default is then dropped so every future insert must supply an owner.
    op.add_column(
        "jobs",
        sa.Column("user_id", sa.String(), nullable=False, server_default=""),
    )
    op.alter_column("jobs", "user_id", server_default=None)

    op.add_column("jobs", sa.Column("content_hash", sa.String(), nullable=True))
    op.add_column(
        "jobs",
        sa.Column("retry_count", sa.Integer(), nullable=False, server_default="0"),
    )
    op.add_column(
        "jobs",
        sa.Column("token_usage", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    )
    op.add_column("jobs", sa.Column("cost_usd", sa.Float(), nullable=True))
    op.add_column(
        "jobs",
        sa.Column("processing_duration_seconds", sa.Float(), nullable=True),
    )
    # Retry backoff scheduling: earliest time a job may be (re)claimed.
    op.add_column(
        "jobs",
        sa.Column("next_attempt_at", sa.DateTime(timezone=True), nullable=True),
    )

    op.create_index("idx_jobs_user_id", "jobs", ["user_id"], unique=False)
    op.create_index(
        "idx_jobs_user_content", "jobs", ["user_id", "content_hash"], unique=False
    )

    # --- RLS-subject application role ----------------------------------------
    op.execute(
        f"""
        DO $$
        BEGIN
            IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = '{APP_ROLE}') THEN
                CREATE ROLE {APP_ROLE} LOGIN PASSWORD '{APP_ROLE_PASSWORD}';
            END IF;
        END
        $$;
        """
    )
    # Least privilege: connect + use schema + DML on application tables only. No ownership,
    # no BYPASSRLS, no superuser — so RLS always applies to this role.
    op.execute(
        f"""
        DO $$
        BEGIN
            EXECUTE format('GRANT CONNECT ON DATABASE %I TO {APP_ROLE}', current_database());
        END
        $$;
        """
    )
    op.execute(f"GRANT USAGE ON SCHEMA public TO {APP_ROLE};")
    op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON jobs TO {APP_ROLE};")
    op.execute(
        f"GRANT SELECT, USAGE ON ALL SEQUENCES IN SCHEMA public TO {APP_ROLE};"
    )

    # --- Row-Level Security on jobs ------------------------------------------
    op.execute("ALTER TABLE jobs ENABLE ROW LEVEL SECURITY;")
    op.execute("ALTER TABLE jobs FORCE ROW LEVEL SECURITY;")

    # Owner policy: a row is visible/writable only by its owner, identified by the
    # transaction-local app.user_id. Default-deny when the setting is unset (NULL).
    op.execute(
        f"""
        CREATE POLICY jobs_owner ON jobs
            AS PERMISSIVE FOR ALL TO {APP_ROLE}
            USING (user_id = current_setting('app.user_id', true))
            WITH CHECK (user_id = current_setting('app.user_id', true));
        """
    )
    # Worker policy: the queue operations (claim/recover) are inherently cross-user system
    # operations. They run only with app.is_worker = 'on', set transaction-locally for those
    # narrow statements. Result reads/writes never set this flag, so they stay owner-scoped.
    op.execute(
        f"""
        CREATE POLICY jobs_worker ON jobs
            AS PERMISSIVE FOR ALL TO {APP_ROLE}
            USING (current_setting('app.is_worker', true) = 'on')
            WITH CHECK (true);
        """
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.execute("DROP POLICY IF EXISTS jobs_worker ON jobs;")
    op.execute("DROP POLICY IF EXISTS jobs_owner ON jobs;")
    op.execute("ALTER TABLE jobs NO FORCE ROW LEVEL SECURITY;")
    op.execute("ALTER TABLE jobs DISABLE ROW LEVEL SECURITY;")

    op.execute(f"REVOKE ALL ON jobs FROM {APP_ROLE};")
    op.execute(f"REVOKE ALL ON ALL SEQUENCES IN SCHEMA public FROM {APP_ROLE};")
    op.execute(f"REVOKE USAGE ON SCHEMA public FROM {APP_ROLE};")
    # Role is left in place (it may own nothing but other DBs could reference it); drop only
    # if it exists and is safe to remove.
    op.execute(
        f"""
        DO $$
        BEGIN
            IF EXISTS (SELECT FROM pg_roles WHERE rolname = '{APP_ROLE}') THEN
                EXECUTE format('REVOKE CONNECT ON DATABASE %I FROM {APP_ROLE}', current_database());
                DROP ROLE {APP_ROLE};
            END IF;
        END
        $$;
        """
    )

    op.drop_index("idx_jobs_user_content", table_name="jobs")
    op.drop_index("idx_jobs_user_id", table_name="jobs")
    op.drop_column("jobs", "next_attempt_at")
    op.drop_column("jobs", "processing_duration_seconds")
    op.drop_column("jobs", "cost_usd")
    op.drop_column("jobs", "token_usage")
    op.drop_column("jobs", "retry_count")
    op.drop_column("jobs", "content_hash")
    op.drop_column("jobs", "user_id")
