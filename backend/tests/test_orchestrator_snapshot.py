"""
Seam 1 — Orchestrator per-tick world snapshot output (issue #4).

Per ADR 0001 the world is given a history via per-tick snapshots (not full
event-sourcing). Advancing a tick must produce a retrievable snapshot capturing
the full world (units, sector control, factions, active orders) as of that tick.

Tests drive the Orchestrator with the fake-session-factory pattern and assert
*what the snapshot contains* and *that a snapshot is produced/broadcast*, not how
a phase runs.
"""

from core.orchestrator import Orchestrator

from .conftest import make_session_factory


def _recording_broadcast():
    messages: list[dict] = []

    async def broadcast(message):
        messages.append(message)

    return messages, broadcast


def _world_rows():
    return {
        "FROM units": [
            {
                "unit_id": "u1",
                "name": "1st Battalion",
                "faction_id": "blue",
                "current_sector_id": "home",
                "commander_agent_id": "blue_bat",
                "unit_type": "infantry",
                "combat_effectiveness": 80,
                "status": "idle",
            }
        ],
        "FROM sectors": [
            {
                "sector_id": "home",
                "name": "Home Base",
                "terrain_type": "urban",
                "strategic_value": 5,
                "controlling_faction_id": "blue",
                "pos_x": 1,
                "pos_y": 1,
                "is_capital": True,
            }
        ],
        "FROM factions": [
            {
                "faction_id": "blue",
                "name": "Blue",
                "ideology": "order",
                "national_morale": 90,
                "resource_points": 800,
            }
        ],
        "FROM active_orders": [
            {
                "order_id": 1,
                "tick_issued": 2,
                "agent_id": "blue_bat",
                "unit_id": "u1",
                "action_type": "move",
                "target_sector_id": "east_sector",
                "ticks_remaining": 1,
                "status": "pending",
            }
        ],
    }


async def test_build_world_snapshot_captures_units_sectors_factions_orders():
    orch = Orchestrator(make_session_factory(_world_rows()))

    snap = await orch._build_world_snapshot(4)

    assert snap["tick"] == 4
    assert snap["units"][0]["unit_id"] == "u1"
    assert snap["units"][0]["current_sector_id"] == "home"
    assert snap["sectors"][0]["controlling_faction_id"] == "blue"
    assert snap["factions"][0]["national_morale"] == 90
    assert snap["orders"][0]["order_id"] == 1
    assert snap["orders"][0]["ticks_remaining"] == 1


def _stub_phases(orch: Orchestrator) -> None:
    """Neutralize phases and win check so we can drive advance_tick in isolation."""

    async def _noop_phase(tick):
        return {}

    orch._phase_observe = _noop_phase
    orch._phase_plan = _noop_phase
    orch._phase_commit = _noop_phase
    orch._phase_resolve = _noop_phase
    orch._phase_reflect = _noop_phase

    async def _no_winner(tick):
        return None

    orch._check_win_conditions = _no_winner


async def test_advance_tick_broadcasts_a_snapshot_for_the_tick():
    messages, broadcast = _recording_broadcast()
    orch = Orchestrator(make_session_factory(_world_rows()), on_broadcast=broadcast)
    _stub_phases(orch)

    await orch.advance_tick()

    snapshots = [m for m in messages if m.get("type") == "snapshot"]
    assert len(snapshots) == 1
    assert snapshots[0]["tick"] == 1
    assert snapshots[0]["world"]["units"][0]["unit_id"] == "u1"


async def test_advance_tick_snapshot_comes_after_the_tick_events():
    """The snapshot captures the resolved world, so it is broadcast after the
    tick's events and before tick_completed."""
    messages, broadcast = _recording_broadcast()
    orch = Orchestrator(make_session_factory(_world_rows()), on_broadcast=broadcast)
    _stub_phases(orch)

    await orch.advance_tick()

    types = [m["type"] for m in messages]
    assert types.index("snapshot") < types.index("tick_completed")
    assert types.index("tick_started") < types.index("snapshot")


async def test_failed_snapshot_write_is_not_broadcast():
    """A snapshot only exists once persisted; a failed write must not be
    broadcast as authoritative."""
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

    await orch._write_snapshot(1)

    assert not [m for m in messages if m.get("type") == "snapshot"]
