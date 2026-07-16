"""
Tests for budget-bounded memory retrieval and its wiring into planning.

These cover the "wire memory retrieval into planning" step: the char-budget
resolution chain, the budget-bounded formatting in WarAgentMemory, and the
orchestrator's _inject_memories prepend behavior.
"""

from types import SimpleNamespace

import pytest

import agent.memory as memory_mod
from agent.memory import (
    MEMORY_CONTEXT_BUDGET_CHARS,
    MEMORY_CONTEXT_MAX_CANDIDATES,
    MEMORY_CONTEXT_MIN_MEMORY_CHARS,
    PLAN_DEDUP_MIN_SIMILARITY,
    WarAgentMemory,
    resolve_memory_budget,
)
from core.orchestrator import Orchestrator, _extract_intent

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


async def test_retrieve_for_context_candidate_ceiling_scales_with_budget():
    """The DB fetch cap is derived from the budget, not a fixed number, so a large
    per-agent budget can pull proportionally more candidates (up to the hard max)."""
    mem = _make_memory()
    seen_top_k: list[int] = []

    async def fake_retrieve(query, top_k, update_access=True):
        seen_top_k.append(top_k)
        return []

    mem.retrieve = fake_retrieve

    # Small budget -> small fetch (budget // MIN_MEMORY_CHARS).
    await mem.retrieve_for_context("q", budget_chars=400)
    assert seen_top_k[-1] == 400 // MEMORY_CONTEXT_MIN_MEMORY_CHARS

    # Large budget -> larger fetch, but capped at the hard max.
    await mem.retrieve_for_context("q", budget_chars=10_000_000)
    assert seen_top_k[-1] == MEMORY_CONTEXT_MAX_CANDIDATES

    # Explicit top_k always wins.
    await mem.retrieve_for_context("q", budget_chars=400, top_k=7)
    assert seen_top_k[-1] == 7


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


# ---------------------------------------------------------------------------
# _extract_intent — pull the rationale line the agent emits
# ---------------------------------------------------------------------------

def test_extract_intent_parses_marker_line():
    resp = "I have issued orders.\nINTENT: hold the north line to screen the capital"
    assert _extract_intent(resp) == "hold the north line to screen the capital"


def test_extract_intent_is_case_insensitive_and_trimmed():
    assert _extract_intent("intent:   push armor east   ") == "push armor east"


def test_extract_intent_falls_back_to_full_response_without_marker():
    assert _extract_intent("Orders issued, no marker.") == "Orders issued, no marker."


def test_extract_intent_empty_returns_empty():
    assert _extract_intent("") == ""


# ---------------------------------------------------------------------------
# store_plan — dedup-aware plan-memory storage
# ---------------------------------------------------------------------------

def _memory_with_dedup_row(similarity_rows):
    """Memory whose dedup SELECT (aliased 'AS similarity') returns the given rows."""
    factory = make_session_factory({"AS similarity": similarity_rows})
    return WarAgentMemory("a1", "pm", 5, factory)


async def test_store_plan_empty_intent_returns_none_without_embedding(monkeypatch):
    called = False

    async def fake_embed(text):
        nonlocal called
        called = True
        return [0.0]

    monkeypatch.setattr(memory_mod.embedding, "embed", fake_embed)
    mem = _memory_with_dedup_row([])
    assert await mem.store_plan("   ") is None
    assert called is False  # short-circuits before embedding


async def test_store_plan_skips_near_duplicate(monkeypatch):
    async def fake_embed(text):
        return [0.1, 0.2, 0.3]

    monkeypatch.setattr(memory_mod.embedding, "embed", fake_embed)
    # Most recent plan is essentially identical.
    mem = _memory_with_dedup_row([{"similarity": PLAN_DEDUP_MIN_SIMILARITY + 0.01}])

    created = []

    async def fake_create(*a, **k):
        created.append((a, k))
        return {"memory_id": 99}

    mem.create_memory = fake_create

    assert await mem.store_plan("hold the north line") is None
    assert created == []  # duplicate -> not stored


async def test_store_plan_stores_when_no_prior_plan(monkeypatch):
    async def fake_embed(text):
        return [0.4, 0.5]

    monkeypatch.setattr(memory_mod.embedding, "embed", fake_embed)
    mem = _memory_with_dedup_row([])  # no prior plan row

    created = []

    async def fake_create(description, memory_type="observation", importance=None, embedding_vector=None):
        created.append(
            {"description": description, "memory_type": memory_type, "embedding_vector": embedding_vector}
        )
        return {"memory_id": 1}

    mem.create_memory = fake_create

    result = await mem.store_plan("  push armor east  ")
    assert result == {"memory_id": 1}
    assert len(created) == 1
    # Trimmed, typed as plan, and reuses the precomputed embedding (no re-embed).
    assert created[0]["description"] == "push armor east"
    assert created[0]["memory_type"] == "plan"
    assert created[0]["embedding_vector"] == [0.4, 0.5]


async def test_store_plan_stores_when_intent_changed(monkeypatch):
    async def fake_embed(text):
        return [0.9, 0.1]

    monkeypatch.setattr(memory_mod.embedding, "embed", fake_embed)
    # Prior plan exists but is dissimilar (below the dedup threshold).
    mem = _memory_with_dedup_row([{"similarity": 0.20}])

    created = []

    async def fake_create(description, memory_type="observation", importance=None, embedding_vector=None):
        created.append(description)
        return {"memory_id": 2}

    mem.create_memory = fake_create

    result = await mem.store_plan("retreat armor to the pass")
    assert result == {"memory_id": 2}
    assert created == ["retreat armor to the pass"]
