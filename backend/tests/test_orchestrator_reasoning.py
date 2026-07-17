"""
Seam 1 — Orchestrator persists agent reasoning (issue #6).

Per ADR 0001 / issue #6 the exact prompt sent to each agent and the raw LLM
response are persisted per agent per tick (moved out of debug.log into the DB),
so god-mode can audit the literal reasoning behind every decision.

Tests drive the Orchestrator's plan-phase agent run with the fake-session-factory
pattern and a stub agent, asserting *what is persisted* (agent_id, tick, prompt,
response), not how a phase runs.
"""

from contextlib import asynccontextmanager

from core.orchestrator import Orchestrator

from .conftest import FakeResult, make_session_factory


def _recording_factory():
    """A session factory whose sessions record every (sql, params) executed."""
    writes: list[tuple[str, dict]] = []

    class RecordingSession:
        async def execute(self, stmt, params=None):
            writes.append((str(stmt), params or {}))
            return FakeResult([])

        async def commit(self):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_):
            pass

    @asynccontextmanager
    async def factory():
        yield RecordingSession()

    return writes, factory


class _StubMemory:
    async def retrieve_for_context(self, query, budget):
        return ""

    async def store_plan(self, intent):
        return None


class _StubAgent:
    """Minimal WarAgent stand-in for driving _run_agent_safe."""

    def __init__(self, agent_id, response):
        self.agent_id = agent_id
        self.role = "pm"
        self.memory_budget_chars = None
        self.last_observation = "enemy massing to the east"
        self.memory = _StubMemory()
        self.last_prompt = None
        self.last_response = None
        self.last_tool_calls = [{"name": "get_strategic_map", "args": {}}]
        self._response = response

    async def run(self, briefing):
        # A real WarAgent records the exact prompt it built; mirror that here.
        self.last_prompt = f"SYSTEM\n\n{briefing}"
        self.last_response = self._response
        return self._response


def _reasoning_writes(writes):
    return [
        params for sql, params in writes
        if "AGENT_REASONING" in sql.upper() and "INSERT" in sql.upper()
    ]


async def test_running_an_agent_persists_its_prompt_and_response_for_the_tick():
    writes, factory = _recording_factory()
    orch = Orchestrator(factory)
    agent = _StubAgent("blue_pm", "INTENT: hold the eastern line")

    await orch._run_agent_safe(agent, "It is tick 7 of the war.", tick=7)

    persisted = _reasoning_writes(writes)
    assert len(persisted) == 1
    row = persisted[0]
    assert row["agent_id"] == "blue_pm"
    assert row["tick"] == 7
    assert "hold the eastern line" in row["response"]
    assert "It is tick 7 of the war." in row["prompt"]


async def test_running_an_agent_persists_the_tool_calls_it_invoked():
    writes, factory = _recording_factory()
    orch = Orchestrator(factory)
    agent = _StubAgent("blue_pm", "INTENT: hold the eastern line")

    await orch._run_agent_safe(agent, "It is tick 7 of the war.", tick=7)

    row = _reasoning_writes(writes)[0]
    assert "get_strategic_map" in row["tool_calls"]


async def test_get_reasoning_returns_the_persisted_tool_calls():
    factory = make_session_factory({
        "FROM agent_reasoning": [
            {"prompt": "p", "response": "r",
             "tool_calls": '[{"name": "issue_directive", "args": {}}]'}
        ]
    })
    orch = Orchestrator(factory)

    result = await orch.get_reasoning("blue_pm", 3)

    assert result["tool_calls"] == [{"name": "issue_directive", "args": {}}]


async def test_get_reasoning_returns_the_persisted_prompt_and_response():
    factory = make_session_factory({
        "FROM agent_reasoning": [
            {"prompt": "the exact prompt", "response": "the raw response"}
        ]
    })
    orch = Orchestrator(factory)

    result = await orch.get_reasoning("blue_pm", 3)

    assert result == {"prompt": "the exact prompt", "response": "the raw response", "tool_calls": []}


async def test_get_reasoning_returns_none_when_absent():
    orch = Orchestrator(make_session_factory({}))

    assert await orch.get_reasoning("blue_pm", 99) is None
