"""
Tests for battalion commander tools.

Behaviors covered:
  1. _direction maps dx/dy to correct compass point
  2. get_local_map returns "no units" when commander has no assigned units
  3. get_local_map includes own units, own sectors, and one-hop neighbors with
     correct direction and terrain from the sector graph
  4. issue_order rejects invalid action types
  5. issue_order rejects units not under this commander
  6. issue_order rejects moves to disconnected (non-adjacent) sectors
"""

import pytest
import networkx as nx

from agent.tools.battalion import _direction, create_battalion_tools
from tests.conftest import make_session_factory


# ---------------------------------------------------------------------------
# 1. _direction — pure function, no DB
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("dx,dy,expected", [
    (1, 0, "E"),
    (-1, 0, "W"),
    (0, -1, "N"),       # screen coords: dy > 0 = South, dy < 0 = North
    (0, 1, "S"),
    (1, -1, "NE"),
    (1, 1, "SE"),
    (-1, 1, "SW"),
    (-1, -1, "NW"),
    (0, 0, "same location"),
])
def test_direction_compass(dx, dy, expected):
    assert _direction(dx, dy) == expected


# ---------------------------------------------------------------------------
# 2. get_local_map — no units assigned to this commander
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_get_local_map_no_units(blue_sector_graph):
    factory = make_session_factory({"FROM units": []})
    tools = create_battalion_tools(
        agent_id="blue_batt_north",
        faction_id="blue_team",
        clearance_level=2,
        current_tick_fn=lambda: 1,
        session_factory=factory,
        sector_graph=blue_sector_graph,
    )
    get_local_map = next(t for t in tools if t.__name__ == "get_local_map")
    result = await get_local_map()
    assert "no units" in result.lower()


# ---------------------------------------------------------------------------
# 3. get_local_map — returns units, own sectors, and neighbors with direction
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_get_local_map_with_units(blue_sector_graph):
    unit_rows = [
        {
            "unit_id": "armor_1",
            "name": "1st Armor",
            "unit_type": "armor",
            "combat_effectiveness": 80,
            "status": "idle",
            "sector_id": "home",
            "controlling_faction_id": "blue_team",
        }
    ]
    # Neighbor dynamic query returns east and south with no enemy contact
    neighbor_rows = [
        {"sector_id": "east_sector", "controlling_faction_id": "Neutral", "enemy_count": 0},
        {"sector_id": "south_sector", "controlling_faction_id": "red_team", "enemy_count": 2},
    ]
    factory = make_session_factory({
        "FROM units": unit_rows,
        "FROM sectors": neighbor_rows,
    })
    tools = create_battalion_tools(
        agent_id="blue_batt_north",
        faction_id="blue_team",
        clearance_level=2,
        current_tick_fn=lambda: 1,
        session_factory=factory,
        sector_graph=blue_sector_graph,
    )
    get_local_map = next(t for t in tools if t.__name__ == "get_local_map")
    result = await get_local_map()

    # Own unit present
    assert "armor_1" in result
    assert "80" in result          # effectiveness

    # Neighbor directions derived from graph positions
    assert "E" in result           # east_sector is East of home (dx=+1, dy=0)
    assert "S" in result           # south_sector is South of home (dx=0, dy=+1)

    # Enemy count shown for south sector
    assert "2" in result


# ---------------------------------------------------------------------------
# 4. issue_order — rejects invalid action type
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_issue_order_invalid_action(blue_sector_graph):
    factory = make_session_factory({})
    tools = create_battalion_tools(
        agent_id="blue_batt_north",
        faction_id="blue_team",
        clearance_level=2,
        current_tick_fn=lambda: 1,
        session_factory=factory,
        sector_graph=blue_sector_graph,
    )
    issue_order = next(t for t in tools if t.__name__ == "issue_order")
    result = await issue_order("armor_1", "nuke", "east_sector")
    assert "ERROR" in result
    assert "Invalid action_type" in result


# ---------------------------------------------------------------------------
# 5. issue_order — rejects unit not under this commander
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_issue_order_unit_not_under_command(blue_sector_graph):
    # DB returns nothing for this unit+commander combo
    factory = make_session_factory({"FROM units": []})
    tools = create_battalion_tools(
        agent_id="blue_batt_north",
        faction_id="blue_team",
        clearance_level=2,
        current_tick_fn=lambda: 1,
        session_factory=factory,
        sector_graph=blue_sector_graph,
    )
    issue_order = next(t for t in tools if t.__name__ == "issue_order")
    result = await issue_order("enemy_tank", "move", "east_sector")
    assert "ERROR" in result
    assert "not found or not under your command" in result


# ---------------------------------------------------------------------------
# 6. issue_order — rejects move to non-adjacent sector
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_issue_order_disconnected_sector(blue_sector_graph):
    unit_rows = [
        {
            "unit_id": "armor_1",
            "current_sector_id": "home",
            "combat_effectiveness": 80,
            "travel_time_ticks": None,   # no connection to target
        }
    ]
    factory = make_session_factory({"FROM units": unit_rows})
    tools = create_battalion_tools(
        agent_id="blue_batt_north",
        faction_id="blue_team",
        clearance_level=2,
        current_tick_fn=lambda: 1,
        session_factory=factory,
        sector_graph=blue_sector_graph,
    )
    issue_order = next(t for t in tools if t.__name__ == "issue_order")
    result = await issue_order("armor_1", "move", "deep_rear_sector")
    assert "ERROR" in result
    assert "not connected" in result
