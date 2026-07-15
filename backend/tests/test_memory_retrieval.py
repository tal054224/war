"""
Tests for budget-bounded memory retrieval and its wiring into planning.

These cover the "wire memory retrieval into planning" step: the char-budget
resolution chain, the budget-bounded formatting in WarAgentMemory, and the
orchestrator's _inject_memories prepend behavior.
"""

from types import SimpleNamespace

import pytest

from agent.memory import (
    MEMORY_CONTEXT_BUDGET_CHARS,
    WarAgentMemory,
    resolve_memory_budget,
)
from core.orchestrator import Orchestrator

from .conftest import make_session_factory


def _make_memory() -> WarAgentMemory:
    return WarAgentMemory(
        agent_id="a1",
        agent_role="battalion_cmdr",
        current_tick=5,
        session_factory=make_session_factory({}),
    )


# ---------------------------------------------------------------------------
# resolve_memory_budget — the resolution chain
# ---------------------------------------------------------------------------

def test_resolve_budget_uses_per_agent_value():
    assert resolve_memory_budget(1234) == 1234


def test_resolve_budget_falls_back_to_default_when_none():
    assert resolve_memory_budget(None) == MEMORY_CONTEXT_BUDGET_CHARS


def test_resolve_budget_falls_back_when_nonpositive():
    assert resolve_memory_budget(0) == MEMORY_CONTEXT_BUDGET_CHARS
    assert resolve_memory_budget(-5) == MEMORY_CONTEXT_BUDGET_CHARS


# ---------------------------------------------------------------------------
# retrieve_for_context — budget-bounded formatting
# ---------------------------------------------------------------------------

async def test_retrieve_for_context_empty_returns_empty_string():
    mem = _make_memory()

    async def fake_retrieve(query, top_k, update_access=True):
        return []

    mem.retrieve = fake_retrieve
    result = await mem.retrieve_for_context("query", budget_chars=4000)
    assert result == ""


async def test_retrieve_for_context_honors_budget_and_marks_only_used():
    mem = _make_memory()
    candidates = [
        {"memory_id": i, "type": "plan", "tick_created": i, "description": "X" * 100}
        for i in range(10)
    ]
    marked: list[int] = []

    async def fake_retrieve(query, top_k, update_access=True):
        # budget-bounded retrieval must not mutate access on the full candidate set
        assert update_access is False
        return candidates

    async def fake_mark(ids):
        marked.extend(ids)

    mem.retrieve = fake_retrieve
    mem._mark_accessed = fake_mark

    result = await mem.retrieve_for_context("query", budget_chars=300)

    # Never exceeds the budget.
    assert len(result) <= 300
    # Only the memories that fit are marked accessed (not the dropped ones).
    assert 0 < len(marked) < len(candidates)
    # The included memories are exactly the top-ranked prefix.
    assert marked == list(range(len(marked)))
    assert "RELEVANT MEMORIES" in result


async def test_retrieve_for_context_includes_all_when_budget_large():
    mem = _make_memory()
    candidates = [
        {"memory_id": i, "type": "reflection", "tick_created": i, "description": "short"}
        for i in range(3)
    ]
    marked: list[int] = []

    async def fake_retrieve(query, top_k, update_access=True):
        return candidates

    async def fake_mark(ids):
        marked.extend(ids)

    mem.retrieve = fake_retrieve
    mem._mark_accessed = fake_mark

    result = await mem.retrieve_for_context("query", budget_chars=100_000)
    assert marked == [0, 1, 2]
    for i in range(3):
        assert f"(tick {i})" in result


async def test_retrieve_for_context_always_includes_at_least_one():
    """Even if the top memory alone exceeds the budget, include it (never empty block)."""
    mem = _make_memory()
    candidates = [
        {"memory_id": 1, "type": "plan", "tick_created": 1, "description": "Y" * 500},
    ]
    marked: list[int] = []

    async def fake_retrieve(query, top_k, update_access=True):
        return candidates

    async def fake_mark(ids):
        marked.extend(ids)

    mem.retrieve = fake_retrieve
    mem._mark_accessed = fake_mark

    result = await mem.retrieve_for_context("query", budget_chars=10)
    assert marked == [1]
    assert "Y" * 500 in result


# ---------------------------------------------------------------------------
# Orchestrator._inject_memories — wiring
# ---------------------------------------------------------------------------

def _fake_agent(block: str, last_observation, budget=None):
    async def retrieve_for_context(query, budget_chars):
        # record what query was used so the test can assert on it
        retrieve_for_context.last_query = query
        retrieve_for_context.last_budget = budget_chars
        return block

    retrieve_for_context.last_query = None
    retrieve_for_context.last_budget = None
    return SimpleNamespace(
        last_observation=last_observation,
        memory_budget_chars=budget,
        memory=SimpleNamespace(retrieve_for_context=retrieve_for_context),
    )


async def test_inject_memories_prepends_block_using_observation_as_query():
    orch = Orchestrator(make_session_factory({}))
    agent = _fake_agent("MEMBLOCK", last_observation="OBS TEXT", budget=1234)

    result = await orch._inject_memories(agent, "CONTEXT TEXT")

    assert result == "MEMBLOCK\n\nCONTEXT TEXT"
    assert agent.memory.retrieve_for_context.last_query == "OBS TEXT"
    assert agent.memory.retrieve_for_context.last_budget == 1234


async def test_inject_memories_falls_back_to_context_query_and_default_budget():
    orch = Orchestrator(make_session_factory({}))
    agent = _fake_agent("MEMBLOCK", last_observation=None, budget=None)

    result = await orch._inject_memories(agent, "CONTEXT TEXT")

    assert result == "MEMBLOCK\n\nCONTEXT TEXT"
    # No observation yet -> query falls back to the context.
    assert agent.memory.retrieve_for_context.last_query == "CONTEXT TEXT"
    # No per-agent budget -> resolved default.
    assert agent.memory.retrieve_for_context.last_budget == MEMORY_CONTEXT_BUDGET_CHARS


async def test_inject_memories_returns_context_unchanged_when_no_memories():
    orch = Orchestrator(make_session_factory({}))
    agent = _fake_agent("", last_observation="OBS", budget=None)

    result = await orch._inject_memories(agent, "CONTEXT TEXT")
    assert result == "CONTEXT TEXT"
