"""add a live ``stage`` column to jobs for progress streaming

Revision ID: c3a2b1d4e5f6
Revises: b2f1a9c7d3e4
Create Date: 2026-06-25

Adds a nullable, free-text ``stage`` column the worker advances through while a job is
``processing`` (``starting`` -> ``loading_pdf`` -> ``extracting`` -> ``persisting`` ->
``completed`` / ``failed``). The API streams it over SSE (``GET /jobs/events``) so the UI can
show live sub-step progress without polling. Table-level grants on ``jobs`` already cover the
new column for the RLS-subject ``billing_app`` role, and the existing owner/worker policies
apply unchanged.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = "c3a2b1d4e5f6"
down_revision: Union[str, Sequence[str], None] = "b2f1a9c7d3e4"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column("jobs", sa.Column("stage", sa.String(), nullable=True))


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("jobs", "stage")
