"""
Tests for general tools.

Behaviors covered:
  7. assign_objective rejects a battalion commander not subordinate to this general
  8. assign_objective succeeds for a valid subordinate
"""

import pytest

from agent.tools.general import create_general_tools
from tests.conftest import make_session_factory


# ---------------------------------------------------------------------------
# 7. assign_objective — rejects battalion cmdr from another general
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_assign_objective_rejects_non_subordinate():
    # DB returns nothing — this battalion cmdr has a different superior_agent_id
    factory = make_session_factory({"FROM agents": []})
    tools = create_general_tools(
        agent_id="blue_general",
        faction_id="blue_team",
        clearance_level=3,
        current_tick_fn=lambda: 1,
        session_factory=factory,
    )
    assign_objective = next(t for t in tools if t.__name__ == "assign_objective")
    result = await assign_objective("red_batt_north", "push north")
    assert "ERROR" in result
    assert "not one of your battalion commanders" in result


# ---------------------------------------------------------------------------
# 8. assign_objective — succeeds for valid subordinate
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_assign_objective_valid_subordinate():
    subordinate_rows = [{"agent_id": "blue_batt_north"}]
    factory = make_session_factory({"FROM agents": subordinate_rows})
    tools = create_general_tools(
        agent_id="blue_general",
        faction_id="blue_team",
        clearance_level=3,
        current_tick_fn=lambda: 1,
        session_factory=factory,
    )
    assign_objective = next(t for t in tools if t.__name__ == "assign_objective")
    result = await assign_objective("blue_batt_north", "hold the northern line")
    assert "ERROR" not in result
    assert "blue_batt_north" in result
