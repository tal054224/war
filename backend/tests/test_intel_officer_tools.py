from contextlib import asynccontextmanager

import pytest

from agent.tools.intel_officer import create_intel_officer_tools
from tests.conftest import FakeResult, FakeSession


class FixedRng:
    def __init__(self, values: list[float]):
        self._values = values
        self._i = 0

    def random(self) -> float:
        if self._i >= len(self._values):
            return 0.0
        value = self._values[self._i]
        self._i += 1
        return value


@pytest.mark.asyncio
async def test_collect_intelligence_uses_rng_dials_and_can_return_plausibly_wrong():
    class Session(FakeSession):
        def __init__(self):
            super().__init__({})

        async def execute(self, stmt, params=None):
            sql = str(stmt).upper()
            if "COUNT(*) AS C" in sql and "FROM ACTIVE_ORDERS" in sql:
                return FakeResult([{"c": 2}])
            if "FROM ACTIVE_ORDERS" in sql:
                return FakeResult([{"action_type": "move", "target_sector_id": "contested_center"}])
            if "AVG(COMBAT_EFFECTIVENESS)" in sql:
                return FakeResult([{"a": 77.5}])
            if "COUNT(*) AS C" in sql and "FROM UNITS" in sql and "COMBAT_EFFECTIVENESS > 0" in sql:
                return FakeResult([{"c": 6}])
            if "COUNT(*) AS C FROM SECTORS" in sql:
                return FakeResult([{"c": 7}])
            if "COUNT(*) AS C" in sql and "FROM INTELLIGENCE_REPORTS" in sql:
                return FakeResult([{"c": 9}])
            if "TOPIC = 'PRESS_MESSAGE'" in sql:
                return FakeResult([{"content": "Enemy claims momentum in the north."}])
            return FakeResult([])

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_):
            pass

        def begin(self):
            return self

    @asynccontextmanager
    async def factory():
        yield Session()

    rng = FixedRng(
        [
            0.1, 0.9, 0.9, 0.9,  # availability: only intercept action offered
            0.5,  # depth -> medium
            0.95,  # accuracy miss
            0.1,  # confidence miscalibrated
        ]
    )
    tools = {
        t.__name__: t
        for t in create_intel_officer_tools(
            agent_id="blue_intel_officer",
            faction_id="blue_team",
            clearance_level=4,
            current_tick_fn=lambda: 5,
            session_factory=factory,
            rng=rng,
        )
    }

    result = await tools["collect_intelligence"]()

    assert "selected_action=intercept_enemy_orders" in result
    assert "depth=medium" in result
    assert "accuracy_result=incorrect_plausible" in result
    assert "cross_reference.own_internal_state=" in result
    assert "cross_reference.enemy_press=" in result


@pytest.mark.asyncio
async def test_push_intel_defaults_to_general_and_persists_priority_flag():
    executed: list[tuple[str, dict]] = []

    class Session(FakeSession):
        def __init__(self):
            super().__init__({})

        async def execute(self, stmt, params=None):
            sql = str(stmt).upper()
            p = params or {}
            executed.append((sql, p))
            if "SELECT SUPERIOR_AGENT_ID FROM AGENTS" in sql:
                return FakeResult([{"superior_agent_id": None}])
            if "WHERE FACTION_ID = :FACTION AND ROLE = 'GENERAL'" in sql:
                return FakeResult([{"agent_id": "blue_general"}])
            return FakeResult([])

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_):
            pass

        def begin(self):
            return self

    @asynccontextmanager
    async def factory():
        yield Session()

    tools = {
        t.__name__: t
        for t in create_intel_officer_tools(
            agent_id="blue_intel_officer",
            faction_id="blue_team",
            clearance_level=4,
            current_tick_fn=lambda: 6,
            session_factory=factory,
        )
    }

    result = await tools["push_intel"]("Urgent flank warning.", priority=True)

    assert result == "Intel pushed to blue_general."
    inserts = [p for s, p in executed if "INSERT INTO INTELLIGENCE_REPORTS" in s]
    assert inserts
    assert inserts[0]["target"] == "blue_general"
    assert inserts[0]["priority"] is True


@pytest.mark.asyncio
async def test_collect_intelligence_enforces_availability_when_requested_action_not_offered():
    class Session(FakeSession):
        def __init__(self):
            super().__init__({})

        async def execute(self, stmt, params=None):
            sql = str(stmt).upper()
            if "COUNT(*) AS C" in sql and "FROM ACTIVE_ORDERS" in sql:
                return FakeResult([{"c": 1}])
            if "FROM ACTIVE_ORDERS" in sql:
                return FakeResult([{"action_type": "defend", "target_sector_id": "red_north_hq"}])
            if "GROUP BY CURRENT_SECTOR_ID" in sql:
                return FakeResult([{"current_sector_id": "red_north_hq", "c": 3}])
            if "AVG(COMBAT_EFFECTIVENESS)" in sql:
                return FakeResult([{"a": 80.0}])
            if "COUNT(*) AS C" in sql and "FROM UNITS" in sql and "COMBAT_EFFECTIVENESS > 0" in sql:
                return FakeResult([{"c": 6}])
            if "COUNT(*) AS C FROM SECTORS" in sql:
                return FakeResult([{"c": 7}])
            if "COUNT(*) AS C" in sql and "FROM INTELLIGENCE_REPORTS" in sql:
                return FakeResult([{"c": 2}])
            if "TOPIC = 'PRESS_MESSAGE'" in sql:
                return FakeResult([])
            return FakeResult([])

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_):
            pass

        def begin(self):
            return self

    @asynccontextmanager
    async def factory():
        yield Session()

    rng = FixedRng([0.9, 0.1, 0.9, 0.9, 0.5, 0.2, 0.9])
    # Availability -> only recon action offered (second action), but requested
    # action is intercept; tool should fall back to offered action.
    tools = {
        t.__name__: t
        for t in create_intel_officer_tools(
            agent_id="blue_intel_officer",
            faction_id="blue_team",
            clearance_level=4,
            current_tick_fn=lambda: 5,
            session_factory=factory,
            rng=rng,
        )
    }

    result = await tools["collect_intelligence"]("intercept_enemy_orders")

    assert "selected_action=recon_enemy_positions" in result
    assert "requested_action_status=requested_action_unavailable_fallback=recon_enemy_positions" in result
