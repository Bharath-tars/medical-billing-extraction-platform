from __future__ import annotations

import time

from pydantic import BaseModel, Field

from app.ai.agents.extraction.executor import ExtractionAgentExecutor, ProgressFn
from app.ai.config import EXTRACTION_AGENT_CONFIG
from app.ai.context import RunContext
from app.ai.metrics import CostCalculator, UsageAccumulator
from app.config.settings import get_settings


class OrchestratorResult(BaseModel):
    """Combined extraction output and run metrics for one document."""

    records: list[dict] = Field(default_factory=list)
    flagged: list[dict] = Field(default_factory=list)
    token_usage: dict = Field(default_factory=dict)
    cost_usd: float = 0.0
    processing_duration_seconds: float = 0.0


class ExtractionOrchestrator:
    """Runs the extraction pipeline for one document and aggregates metrics.

    Coordinates stages (currently one: the extraction agent) and owns metric aggregation.
    Add stages by running further executors and attaching their outputs to ``RunContext``.
    Collaborators (executor, cost calculator) are injectable for testing.
    """

    def __init__(self, *, cost_calculator: CostCalculator | None = None) -> None:
        self._cost = cost_calculator or CostCalculator()

    async def run(
        self,
        ctx: RunContext,
        *,
        model: str | None = None,
        progress: ProgressFn | None = None,
    ) -> OrchestratorResult:
        """Run pipeline stages and return combined records, flags, and metrics.

        ``progress`` (when given) receives live (percent, message) updates as the agent runs.
        """
        t_start = time.perf_counter()
        model_name = model or EXTRACTION_AGENT_CONFIG.model

        executor = ExtractionAgentExecutor(
            model=model_name, max_turns=get_settings().EXTRACTION_MAX_TURNS
        )
        output, usage = await executor.run(ctx, progress=progress)

        totals = UsageAccumulator().add(usage)
        cost = self._cost.cost_usd(
            model_name,
            input_tokens=totals.input_tokens,
            output_tokens=totals.output_tokens,
            cached_input_tokens=totals.cached_input_tokens,
        )
        return OrchestratorResult(
            records=[record.model_dump() for record in output.records],
            flagged=[flag.model_dump() for flag in output.flagged],
            token_usage=totals.to_token_usage(),
            cost_usd=cost,
            processing_duration_seconds=round(time.perf_counter() - t_start, 3),
        )

