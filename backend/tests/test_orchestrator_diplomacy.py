"""
Seam: Orchestrator diplomacy phase (issue #22).

Tests assert consent gating, turn alternation, round cap, agreement recording,
and event emission. Uses FakeSession + stubbed agent run() — no live LLM calls.

Design:
- `_phase_diplomacy(tick)` queries for talk_accepted messages at the current tick,
  then runs a bounded alternating exchange for each accepted pair.
- Agents are called directly via `agent.run()` with a diplomacy context.
- Agreements are detected by "AGREEMENT:" in a response and stored as events +
  inbox messages for both PMs.
"""

import pytest

from core.orchestrator import Orchestrator

from .conftest import FakeResult, FakeSession, make_session_factory


class _StubPM:
    """Minimal stub for a PM agent in diplomacy tests."""

    def __init__(self, agent_id: str, faction_id: str = "blue_team"):
        self.agent_id = agent_id
        self.role = "pm"
        self.name = agent_id
        self.faction_id = faction_id
        self._responses: list[str] = []
        self.calls: list[str] = []  # contexts passed to run()

        class _FakeMemory:
            async def store_plan(self, intent: str) -> None:
                pass

        self.memory = _FakeMemory()

    def set_responses(self, responses: list[str]) -> None:
        self._responses = list(responses)

    async def run(self, context: str) -> str:
        self.calls.append(context)
        if self._responses:
            return self._responses.pop(0)
        return "OK. Let us continue."


def _recording_broadcast():
    messages: list[dict] = []

    async def broadcast(msg: dict) -> None:
        messages.append(msg)

    return messages, broadcast


# ---------------------------------------------------------------------------
# Consent gating
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_diplomacy_does_not_run_when_no_acceptance():
    """No talk_accepted rows → _phase_diplomacy returns empty, emits no events."""
    messages, broadcast = _recording_broadcast()
    orch = Orchestrator(
        make_session_factory({"talk_accepted": []}),
        on_broadcast=broadcast,
    )
    orch._agents = {
        "blue_pm": _StubPM("blue_pm", "blue_team"),
        "red_pm": _StubPM("red_pm", "red_team"),
    }

    result = await orch._phase_diplomacy(tick=5)

    assert result == {}
    diplomacy_events = [m for m in messages if m.get("event_type", "").startswith("diplomacy")]
    assert diplomacy_events == []


@pytest.mark.asyncio
async def test_diplomacy_requires_acceptance_not_just_request():
    """A pending talk_request without a matching talk_accepted does not start talks."""
    messages, broadcast = _recording_broadcast()
    orch = Orchestrator(
        make_session_factory({
            # talk_request exists but no talk_accepted
            "talk_request": [{"sender_agent_id": "blue_pm", "target_agent_id": "red_pm", "content": "Let us talk."}],
            "talk_accepted": [],
        }),
        on_broadcast=broadcast,
    )
    orch._agents = {
        "blue_pm": _StubPM("blue_pm"),
        "red_pm": _StubPM("red_pm", "red_team"),
    }

    result = await orch._phase_diplomacy(tick=5)

    assert result == {}


# ---------------------------------------------------------------------------
# Bounded conversation
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_diplomacy_runs_exchange_on_acceptance():
    """An accepted talk triggers the bounded exchange; acceptor is called."""
    blue_pm = _StubPM("blue_pm", "blue_team")
    red_pm = _StubPM("red_pm", "red_team")

    orch = Orchestrator(
        make_session_factory({
            "talk_accepted": [
                {"sender_agent_id": "red_pm", "target_agent_id": "blue_pm"}
            ],
            "talk_request": [{"sender_agent_id": "blue_pm", "target_agent_id": "red_pm", "content": "Let us discuss a ceasefire."}],
        })
    )
    orch._agents = {"blue_pm": blue_pm, "red_pm": red_pm}
    orch._max_diplomacy_exchanges = 2

    result = await orch._phase_diplomacy(tick=5)

    assert len(result) == 1
    assert len(red_pm.calls) >= 1  # acceptor always speaks first


