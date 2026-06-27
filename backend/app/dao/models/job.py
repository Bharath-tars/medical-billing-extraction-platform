from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, Float, Index, Integer, String, Text, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.dao.models.base import TimestampBase


class Job(TimestampBase):
    """One extraction job in the queue."""

    __tablename__ = "jobs"

    __table_args__ = (
        Index("idx_jobs_status", "status"),
        Index("idx_jobs_created_at", "created_at"),
        Index(
            "idx_jobs_status_created",
            "status",
            "created_at",
            postgresql_where="status = 'pending'",
        ),
        Index("idx_jobs_user_id", "user_id"),
        Index("idx_jobs_user_content", "user_id", "content_hash"),
    )

    id: Mapped[str] = mapped_column(
        String,
        primary_key=True,
        server_default=text("gen_random_uuid()::text"),
    )
    # Owner of the job. RLS policies isolate every row on this column.
    user_id: Mapped[str] = mapped_column(String, nullable=False)
    pdf_filename: Mapped[str] = mapped_column(String, nullable=False)
    pdf_path: Mapped[str] = mapped_column(String, nullable=False)
    # SHA-256 of the uploaded PDF bytes — drives per-user content caching.
    content_hash: Mapped[str | None] = mapped_column(String, nullable=True)
    status: Mapped[str] = mapped_column(String, nullable=False, default="pending")
    # Free-text sub-step within ``processing`` (starting/loading_pdf/extracting/persisting/...),
    # advanced by the worker and streamed to the UI over SSE. NULL until a worker starts.
    stage: Mapped[str | None] = mapped_column(String, nullable=True)
    # Numeric completion percent (0–100) advanced alongside ``stage`` for a live progress bar.
    progress: Mapped[int | None] = mapped_column(Integer, nullable=True)
    result: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    retry_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    # Earliest time the job may be (re)claimed. NULL = immediately. Set in the future on a
    # retryable failure to implement exponential backoff.
    next_attempt_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    # Job metrics (required on the API envelope from M2).
    token_usage: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    cost_usd: Mapped[float | None] = mapped_column(Float, nullable=True)
    processing_duration_seconds: Mapped[float | None] = mapped_column(Float, nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
