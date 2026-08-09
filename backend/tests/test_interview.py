"""Tests for the controlled-interview probe (agent + orchestrator)."""

import pytest

from core.orchestrator import Orchestrator

from .conftest import make_session_factory


# --------------------------------------------------------------------------- #
# WarAgent.interview — read-only guarantees
# --------------------------------------------------------------------------- #

class _FakeEvent:
    def __init__(self, text):
        part = type("P", (), {"text": text, "function_call": None})()
        self.content = type("C", (), {"parts": [part]})()
        self.usage_metadata = None

    def is_final_response(self):
        return True


async def test_interview_returns_text_and_is_read_only(monkeypatch):
    from agent.agent import WarAgent

    agent = WarAgent.__new__(WarAgent)  # bypass __init__ (no DB / ADK)
    agent.agent_id = "blue_pm"
    agent.name = "Blue PM"
    agent.role = "pm"
    agent._system_prompt = "You are the Blue PM."
    agent.last_prompt = "SENTINEL_PROMPT"
    agent.last_response = "SENTINEL_RESPONSE"
    agent.last_tool_calls = ["SENTINEL"]

    retrieve_calls = {}

    class _FakeMemory:
        async def retrieve(self, query, top_k=10, update_access=True):
            retrieve_calls["update_access"] = update_access
            retrieve_calls["query"] = query
            return [{"description": "The north fell last tick."}]

    agent.memory = _FakeMemory()

    built = {}

    class _FakeRunner:
        async def run_async(self, **kwargs):
            for e in [_FakeEvent("I am the Blue PM, defending the north.")]:
                yield e

    class _FakeService:
        async def create_session(self, **kwargs):
            return type("S", (), {"id": "s1"})()

    def _fake_get_runner():
        built["called"] = True
        agent._interview_service = _FakeService()
        return _FakeRunner()

    agent._get_interview_runner = _fake_get_runner

    answer = await agent.interview("Who are you?")

    assert "Blue PM" in answer
    assert retrieve_calls["update_access"] is False          # no recency mutation
    assert agent.last_prompt == "SENTINEL_PROMPT"            # tick-audit fields untouched
    assert agent.last_response == "SENTINEL_RESPONSE"
    assert agent.last_tool_calls == ["SENTINEL"]


def test_interview_runner_is_tool_less():
    """The lazily-built interview agent must have no tools (cannot act)."""
    from agent.agent import WarAgent

    agent = WarAgent.__new__(WarAgent)
    agent.agent_id = "blue_pm"
    agent.name = "Blue PM"
    agent._system_prompt = "You are the Blue PM."

    runner = agent._get_interview_runner()
    assert agent._interview_agent.tools == []
    # cached on second call
    assert agent._get_interview_runner() is runner


# --------------------------------------------------------------------------- #
# Orchestrator.run_interview — persistence + grouping
# --------------------------------------------------------------------------- #

class _StubInterviewAgent:
    def __init__(self, agent_id, role, faction_id):
        self.agent_id = agent_id
        self.role = role
        self.faction_id = faction_id

    async def interview(self, question):
        return f"{self.agent_id} answers: {question}"


async def test_run_interview_inserts_row_per_pair_and_groups():
    # get_interview_batch reads back the rows; simulate the DB round-trip.
    grouped_rows = [
        {"batch_id": "0-abc", "label": "L", "tick": 0, "agent_id": "blue_pm",
         "role": "pm", "faction_id": "blue", "category": "self_knowledge",
         "question_id": "q1", "question": "Who?", "answer": "A1"},
        {"batch_id": "0-abc", "label": "L", "tick": 0, "agent_id": "blue_pm",
         "role": "pm", "faction_id": "blue", "category": "plans",
         "question_id": "q2", "question": "Next?", "answer": "A2"},
    ]
    factory = make_session_factory({"FROM agent_interviews": grouped_rows})
    orch = Orchestrator(factory)
    orch._agents = {"blue_pm": _StubInterviewAgent("blue_pm", "pm", "blue")}

    questions = [
        {"id": "q1", "text": "Who?", "category": "self_knowledge"},
        {"id": "q2", "text": "Next?", "category": "plans"},
    ]
    payload = await orch.run_interview(questions, agent_ids=None, label="L")

    assert payload["batch_id"].startswith("0-")
    assert len(payload["results"]) == 1
    result = payload["results"][0]
    assert result["agent_id"] == "blue_pm"
    assert [a["question_id"] for a in result["answers"]] == ["q1", "q2"]


async def test_run_interview_skips_unknown_agent_ids():
    factory = make_session_factory({"FROM agent_interviews": []})
    orch = Orchestrator(factory)
    orch._agents = {"blue_pm": _StubInterviewAgent("blue_pm", "pm", "blue")}

    # 'ghost' is not loaded -> filtered out; empty read-back -> None payload
    payload = await orch.run_interview(
        [{"id": "q1", "text": "Who?", "category": "c"}],
        agent_ids=["ghost"],
        label=None,
    )
    assert payload is None
