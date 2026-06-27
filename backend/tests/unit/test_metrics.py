"""Unit tests for cost estimation and token-usage accumulation (no DB, no network)."""
from __future__ import annotations

from types import SimpleNamespace

from app.ai.metrics import DEFAULT_PRICING, CostCalculator, UsageAccumulator


def test_cost_for_known_model_matches_pricing():
    calc = CostCalculator()
    # 1M input tokens at the per-1M input rate == exactly the input_per_m figure.
    cost = calc.cost_usd("gpt-5.4-mini", input_tokens=1_000_000, output_tokens=0)
    assert cost == DEFAULT_PRICING["gpt-5.4-mini"].input_per_m


def test_cached_input_is_discounted():
    calc = CostCalculator()
    full = calc.cost_usd("gpt-5.4-mini", input_tokens=1_000_000, output_tokens=0)
    cached = calc.cost_usd(
        "gpt-5.4-mini", input_tokens=1_000_000, output_tokens=0, cached_input_tokens=1_000_000
    )
    assert cached < full


def test_dated_model_suffix_resolves_to_base_pricing():
    calc = CostCalculator()
    assert calc.cost_usd("gpt-5.4-mini-2026-01-01", input_tokens=1_000_000, output_tokens=0) > 0


def test_unknown_model_costs_zero():
    assert CostCalculator().cost_usd("mystery-model", input_tokens=10, output_tokens=10) == 0.0


def _usage(**overrides):
    base = dict(
        input_tokens=0,
        output_tokens=0,
        total_tokens=0,
        requests=0,
        input_tokens_details=None,
        output_tokens_details=None,
    )
    base.update(overrides)
    return SimpleNamespace(**base)


def test_usage_accumulates_across_calls():
    acc = UsageAccumulator()
    acc.add(_usage(input_tokens=10, output_tokens=4, total_tokens=14, requests=1))
    acc.add(_usage(input_tokens=6, output_tokens=2, total_tokens=8, requests=1))
    out = acc.to_token_usage()
    assert out["input"] == 16
    assert out["output"] == 6
    assert out["total"] == 22
    assert acc.num_calls == 2


def test_usage_detail_fields_are_optional():
    acc = UsageAccumulator()
    acc.add(
        _usage(
            input_tokens=5,
            input_tokens_details=SimpleNamespace(cached_tokens=2),
            output_tokens_details=SimpleNamespace(reasoning_tokens=3),
        )
    )
    out = acc.to_token_usage()
    assert out["cached_input"] == 2
    assert out["reasoning"] == 3