@pytest.mark.asyncio
async def test_diplomacy_acceptor_speaks_first():
    """The agent who accepted (red_pm) takes the first turn."""
    call_order: list[str] = []

    blue_pm = _StubPM("blue_pm", "blue_team")
    red_pm = _StubPM("red_pm", "red_team")

    async def blue_run(context: str) -> str:
        call_order.append("blue_pm")
        return "Blue response."

    async def red_run(context: str) -> str:
        call_order.append("red_pm")
        return "Red response."

    blue_pm.run = blue_run
    red_pm.run = red_run

    orch = Orchestrator(
        make_session_factory({
            "talk_accepted": [
                {"sender_agent_id": "red_pm", "target_agent_id": "blue_pm"}
            ],
            "talk_request": [{"sender_agent_id": "blue_pm", "target_agent_id": "red_pm", "content": "Opening."}],
        })
    )
    orch._agents = {"blue_pm": blue_pm, "red_pm": red_pm}
    orch._max_diplomacy_exchanges = 4

    await orch._phase_diplomacy(tick=5)

    assert call_order[0] == "red_pm"
    assert call_order[1] == "blue_pm"
    assert call_order[2] == "red_pm"
    assert call_order[3] == "blue_pm"


@pytest.mark.asyncio
async def test_diplomacy_respects_round_cap():
    """The exchange stops after _max_diplomacy_exchanges calls total."""
    call_count: dict[str, int] = {"n": 0}

    blue_pm = _StubPM("blue_pm", "blue_team")
    red_pm = _StubPM("red_pm", "red_team")

    async def counting_run(context: str) -> str:
        call_count["n"] += 1
        return "Continuing."

    blue_pm.run = counting_run
    red_pm.run = counting_run

    orch = Orchestrator(
        make_session_factory({
            "talk_accepted": [
                {"sender_agent_id": "red_pm", "target_agent_id": "blue_pm"}
            ],
            "talk_request": [{"sender_agent_id": "blue_pm", "target_agent_id": "red_pm", "content": "Opening."}],
        })
    )
    orch._agents = {"blue_pm": blue_pm, "red_pm": red_pm}
    orch._max_diplomacy_exchanges = 3

    await orch._phase_diplomacy(tick=5)

    assert call_count["n"] == 3


# ---------------------------------------------------------------------------
# Agreement detection and recording
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_diplomacy_records_agreement_on_keyword():
    """'AGREEMENT:' in a response triggers a diplomacy_agreement event and stops early."""
    messages, broadcast = _recording_broadcast()
    blue_pm = _StubPM("blue_pm", "blue_team")
    red_pm = _StubPM("red_pm", "red_team")
    red_pm.set_responses(["AGREEMENT: both sides observe a 48h ceasefire."])

    orch = Orchestrator(
        make_session_factory({
            "talk_accepted": [
                {"sender_agent_id": "red_pm", "target_agent_id": "blue_pm"}
            ],
            "talk_request": [{"sender_agent_id": "blue_pm", "target_agent_id": "red_pm", "content": "Propose ceasefire."}],
        }),
        on_broadcast=broadcast,
    )
    orch._agents = {"blue_pm": blue_pm, "red_pm": red_pm}
    orch._max_diplomacy_exchanges = 5

    await orch._phase_diplomacy(tick=5)

    agreement_events = [m for m in messages if m.get("event_type") == "diplomacy_agreement"]
    assert len(agreement_events) == 1
    assert "ceasefire" in agreement_events[0]["detail"]["text"].lower()

    # Session stopped after round 1 — blue never spoke
    assert len(red_pm.calls) == 1
    assert blue_pm.calls == []


