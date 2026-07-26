import pytest

from agent.agent import WarAgent
from tests.conftest import make_session_factory


def test_war_agent_accepts_intel_officer_role(monkeypatch):
    class _StubMemory:
        def __init__(self, **_kwargs):
            pass

    class _StubAgent:
        def __init__(self, **_kwargs):
            pass

    class _StubSessionService:
        pass

    class _StubRunner:
        def __init__(self, **_kwargs):
            pass

    monkeypatch.setattr("agent.agent.WarAgentMemory", _StubMemory)
    monkeypatch.setattr("agent.agent.Agent", _StubAgent)
    monkeypatch.setattr("agent.agent.InMemorySessionService", _StubSessionService)
    monkeypatch.setattr("agent.agent.Runner", _StubRunner)

    agent = WarAgent(
        agent_id="blue_intel_officer",
        name="Blue Intel",
        role="intel_officer",
        faction_id="blue_team",
        clearance_level=4,
        current_tick=0,
        session_factory=make_session_factory({}),
    )
    assert agent.role == "intel_officer"


def test_war_agent_rejects_unknown_role(monkeypatch):
    class _StubMemory:
        def __init__(self, **_kwargs):
            pass

    class _StubAgent:
        def __init__(self, **_kwargs):
            pass

    class _StubSessionService:
        pass

    class _StubRunner:
        def __init__(self, **_kwargs):
            pass

    monkeypatch.setattr("agent.agent.WarAgentMemory", _StubMemory)
    monkeypatch.setattr("agent.agent.Agent", _StubAgent)
    monkeypatch.setattr("agent.agent.InMemorySessionService", _StubSessionService)
    monkeypatch.setattr("agent.agent.Runner", _StubRunner)

    with pytest.raises(ValueError, match="Unsupported role"):
        WarAgent(
            agent_id="blue_unknown",
            name="Blue Unknown",
            role="unknown_role",
            faction_id="blue_team",
            clearance_level=4,
            current_tick=0,
            session_factory=make_session_factory({}),
        )
