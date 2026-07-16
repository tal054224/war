"""
Tests for the live cost estimator.

Pricing (USD per 1,000,000 tokens):
  - gemini-2.5-flash-lite: input $0.10, output $0.40
  - text-embedding-004:    $0.025
"""

from core.cost_tracker import CostTracker


def test_records_llm_input_and_output_cost():
    tracker = CostTracker()
    tracker.record_llm(input_tokens=1_000_000, output_tokens=1_000_000)

    snap = tracker.snapshot()
    assert snap["input_tokens"] == 1_000_000
    assert snap["output_tokens"] == 1_000_000
    assert snap["total_tokens"] == 2_000_000
    # 1M input * $0.10/M + 1M output * $0.40/M = $0.50
    assert snap["total_cost_usd"] == 0.50


def test_records_embedding_cost():
    tracker = CostTracker()
    tracker.record_embedding(tokens=1_000_000)

    snap = tracker.snapshot()
    assert snap["embedding_tokens"] == 1_000_000
    assert snap["total_tokens"] == 1_000_000
    assert snap["total_cost_usd"] == 0.025


def test_accumulates_across_calls():
    tracker = CostTracker()
    tracker.record_llm(input_tokens=500_000, output_tokens=100_000)
    tracker.record_llm(input_tokens=500_000, output_tokens=100_000)
    tracker.record_embedding(tokens=2_000_000)

    snap = tracker.snapshot()
    assert snap["input_tokens"] == 1_000_000
    assert snap["output_tokens"] == 200_000
    assert snap["embedding_tokens"] == 2_000_000
    assert snap["total_tokens"] == 3_200_000
    assert snap["llm_calls"] == 2
    assert snap["embedding_calls"] == 1
    # 0.10 + 0.08 + 0.05 = 0.23
    assert snap["total_cost_usd"] == 0.23


def test_reset_clears_all_totals():
    tracker = CostTracker()
    tracker.record_llm(input_tokens=1_000_000, output_tokens=1_000_000)
    tracker.reset()

    snap = tracker.snapshot()
    assert snap["total_tokens"] == 0
    assert snap["total_cost_usd"] == 0.0
