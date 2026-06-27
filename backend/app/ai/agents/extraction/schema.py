"""Structured output type for the extraction agent."""
from __future__ import annotations

from pydantic import BaseModel, Field

from app.models.extraction import BillingRecord, FlaggedRecord


class ExtractionAgentOutput(BaseModel):
    """What the extraction agent returns for one document.

    ``records`` and ``flagged`` map directly onto the job result envelope.
    """

    records: list[BillingRecord] = Field(default_factory=list)
    flagged: list[FlaggedRecord] = Field(default_factory=list)
