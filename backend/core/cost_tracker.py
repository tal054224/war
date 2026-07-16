"""
Live cost estimator for the simulation.

Accumulates token usage from the Gemini agent LLM calls and the embedding model,
and converts it to an estimated USD cost using published per-token prices. A
module-level singleton (`cost_tracker`) is updated from `agent.run()` and
`agent/embedding.py`, and surfaced in the game-state so the frontend can show a
live running total.

Prices are USD per 1,000,000 tokens.
"""

import threading

# gemini-2.5-flash-lite
GEMINI_INPUT_USD_PER_M = 0.10
GEMINI_OUTPUT_USD_PER_M = 0.40
# text-embedding-004
EMBEDDING_USD_PER_M = 0.025

_PER_MILLION = 1_000_000


class CostTracker:
    """Thread-safe cumulative token/cost accumulator."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.reset()

    def reset(self) -> None:
        with getattr(self, "_lock", threading.Lock()):
            self.input_tokens = 0
            self.output_tokens = 0
            self.embedding_tokens = 0
            self.llm_calls = 0
            self.embedding_calls = 0

    def record_llm(self, input_tokens: int, output_tokens: int) -> None:
        """Record one Gemini generate-content call's token usage."""
        with self._lock:
            self.input_tokens += max(0, int(input_tokens or 0))
            self.output_tokens += max(0, int(output_tokens or 0))
            self.llm_calls += 1

    def record_embedding(self, tokens: int) -> None:
        """Record one embedding call's token usage."""
        with self._lock:
            self.embedding_tokens += max(0, int(tokens or 0))
            self.embedding_calls += 1

    @property
    def total_tokens(self) -> int:
        return self.input_tokens + self.output_tokens + self.embedding_tokens

    @property
    def total_cost_usd(self) -> float:
        cost = (
            self.input_tokens * GEMINI_INPUT_USD_PER_M
            + self.output_tokens * GEMINI_OUTPUT_USD_PER_M
            + self.embedding_tokens * EMBEDDING_USD_PER_M
        ) / _PER_MILLION
        # Round to sub-cent precision; costs are estimates.
        return round(cost, 6)

    def snapshot(self) -> dict:
        """Immutable view of the current totals for the API/game-state."""
        with self._lock:
            return {
                "input_tokens": self.input_tokens,
                "output_tokens": self.output_tokens,
                "embedding_tokens": self.embedding_tokens,
                "total_tokens": self.total_tokens,
                "llm_calls": self.llm_calls,
                "embedding_calls": self.embedding_calls,
                "total_cost_usd": self.total_cost_usd,
            }


# Process-wide singleton shared by the agent, embedding wrapper, and API.
cost_tracker = CostTracker()
