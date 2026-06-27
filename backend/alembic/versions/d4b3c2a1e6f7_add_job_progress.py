"""add a numeric ``progress`` column to jobs for real-time percent tracking

Revision ID: d4b3c2a1e6f7
Revises: c3a2b1d4e5f6
Create Date: 2026-06-27

Adds a nullable integer ``progress`` (0–100) the worker advances alongside the free-text
``stage`` message while a job is ``processing``. The API streams it over SSE (``GET /jobs/events``)
so the UI can render a live progress bar. Table-level grants on ``jobs`` already cover the new
column for the RLS-subject ``billing_app`` role; the existing owner/worker policies apply unchanged.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = "d4b3c2a1e6f7"
down_revision: Union[str, Sequence[str], None] = "c3a2b1d4e5f6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column("jobs", sa.Column("progress", sa.Integer(), nullable=True))


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("jobs", "progress")
