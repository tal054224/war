import pytest
from contextlib import asynccontextmanager

from core.orchestrator import Orchestrator

async def test_initialize_fails_fast_when_agent_role_has_no_registered_behavior():
    class _Result:
        def __init__(self, rows):
            self._rows = rows

        def mappings(self):
            return self

        def all(self):
            return [dict(r) for r in self._rows]

        def scalar_one_or_none(self):
            if not self._rows:
                return None
            return next(iter(self._rows[0].values()))

        def __iter__(self):
            return iter([dict(r) for r in self._rows])

    class _Session:
        async def execute(self, stmt, *_args, **_kwargs):
            sql = str(stmt).upper()
            if "FROM AGENTS" in sql:
                return _Result([{
                    "agent_id": "blue_x",
                    "name": "Blue X",
                    "role": "intel_officer",
                    "faction_id": "blue_team",
                    "clearance_level": 3,
                    "memory_budget_chars": None,
                }])
            if "CURRENT_TICK FROM GAME_STATE" in sql:
                return _Result([{"current_tick": 0}])
            if "FROM SECTORS" in sql and "SECTOR_CONNECTIONS" not in sql:
                return _Result([{
                    "sector_id": "home",
                    "name": "Home",
                    "terrain_type": "urban",
                    "pos_x": 1,
                    "pos_y": 1,
                    "strategic_value": 3,
                }])
            if "FROM SECTOR_CONNECTIONS" in sql:
                return _Result([])
            return _Result([])

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_):
            pass

    @asynccontextmanager
    async def factory():
        yield _Session()

    orch = Orchestrator(factory)

    with pytest.raises(ValueError, match="Unsupported role"):
        await orch.initialize()
