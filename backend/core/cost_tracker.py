"""
Live cost estimator for the simulation.

Accumulates token usage from the Gemini agent LLM calls and the embedding model,
and converts it to an estimated USD cost using published per-token prices. A
module-level singleton (`cost_tracker`) is updated from `agent.run()` and
`agent/embedding.py`, and surfaced in the game-state so the frontend can show a
live running total.

The tracker is model-aware: it prices tokens using the LLM configured via
`WAR_AGENT_MODEL` (the same env var `agent/agent.py` reads), looked up in
`GEMINI_PRICES_USD_PER_M`. Unknown models fall back to gemini-2.5-flash-lite.

Prices below are the Gemini API paid-tier rates in USD per 1,000,000 tokens,
sourced from https://ai.google.dev/gemini-api/docs/pricing. For tiered models
(different rates above 200k-token prompts) we use the standard <=200k-token
rate — the war briefings are only a few thousand tokens each, well under the
threshold.
"""

import logging
import os
import threading

logger = logging.getLogger(__name__)

# Per-model Gemini text-generation prices, USD per 1,000,000 tokens.
# Each entry is {input, output}; the output price includes "thinking" tokens.
GEMINI_PRICES_USD_PER_M: dict[str, dict[str, float]] = {
    # --- Gemini 2.5 family ---
    "gemini-2.5-pro": {"input": 1.25, "output": 10.00},
    "gemini-2.5-flash": {"input": 0.30, "output": 2.50},
    "gemini-2.5-flash-lite": {"input": 0.10, "output": 0.40},
    # --- Gemini 2.0 family ---
    "gemini-2.0-flash": {"input": 0.10, "output": 0.40},
    "gemini-2.0-flash-lite": {"input": 0.075, "output": 0.30},
    # --- Gemini 3 family ---
    "gemini-3-pro-preview": {"input": 2.00, "output": 12.00},
    "gemini-3-flash": {"input": 0.25, "output": 1.50},
}

# Embedding-model prices, USD per 1,000,000 tokens.
EMBEDDING_PRICES_USD_PER_M: dict[str, float] = {
    "text-embedding-004": 0.025,
    "gemini-embedding-001": 0.15,
}

DEFAULT_LLM_MODEL = "gemini-2.5-flash-lite"
DEFAULT_EMBEDDING_MODEL = "text-embedding-004"

_PER_MILLION = 1_000_000


def resolve_llm_prices(model: str) -> dict[str, float]:
    """Return {input, output} USD/M for a model, defaulting to flash-lite."""
    prices = GEMINI_PRICES_USD_PER_M.get(model)
    if prices is None:
        logger.warning(
            "No price entry for LLM model %r; falling back to %s pricing.",
            model, DEFAULT_LLM_MODEL,
        )
        prices = GEMINI_PRICES_USD_PER_M[DEFAULT_LLM_MODEL]
    return prices


def resolve_embedding_price(model: str) -> float:
    """Return USD/M for an embedding model, defaulting to text-embedding-004."""
    price = EMBEDDING_PRICES_USD_PER_M.get(model)
    if price is None:
        logger.warning(
            "No price entry for embedding model %r; falling back to %s pricing.",
            model, DEFAULT_EMBEDDING_MODEL,
        )
        price = EMBEDDING_PRICES_USD_PER_M[DEFAULT_EMBEDDING_MODEL]
    return price


class CostTracker:
    """Thread-safe cumulative token/cost accumulator, priced per model."""

    def __init__(
        self,
        model: str = DEFAULT_LLM_MODEL,
        embedding_model: str = DEFAULT_EMBEDDING_MODEL,
    ) -> None:
        self._lock = threading.Lock()
        self.model = model
        self.embedding_model = embedding_model
        self._llm_prices = resolve_llm_prices(model)
        self._embedding_price = resolve_embedding_price(embedding_model)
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
            self.input_tokens * self._llm_prices["input"]
            + self.output_tokens * self._llm_prices["output"]
            + self.embedding_tokens * self._embedding_price
        ) / _PER_MILLION
        # Round to sub-cent precision; costs are estimates.
        return round(cost, 6)

    def snapshot(self) -> dict:
        """Immutable view of the current totals for the API/game-state."""
        with self._lock:
            return {
                "model": self.model,
                "embedding_model": self.embedding_model,
                "input_tokens": self.input_tokens,
                "output_tokens": self.output_tokens,
                "embedding_tokens": self.embedding_tokens,
                "total_tokens": self.total_tokens,
                "llm_calls": self.llm_calls,
                "embedding_calls": self.embedding_calls,
                "total_cost_usd": self.total_cost_usd,
            }


# Process-wide singleton shared by the agent, embedding wrapper, and API.
# Priced from the same model env var the agent uses, so the running total on the
# frontend reflects whatever Gemini model is actually driving the simulation.
cost_tracker = CostTracker(
    model=os.getenv("WAR_AGENT_MODEL", DEFAULT_LLM_MODEL),
)
