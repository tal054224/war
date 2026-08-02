"""
Orchestrator interrupt-phase seam tests (issue #23).

Tests the bounded interrupt rerun sub-phase that runs after _phase_plan and
before _phase_commit. Driven with a FakeSession returning canned urgent rows
and stubbed agents — no live LLM calls.

Acceptance criteria verified here:
- Recipient with one urgent same-tick message → rerun called exactly once
- Recipient with two urgent same-tick messages → still exactly one rerun
- No urgent same-tick messages → no rerun, no interrupt_* events
- Self-sent urgent message (sender == target) → no rerun
- interrupt_triggered and agent_reran events are logged
"""

import pytest

from core.orchestrator import Orchestrator

from .conftest import make_session_factory


class _FakeMemory:
    async def retrieve_for_context(self, query: str, budget: int) -> str:
        return ""

    async def store_plan(self, text: str) -> None:
        pass


class _StubAgent:
    def __init__(self, agent_id: str, role: str = "general", faction_id: str = "blue_team"):
        self.agent_id = agent_id
        self.role = role
        self.faction_id = faction_id
        self.name = agent_id
        self.clearance_level = 3
        self.last_observation = None
        self.last_prompt = None
        self.memory_budget_chars = 2000
        self.memory = _FakeMemory()

        self._run_count = 0
        self._last_briefing: str | None = None

    async def run(self, briefing: str) -> str:
        self._run_count += 1
        self._last_briefing = briefing
        return f"interrupt response from {self.agent_id}"


def _make_urgent_rows(sender_id: str, target_id: str, tick: int, count: int = 1) -> list[dict]:
    """Build canned intelligence_reports rows for urgent same-tick messages."""
    rows = []
    for i in range(count):
        rows.append({
            "report_id": 100 + i,
            "tick_published": tick,
            "sender_agent_id": sender_id,
            "target_agent_id": target_id,
            "is_priority": True,
            "classification_level": 3,
            "content": f"URGENT intel #{i}: enemy massing at northern front",
            "topic": "urgent_intel",
        })
    return rows


# ---------------------------------------------------------------------------
# Helper: build an Orchestrator with stubbed _run_agent_safe + _persist_reasoning
# ---------------------------------------------------------------------------

def _make_orch(session_factory, agents: dict) -> Orchestrator:
    orch = Orchestrator(session_factory)
    orch._agents = agents

    logged_events: list[dict] = []

    async def fake_log_tick(tick, phase, agent_id, event_type, detail):
        logged_events.append({
            "tick": tick,
            "phase": phase,
            "agent_id": agent_id,
            "event_type": event_type,
            "detail": detail,
        })

    async def fake_persist_reasoning(tick, agent_id, prompt, response, tool_calls=None):
        pass

    orch._log_tick = fake_log_tick
    orch._persist_reasoning = fake_persist_reasoning
    orch._logged_events = logged_events
    return orch


# ---------------------------------------------------------------------------
# No urgent messages → no-op
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_phase_interrupt_no_urgent_messages_is_noop():
    """With no urgent same-tick messages, _phase_interrupt returns {} and emits no events."""
    factory = make_session_factory({"FROM intelligence_reports": []})
    agent = _StubAgent("blue_general")
    orch = _make_orch(factory, {"blue_general": agent})

    result = await orch._phase_interrupt(5)

    assert result == {}
    assert agent._run_count == 0
    interrupt_events = [e for e in orch._logged_events if "interrupt" in e.get("event_type", "")]
    assert interrupt_events == []


# ---------------------------------------------------------------------------
# One urgent message to a loaded agent → exactly one rerun
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_phase_interrupt_one_urgent_message_triggers_one_rerun():
    """One priority same-tick message to a loaded agent causes exactly one rerun."""
    tick = 3
    urgent_rows = _make_urgent_rows("blue_intel_officer", "blue_general", tick, count=1)

    # Add extra non-urgent and non-same-tick rows that should be ignored
    all_rows = urgent_rows + [
        {
            "report_id": 200,
            "tick_published": tick,
            "sender_agent_id": "blue_intel_officer",
            "target_agent_id": "blue_general",
            "is_priority": False,
            "classification_level": 3,
            "content": "Normal report",
            "topic": "sitrep",
        }
    ]

    factory = make_session_factory({"FROM intelligence_reports": all_rows})
    agent = _StubAgent("blue_general")
    orch = _make_orch(factory, {"blue_general": agent})

    result = await orch._phase_interrupt(tick)

    assert "blue_general" in result
    assert agent._run_count == 1
    # Briefing must contain the urgent banner
    assert "[URGENT INTERRUPT]" in agent._last_briefing
    assert "URGENT intel #0" in agent._last_briefing