@pytest.mark.asyncio
async def test_diplomacy_agreement_includes_both_pm_ids():
    """The diplomacy_agreement event names both participants."""
    messages, broadcast = _recording_broadcast()
    blue_pm = _StubPM("blue_pm", "blue_team")
    red_pm = _StubPM("red_pm", "red_team")
    red_pm.set_responses(["AGREEMENT: prisoner exchange agreed."])

    orch = Orchestrator(
        make_session_factory({
            "talk_accepted": [
                {"sender_agent_id": "red_pm", "target_agent_id": "blue_pm"}
            ],
            "talk_request": [{"sender_agent_id": "blue_pm", "target_agent_id": "red_pm", "content": "Opening."}],
        }),
        on_broadcast=broadcast,
    )
    orch._agents = {"blue_pm": blue_pm, "red_pm": red_pm}
    orch._max_diplomacy_exchanges = 5

    await orch._phase_diplomacy(tick=5)

    ev = next(m for m in messages if m.get("event_type") == "diplomacy_agreement")
    assert ev["detail"]["requester_id"] == "blue_pm"
    assert ev["detail"]["acceptor_id"] == "red_pm"


# ---------------------------------------------------------------------------
# Event emission
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_diplomacy_emits_accepted_event():
    """Acceptance emits a diplomacy_accepted event before the conversation starts."""
    messages, broadcast = _recording_broadcast()
    blue_pm = _StubPM("blue_pm", "blue_team")
    red_pm = _StubPM("red_pm", "red_team")

    orch = Orchestrator(
        make_session_factory({
            "talk_accepted": [
                {"sender_agent_id": "red_pm", "target_agent_id": "blue_pm"}
            ],
            "talk_request": [{"sender_agent_id": "blue_pm", "target_agent_id": "red_pm", "content": "Opening."}],
        }),
        on_broadcast=broadcast,
    )
    orch._agents = {"blue_pm": blue_pm, "red_pm": red_pm}
    orch._max_diplomacy_exchanges = 1

    await orch._phase_diplomacy(tick=5)

    accepted_events = [m for m in messages if m.get("event_type") == "diplomacy_accepted"]
    assert len(accepted_events) == 1
    assert accepted_events[0]["detail"]["acceptor_id"] == "red_pm"
    assert accepted_events[0]["detail"]["requester_id"] == "blue_pm"


@pytest.mark.asyncio
async def test_diplomacy_emits_turn_events():
    """Each conversation round emits a diplomacy_turn event."""
    messages, broadcast = _recording_broadcast()
    blue_pm = _StubPM("blue_pm", "blue_team")
    red_pm = _StubPM("red_pm", "red_team")

    orch = Orchestrator(
        make_session_factory({
            "talk_accepted": [
                {"sender_agent_id": "red_pm", "target_agent_id": "blue_pm"}
            ],
            "talk_request": [{"sender_agent_id": "blue_pm", "target_agent_id": "red_pm", "content": "Opening."}],
        }),
        on_broadcast=broadcast,
    )
    orch._agents = {"blue_pm": blue_pm, "red_pm": red_pm}
    orch._max_diplomacy_exchanges = 4

    await orch._phase_diplomacy(tick=5)

    turn_events = [m for m in messages if m.get("event_type") == "diplomacy_turn"]
    assert len(turn_events) == 4


@pytest.mark.asyncio
async def test_diplomacy_emits_session_complete_event():
    """A diplomacy_session_complete event is emitted after the conversation ends."""
    messages, broadcast = _recording_broadcast()
    blue_pm = _StubPM("blue_pm", "blue_team")
    red_pm = _StubPM("red_pm", "red_team")

    orch = Orchestrator(
        make_session_factory({
            "talk_accepted": [
                {"sender_agent_id": "red_pm", "target_agent_id": "blue_pm"}
            ],
            "talk_request": [{"sender_agent_id": "blue_pm", "target_agent_id": "red_pm", "content": "Opening."}],
        }),
        on_broadcast=broadcast,
    )
    orch._agents = {"blue_pm": blue_pm, "red_pm": red_pm}
    orch._max_diplomacy_exchanges = 2

    await orch._phase_diplomacy(tick=5)

    complete_events = [m for m in messages if m.get("event_type") == "diplomacy_session_complete"]
    assert len(complete_events) == 1
    ev = complete_events[0]
    assert ev["detail"]["requester_id"] == "blue_pm"
    assert ev["detail"]["acceptor_id"] == "red_pm"


