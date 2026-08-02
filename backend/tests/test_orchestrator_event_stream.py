"""
Seam 1 — Orchestrator event-level streaming output.

Behavior under test (issue #3): every ``tick_log`` Event is broadcast the moment
it is written, in phase order, wrapped between tick lifecycle messages. This is
the canonical event stream both the live view and the timeline replay consume.

Tests drive the Orchestrator with the fake-session-factory pattern and assert
*what is broadcast* (the ordered event stream), not how a phase runs.
"""

from core.orchestrator import Orchestrator

from .conftest import make_session_factory


def _recording_broadcast():
    messages: list[dict] = []

    async def broadcast(message):
        messages.append(message)

    return messages, broadcast


async def test_log_tick_broadcasts_the_event_as_it_is_written():
    messages, broadcast = _recording_broadcast()
    orch = Orchestrator(make_session_factory({}), on_broadcast=broadcast)

    await orch._log_tick(3, "observe", "blue_pm", "observation_injected", {"x": 1})

    assert {
        "type": "event",
        "tick": 3,
        "phase": "observe",
        "agent_id": "blue_pm",
        "event_type": "observation_injected",
        "detail": {"x": 1},
    } in messages


def _stub_phases_logging_events(orch: Orchestrator) -> None:
    """Each phase logs one Event, so we can assert stream order end-to-end."""

    def _phase(phase_name):
        async def run(tick):
            await orch._log_tick(tick, phase_name, None, f"{phase_name}_event", {})
            return {}
        return run

    orch._phase_observe = _phase("observe")
    orch._phase_diplomacy = _phase("diplomacy")
    orch._phase_plan = _phase("plan")
    orch._phase_commit = _phase("commit")
    orch._phase_resolve = _phase("resolve")
    orch._phase_reflect = _phase("reflect")

    async def _check(tick):
        return None

    orch._check_win_conditions = _check


async def test_advance_tick_streams_events_in_phase_order_within_lifecycle():
    messages, broadcast = _recording_broadcast()
    orch = Orchestrator(make_session_factory({}), on_broadcast=broadcast)
    _stub_phases_logging_events(orch)

    await orch.advance_tick()

    types = [m["type"] for m in messages]
    assert types[0] == "tick_started"
    assert types[-1] == "tick_completed"

    event_phases = [m["phase"] for m in messages if m["type"] == "event"]
    assert event_phases == ["observe", "diplomacy", "plan", "commit", "resolve", "reflect"]


async def test_tick_started_carries_the_tick_number():
    messages, broadcast = _recording_broadcast()
    orch = Orchestrator(make_session_factory({}), on_broadcast=broadcast)
    _stub_phases_logging_events(orch)

    await orch.advance_tick()

    assert {"type": "tick_started", "tick": 1} in messages


async def test_resolve_phase_emits_unit_moved_event_for_each_movement():
    move_order = {
        "order_id": 1,
        "agent_id": "blue_bat",
        "unit_id": "u1",
        "action_type": "move",
        "target_sector_id": "east_sector",
        "unit_name": "1st Battalion",
        "unit_type": "infantry",
        "combat_effectiveness": 80,
        "faction_id": "blue",
        "current_sector_id": "home",
    }
    messages, broadcast = _recording_broadcast()
    orch = Orchestrator(
        make_session_factory({"FROM active_orders": [move_order]}),
        on_broadcast=broadcast,
    )

    await orch._phase_resolve(5)

    moved = [m for m in messages if m.get("event_type") == "unit_moved"]
    assert len(moved) == 1
    assert moved[0]["detail"]["unit_id"] == "u1"
    assert moved[0]["detail"]["from"] == "home"
    assert moved[0]["detail"]["to"] == "east_sector"
    assert moved[0]["phase"] == "resolve"


async def test_failed_write_does_not_broadcast_the_event():
    """An Event only exists once written to tick_log; a failed write must not
    enter the event stream."""
    from contextlib import asynccontextmanager

    class _FailingSession:
        async def execute(self, *_args, **_kwargs):
            raise RuntimeError("db down")

        async def commit(self):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_):
            pass

    @asynccontextmanager
    async def failing_factory():
        yield _FailingSession()

    messages, broadcast = _recording_broadcast()
    orch = Orchestrator(failing_factory, on_broadcast=broadcast)

    await orch._log_tick(1, "observe", None, "observation_injected", {})

    assert not [m for m in messages if m.get("type") == "event"]
