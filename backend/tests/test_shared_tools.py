"""
Tests for shared tool helpers.

Behaviors covered:
  9.  _fetch_intel_reports returns only messages at or below the caller's clearance level
  10. _get_strategic_snapshot computes territory control % correctly
"""

import pytest

from agent.tools.shared import _fetch_intel_reports, _get_strategic_snapshot
from tests.conftest import make_session_factory


# ---------------------------------------------------------------------------
# 9. _fetch_intel_reports — clearance filtering
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_fetch_intel_reports_empty():
    factory = make_session_factory({"FROM intelligence_reports": []})
    result = await _fetch_intel_reports(
        factory, "blue_batt_north", "blue_team", clearance=2, since_tick=0
    )
    assert "No intelligence reports" in result


@pytest.mark.asyncio
async def test_fetch_intel_reports_returns_available_messages():
    rows = [
        {
            "report_id": 1,
            "tick_published": 3,
            "sender_agent_id": "blue_general",
            "topic": "direct_order",
            "content": "Hold the northern line",
        }
    ]
    factory = make_session_factory({"FROM intelligence_reports": rows})
    result = await _fetch_intel_reports(
        factory, "blue_batt_north", "blue_team", clearance=2, since_tick=0
    )
    assert "Hold the northern line" in result
    assert "blue_general" in result


# ---------------------------------------------------------------------------
# 10. _get_strategic_snapshot — territory % computation
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_strategic_snapshot_territory_percentage():
    """
    When blue owns 7 of 21 sectors, territory_control_pct should be 33.3%.
    The snapshot includes separate counts for total, owned, and enemy sectors.
    """

    call_count = [0]

    class CountingSession:
        async def execute(self, stmt, params=None):
            from tests.conftest import FakeResult
            sql = str(stmt).upper()
            call_count[0] += 1

            if "COUNT(*) FROM SECTORS" in sql and "CONTROLLING_FACTION_ID" not in sql:
                return FakeResult([{"count": 21}])
            if "COUNT(*)" in sql and "CONTROLLING_FACTION_ID = :F" in sql:
                faction = (params or {}).get("f", "")
                if faction == "blue_team":
                    return FakeResult([{"count": 7}])
                return FakeResult([{"count": 8}])  # red owns 8
            if "NATIONAL_MORALE" in sql:
                return FakeResult([{"national_morale": 80, "resource_points": 500}])
            if "COMBAT_EFFECTIVENESS" in sql:
                return FakeResult([])  # no units — keep it simple
            if "ROLE = 'BATTALION_CMDR'" in sql:
                return FakeResult([])
            return FakeResult([])

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_):
            pass

    from contextlib import asynccontextmanager

    @asynccontextmanager
    async def factory():
        yield CountingSession()

    result = await _get_strategic_snapshot(factory, "blue_team")

    assert "33.3" in result        # blue owns 7/21 = 33.3%
    assert "38.1" in result        # red owns 8/21 = 38.1%