# ---------------------------------------------------------------------------
# Signal emission (talk_requested / talk_declined appear in event stream)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_diplomacy_emits_talk_requested_event():
    """A talk_request posted this tick triggers a talk_requested event."""
    messages, broadcast = _recording_broadcast()
    blue_pm = _StubPM("blue_pm", "blue_team")
    red_pm = _StubPM("red_pm", "red_team")

    orch = Orchestrator(
        make_session_factory({
            "talk_request": [
                {
                    "sender_agent_id": "blue_pm",
                    "target_agent_id": "red_pm",
                    "content": "Let us negotiate.",
                }
            ],
            # No accepted talks — just the request signal
            "talk_accepted": [],
            "talk_declined": [],
        }),
        on_broadcast=broadcast,
    )
    orch._agents = {"blue_pm": blue_pm, "red_pm": red_pm}

    await orch._emit_diplomacy_signals(tick=3)

    requested_events = [m for m in messages if m.get("event_type") == "talk_requested"]
    assert len(requested_events) == 1
    ev = requested_events[0]
    assert ev["detail"]["requester_id"] == "blue_pm"
    assert ev["detail"]["target_id"] == "red_pm"


@pytest.mark.asyncio
async def test_diplomacy_emits_talk_declined_event():
    """A talk_declined posted this tick triggers a talk_declined event."""
    messages, broadcast = _recording_broadcast()
    blue_pm = _StubPM("blue_pm", "blue_team")
    red_pm = _StubPM("red_pm", "red_team")

    orch = Orchestrator(
        make_session_factory({
            "talk_request": [],
            "talk_declined": [
                {"sender_agent_id": "red_pm", "target_agent_id": "blue_pm"}
            ],
            "talk_accepted": [],
        }),
        on_broadcast=broadcast,
    )
    orch._agents = {"blue_pm": blue_pm, "red_pm": red_pm}

    await orch._emit_diplomacy_signals(tick=4)

    declined_events = [m for m in messages if m.get("event_type") == "talk_declined"]
    assert len(declined_events) == 1
    ev = declined_events[0]
    assert ev["detail"]["decliner_id"] == "red_pm"
    assert ev["detail"]["requester_id"] == "blue_pm"


@pytest.mark.asyncio
async def test_diplomacy_stores_plan_memory_for_declined_talks():
    """Declined talks store plan memories on both the decliner and the requester."""
    stored: dict[str, list[str]] = {"blue_pm": [], "red_pm": []}

    blue_pm = _StubPM("blue_pm", "blue_team")
    red_pm = _StubPM("red_pm", "red_team")

    class _TrackingMemory:
        def __init__(self, aid):
            self._aid = aid

        async def store_plan(self, text: str) -> None:
            stored[self._aid].append(text)

    blue_pm.memory = _TrackingMemory("blue_pm")
    red_pm.memory = _TrackingMemory("red_pm")

    orch = Orchestrator(
        make_session_factory({
            "talk_request": [],
            "talk_declined": [
                {"sender_agent_id": "red_pm", "target_agent_id": "blue_pm"}
            ],
            "talk_accepted": [],
        })
    )
    orch._agents = {"blue_pm": blue_pm, "red_pm": red_pm}

    await orch._emit_diplomacy_signals(tick=4)

    assert any("declined" in m.lower() for m in stored["red_pm"])
    assert any("declined" in m.lower() for m in stored["blue_pm"])
