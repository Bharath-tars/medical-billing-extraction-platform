"""API response models for the jobs endpoints.

These mirror the public job envelope produced by ``routes/jobs._envelope`` so the OpenAPI
schema (and any client generated from it) is strongly typed. They are intentionally
**lenient** — optional/nullable wherever a value may be absent — so attaching them as
``response_model`` enriches the schema without ever rejecting a well-formed job payload.

The handlers keep returning plain dicts (dicts-not-ORM at the boundary); FastAPI validates and
serializes them through these models.
"""

from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

JobStatus = Literal["pending", "processing", "completed", "failed", "cancelled"]


class JobBillingRecord(BaseModel):
    """One extracted billing episode (see ``app.models.extraction.BillingRecord``)."""

    treatment_date: Optional[str] = None
    cpt_codes: list[str] = Field(default_factory=list)
    description: Optional[str] = None
    provider: Optional[str] = None
    insurers: list[str] = Field(default_factory=list)
    third_parties: list[str] = Field(default_factory=list)
    total_charges: Optional[float] = None
    ins_paid: Optional[float] = None
    adjustment: Optional[float] = None
    payments: Optional[float] = None
    balance: Optional[float] = None
    page: Optional[str] = None
    confidence: Optional[float] = None


class JobFlaggedRecord(BaseModel):
    """An item flagged for manual review (see ``app.models.extraction.FlaggedRecord``)."""

    fields: list[str]
    reason: str
    row: Optional[int] = None
    page: Optional[str] = None
    severity: Optional[str] = None


class TokenUsage(BaseModel):
    """Token counts for the extraction run. Extra model-specific keys are preserved."""

    model_config = ConfigDict(extra="allow")

    input: Optional[int] = None
    output: Optional[int] = None
    total: Optional[int] = None


class JobModel(BaseModel):
    """The public shape of an extraction job returned by the API."""

    job_id: str
    status: JobStatus
    pdf_filename: str
    pdf_path: str
    records: list[JobBillingRecord]
    flagged: list[JobFlaggedRecord]
    stage: Optional[str] = None
    progress: Optional[int] = None
    created_at: Optional[str] = None
    completed_at: Optional[str] = None
    token_usage: Optional[TokenUsage] = None
    cost_usd: Optional[float] = None
    processing_duration_seconds: Optional[float] = None
    retry_count: Optional[int] = None
    error: Optional[str] = None
