"""
Regression: head-on swap (meeting engagement) in the resolve phase.

Bug: two opposing units crossing the SAME edge in opposite directions
(A: s1->s2 while B: s2->s1) teleported past each other. Movements were applied
before attacks and combat was only checked for co-located units, so after the
swap each sector held a single faction — both sectors flipped owners with no
battle ever fought. The fix halts the swapping units in their origin sectors and
resolves a mobile meeting engagement instead.
"""

from core.orchestrator import Orchestrator

from .conftest import make_session_factory


def _recording_broadcast():
    messages: list[dict] = []

    async def broadcast(message):
        messages.append(message)

    return messages, broadcast


def _swap_orders():
    # Mirrors the reported blue_south_coast <-> contested_south_coast case:
    # blue attacks INTO contested while red moves INTO blue's coast.
    return [
        {
            "order_id": 26, "agent_id": "blue_batt_south", "unit_id": "blue_armor_2",
            "action_type": "attack", "target_sector_id": "contested_south_coast",
            "unit_name": "Blue 2nd Armored", "unit_type": "armor",
            "combat_effectiveness": 100, "faction_id": "blue_team",
            "current_sector_id": "blue_south_coast",
        },
        {
            "order_id": 27, "agent_id": "red_batt_south", "unit_id": "red_armor_2",
            "action_type": "move", "target_sector_id": "blue_south_coast",
            "unit_name": "Red 2nd Armored", "unit_type": "armor",
            "combat_effectiveness": 100, "faction_id": "red_team",
            "current_sector_id": "contested_south_coast",
        },
    ]


def _swap_units():
    return [
        {"unit_id": "blue_armor_2", "name": "Blue 2nd Armored", "unit_type": "armor",
         "combat_effectiveness": 100, "faction_id": "blue_team"},
        {"unit_id": "red_armor_2", "name": "Red 2nd Armored", "unit_type": "armor",
         "combat_effectiveness": 100, "faction_id": "red_team"},
    ]


async def test_head_on_swap_is_fought_not_teleported():
    messages, broadcast = _recording_broadcast()
    orch = Orchestrator(
        make_session_factory({
            "active_orders": _swap_orders(),
            "unit_id = ANY": _swap_units(),
        }),
        on_broadcast=broadcast,
    )

    results = await orch._phase_resolve(6)

    # A meeting engagement was fought...
    combats = [c for c in results["combats"] if c.get("meeting_engagement")]
    assert len(combats) == 1
    assert {combats[0]["faction_a"], combats[0]["faction_b"]} == {"blue_team", "red_team"}

    # ...and it was broadcast as a combat_result event.
    combat_events = [m for m in messages if m.get("event_type") == "combat_result"]
    assert len(combat_events) == 1

    # Neither unit advanced: no unit_moved events were emitted for the swap.
    assert not [m for m in messages if m.get("event_type") == "unit_moved"]
    assert results["movements"] == []


async def test_non_opposing_pass_through_is_not_a_meeting_engagement():
    # Same-faction units crossing an edge in opposite directions may pass.
    orders = [
        {
            "order_id": 1, "agent_id": "blue_a", "unit_id": "blue_1",
            "action_type": "move", "target_sector_id": "s2",
            "unit_name": "Blue 1", "unit_type": "infantry",
            "combat_effectiveness": 80, "faction_id": "blue_team",
            "current_sector_id": "s1",
        },
        {
            "order_id": 2, "agent_id": "blue_b", "unit_id": "blue_2",
            "action_type": "move", "target_sector_id": "s1",
            "unit_name": "Blue 2", "unit_type": "infantry",
            "combat_effectiveness": 80, "faction_id": "blue_team",
            "current_sector_id": "s2",
        },
    ]
    messages, broadcast = _recording_broadcast()
    orch = Orchestrator(
        make_session_factory({"active_orders": orders}),
        on_broadcast=broadcast,
    )

    results = await orch._phase_resolve(6)

    assert [c for c in results["combats"] if c.get("meeting_engagement")] == []
    # Both friendly units advanced normally.
    moved = [m for m in messages if m.get("event_type") == "unit_moved"]
    assert {m["detail"]["unit_id"] for m in moved} == {"blue_1", "blue_2"}