# ---------------------------------------------------------------------------
# Two urgent messages to same recipient → still exactly one rerun
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_phase_interrupt_two_urgent_messages_same_recipient_one_rerun():
    """Two priority messages to the same recipient produce only one interrupt rerun."""
    tick = 4
    urgent_rows = _make_urgent_rows("blue_intel_officer", "blue_batt_north", tick, count=2)

    factory = make_session_factory({"FROM intelligence_reports": urgent_rows})
    agent = _StubAgent("blue_batt_north", role="battalion_cmdr")
    orch = _make_orch(factory, {"blue_batt_north": agent})

    result = await orch._phase_interrupt(tick)

    assert "blue_batt_north" in result
    assert agent._run_count == 1


# ---------------------------------------------------------------------------
# Self-sent urgent message (sender == target) → no rerun
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_phase_interrupt_self_sent_urgent_message_no_rerun():
    """An agent sending a priority message to itself must not trigger a rerun."""
    tick = 5
    self_rows = [
        {
            "report_id": 300,
            "tick_published": tick,
            "sender_agent_id": "blue_pm",
            "target_agent_id": "blue_pm",
            "is_priority": True,
            "classification_level": 3,
            "content": "Self reminder",
            "topic": "note",
        }
    ]
    factory = make_session_factory({"FROM intelligence_reports": self_rows})
    agent = _StubAgent("blue_pm", role="pm")
    orch = _make_orch(factory, {"blue_pm": agent})

    result = await orch._phase_interrupt(tick)

    assert result == {}
    assert agent._run_count == 0


# ---------------------------------------------------------------------------
# Urgent message to an agent not in self._agents → no rerun (agent not loaded)
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_phase_interrupt_target_not_loaded_no_rerun():
    """If target_agent_id is not among loaded agents, no rerun is triggered."""
    tick = 6
    urgent_rows = _make_urgent_rows("blue_intel_officer", "unloaded_agent", tick, count=1)

    factory = make_session_factory({"FROM intelligence_reports": urgent_rows})
    agent = _StubAgent("blue_intel_officer")
    orch = _make_orch(factory, {"blue_intel_officer": agent})

    result = await orch._phase_interrupt(tick)

    assert result == {}
    assert agent._run_count == 0


# ---------------------------------------------------------------------------
# interrupt_triggered and agent_reran events are emitted
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_phase_interrupt_emits_interrupt_triggered_and_agent_reran_events():
    """_phase_interrupt emits interrupt_triggered once and agent_reran per rerun."""
    tick = 7
    urgent_rows = _make_urgent_rows("blue_intel_officer", "blue_general", tick, count=1)

    factory = make_session_factory({"FROM intelligence_reports": urgent_rows})
    agent = _StubAgent("blue_general")
    orch = _make_orch(factory, {"blue_general": agent})

    await orch._phase_interrupt(tick)

    event_types = [e["event_type"] for e in orch._logged_events]
    assert "interrupt_triggered" in event_types
    assert "agent_reran" in event_types

    triggered = next(e for e in orch._logged_events if e["event_type"] == "interrupt_triggered")
    assert triggered["phase"] == "interrupt"
    assert "blue_general" in triggered["detail"]["recipient_agent_ids"]
    assert triggered["detail"]["urgent_message_count"] >= 1

    reran = next(e for e in orch._logged_events if e["event_type"] == "agent_reran")
    assert reran["phase"] == "interrupt"
    assert reran["agent_id"] == "blue_general"


# ---------------------------------------------------------------------------
# Multiple recipients each get exactly one rerun (concurrent gather)
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_phase_interrupt_multiple_recipients_each_rerun_once():
    """With urgent messages to two different agents, each is rerun exactly once."""
    tick = 8
    urgent_rows = [
        *_make_urgent_rows("blue_intel_officer", "blue_general", tick, count=1),
        *_make_urgent_rows("blue_intel_officer", "blue_pm", tick, count=1),
    ]

    factory = make_session_factory({"FROM intelligence_reports": urgent_rows})
    general = _StubAgent("blue_general")
    pm = _StubAgent("blue_pm", role="pm")
    orch = _make_orch(factory, {"blue_general": general, "blue_pm": pm})

    result = await orch._phase_interrupt(tick)

    assert "blue_general" in result
    assert "blue_pm" in result
    assert general._run_count == 1
    assert pm._run_count == 1
