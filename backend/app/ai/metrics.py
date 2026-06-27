"""Token-usage aggregation and cost estimation for agent runs.

``UsageAccumulator`` sums raw OpenAI Agents SDK ``Usage`` objects into the token figures the
job envelope needs. ``CostCalculator`` turns those figures into a USD estimate using a
documented per-model pricing table (Strategy — inject a different table to change pricing).
"""
from __future__ import annotations

from dataclasses import dataclass

from agents import Usage


@dataclass(frozen=True)
class ModelPrice:
    """Pricing for one model, in USD per 1,000,000 tokens."""

    input_per_m: float
    output_per_m: float
    cached_input_per_m: float = 0.0


# Documented pricing assumptions for the gpt-5.4 family (USD per 1M tokens).
# These are estimates for cost reporting; update if official pricing differs.
DEFAULT_PRICING: dict[str, ModelPrice] = {
    "gpt-5.4": ModelPrice(input_per_m=2.50, output_per_m=10.00, cached_input_per_m=0.25),
    "gpt-5.4-mini": ModelPrice(input_per_m=0.50, output_per_m=2.00, cached_input_per_m=0.05),
    "gpt-5.4-nano": ModelPrice(input_per_m=0.10, output_per_m=0.40, cached_input_per_m=0.01),
}


class CostCalculator:
    """Estimates USD spend for a run from token counts."""

    def __init__(self, pricing: dict[str, ModelPrice] | None = None) -> None:
        self._pricing = pricing or DEFAULT_PRICING

    def cost_usd(
        self,
        model: str,
        *,
        input_tokens: int,
        output_tokens: int,
        cached_input_tokens: int = 0,
    ) -> float:
        """Return the estimated cost; 0.0 for an unknown model."""
        price = self._resolve(model)
        if price is None:
            return 0.0
        billable_input = max(0, input_tokens - cached_input_tokens)
        cost = (
            billable_input * price.input_per_m
            + cached_input_tokens * price.cached_input_per_m
            + output_tokens * price.output_per_m
        ) / 1_000_000
        return round(cost, 6)

    def _resolve(self, model: str) -> ModelPrice | None:
        if model in self._pricing:
            return self._pricing[model]
        # Tolerate dated suffixes like "gpt-5.4-mini-2026-01-01".
        for key, price in self._pricing.items():
            if model.startswith(key):
                return price
        return None


class UsageAccumulator:
    """Accumulates SDK ``Usage`` objects into running token totals."""

    def __init__(self) -> None:
        self.input_tokens = 0
        self.output_tokens = 0
        self.total_tokens = 0
        self.reasoning_tokens = 0
        self.cached_input_tokens = 0
        self.num_calls = 0

    def add(self, usage: Usage) -> "UsageAccumulator":
        """Add one ``Usage`` record. Returns self for chaining."""
        self.input_tokens += getattr(usage, "input_tokens", 0) or 0
        self.output_tokens += getattr(usage, "output_tokens", 0) or 0
        self.total_tokens += getattr(usage, "total_tokens", 0) or 0
        self.num_calls += getattr(usage, "requests", 0) or 0

        input_details = getattr(usage, "input_tokens_details", None)
        if input_details is not None:
            self.cached_input_tokens += getattr(input_details, "cached_tokens", 0) or 0
        output_details = getattr(usage, "output_tokens_details", None)
        if output_details is not None:
            self.reasoning_tokens += getattr(output_details, "reasoning_tokens", 0) or 0
        return self

    def to_token_usage(self) -> dict:
        """Return the token-usage dict for the job envelope."""
        return {
            "input": self.input_tokens,
            "output": self.output_tokens,
            "total": self.total_tokens or (self.input_tokens + self.output_tokens),
            "reasoning": self.reasoning_tokens,
            "cached_input": self.cached_input_tokens,
        }
