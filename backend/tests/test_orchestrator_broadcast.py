"""
Seam 1 — Orchestrator broadcast output.

Behavior under test: the Orchestrator notifies an injected async broadcast
callback whenever the observable state changes — after every completed tick
(manual advance or auto-loop) and on every status transition
(running / paused / finished). Panels/clients can then be refreshed.

These tests isolate the broadcast seam by stubbing the five phases and win
checks, so they assert *what is broadcast*, not how a phase runs.
"""

import pytest

from core.orchestrator import Orchestrator

from .conftest import make_session_factory


def _stub_phases(orch: Orchestrator, winner: str | None = None) -> None:
    """Replace the heavy phase machinery so advance_tick runs cheaply."""

    async def _noop_phase(tick):
        return {}

    orch._phase_observe = _noop_phase
    orch._phase_plan = _noop_phase
    orch._phase_commit = _noop_phase
    orch._phase_resolve = _noop_phase
    orch._phase_reflect = _noop_phase

    async def _check(tick):
        return winner

    orch._check_win_conditions = _check


def _recording_broadcast():
    messages: list[dict] = []

    async def broadcast(message):
        messages.append(message)

    return messages, broadcast


async def test_advance_tick_broadcasts_tick_completed():
    messages, broadcast = _recording_broadcast()
    orch = Orchestrator(make_session_factory({}), on_broadcast=broadcast)
    _stub_phases(orch)

    await orch.advance_tick()

    assert {"type": "tick_completed", "tick": 1} in messages


async def test_advancing_multiple_ticks_broadcasts_each():
    messages, broadcast = _recording_broadcast()
    orch = Orchestrator(make_session_factory({}), on_broadcast=broadcast)
    _stub_phases(orch)

    await orch.advance_tick()
    await orch.advance_tick()

    ticks = [m["tick"] for m in messages if m["type"] == "tick_completed"]
    assert ticks == [1, 2]


async def test_winning_tick_broadcasts_finished_status():
    messages, broadcast = _recording_broadcast()
    orch = Orchestrator(make_session_factory({}), on_broadcast=broadcast)
    _stub_phases(orch, winner="blue")

    await orch.advance_tick()

    assert {"type": "status_changed", "status": "finished", "winner": "blue"} in messages


async def test_start_auto_advance_broadcasts_running_status():
    messages, broadcast = _recording_broadcast()
    orch = Orchestrator(make_session_factory({}), on_broadcast=broadcast)
    _stub_phases(orch)

    await orch.start_auto_advance(interval_seconds=0)
    try:
        assert {"type": "status_changed", "status": "running"} in messages
    finally:
        await orch.stop()


async def test_stop_broadcasts_paused_status():
    messages, broadcast = _recording_broadcast()
    orch = Orchestrator(make_session_factory({}), on_broadcast=broadcast)
    _stub_phases(orch)

    await orch.start_auto_advance(interval_seconds=0)
    await orch.stop()

    assert {"type": "status_changed", "status": "paused"} in messages


async def test_auto_loop_broadcasts_each_tick_as_it_runs():
    messages, broadcast = _recording_broadcast()
    orch = Orchestrator(make_session_factory({}), on_broadcast=broadcast)

    async def _noop_phase(tick):
        return {}

    orch._phase_observe = _noop_phase
    orch._phase_plan = _noop_phase
    orch._phase_commit = _noop_phase
    orch._phase_resolve = _noop_phase
    orch._phase_reflect = _noop_phase

    # End the war on tick 2 so the loop terminates deterministically.
    async def _check(tick):
        return "blue" if tick >= 2 else None

    orch._check_win_conditions = _check

    await orch.start_auto_advance(interval_seconds=0)
    await orch._task  # let the loop run to its natural (win) end

    ticks = [m["tick"] for m in messages if m["type"] == "tick_completed"]
    assert ticks == [1, 2]


async def test_no_broadcast_callback_is_safe():
    orch = Orchestrator(make_session_factory({}))
    _stub_phases(orch)

    # Should not raise when no callback is injected.
    await orch.advance_tick()


async def test_failed_tick_does_not_consume_tick_number():
    """
    If a tick fails mid-run, the next successful run should reuse that same
    next tick number (no jump/gap in tick numbering).
    """
    orch = Orchestrator(make_session_factory({}))

    calls = {"n": 0}

    async def _observe_then_fail_once(tick):
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("transient observe failure")
        return {}

    async def _noop_phase(tick):
        return {}

    async def _check(_tick):
        return None

    orch._phase_observe = _observe_then_fail_once
    orch._phase_diplomacy = _noop_phase
    orch._phase_plan = _noop_phase
    orch._phase_interrupt = _noop_phase
    orch._phase_commit = _noop_phase
    orch._phase_resolve = _noop_phase
    orch._phase_reflect = _noop_phase
    orch._check_win_conditions = _check

    with pytest.raises(RuntimeError):
        await orch.advance_tick()

    result = await orch.advance_tick()
    assert result["tick"] == 1
    assert orch._current_tick == 1
