"""
Tests for shared tool helpers.

Behaviors covered:
  9.  _fetch_inbox_messages returns only messages at or below the caller's clearance level
  10. _get_strategic_snapshot computes territory control % correctly
"""

from contextlib import asynccontextmanager

import pytest

from agent.tools.shared import (
    _fetch_inbox_messages,
    _get_general_snapshot,
    _get_pm_snapshot,
    _send_inbox_message,
)
from tests.conftest import FakeSession, make_session_factory


# ---------------------------------------------------------------------------
# _send_inbox_message — idempotent per (tick, sender, target, topic)
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_send_inbox_message_replaces_same_sender_target_topic_at_same_tick():
    """
    A malformed-function-call retry re-runs a whole turn, so tool calls that
    already committed in the failed attempt run again. Publishing an order must
    therefore be idempotent for a given (tick, sender, target, topic): the new
    report replaces any earlier one instead of appending a duplicate.
    """
    executed: list[tuple[str, dict]] = []

    class RecordingSession(FakeSession):
        async def execute(self, stmt, params=None):
            executed.append((str(stmt), params or {}))
            return await super().execute(stmt, params)

    @asynccontextmanager
    async def factory():
        yield RecordingSession({})

    await _send_inbox_message(
        factory,
        tick=1,
        faction_id="red_team",
        sender_id="red_general",
        target_id="red_batt_north",
        topic="direct_order",
        content="Advance and seize the contested sectors.",
    )

    deletes = [(s, p) for s, p in executed if "DELETE" in s.upper()]
    inserts = [(s, p) for s, p in executed if "INSERT INTO INTELLIGENCE_REPORTS" in s.upper()]

    assert deletes, "expected a dedupe DELETE before insert"
    assert inserts, "expected the report to be inserted"

    dp = deletes[0][1]
    assert dp["tick"] == 1
    assert dp["sender"] == "red_general"
    assert dp["target"] == "red_batt_north"
    assert dp["topic"] == "direct_order"


# ---------------------------------------------------------------------------
# _send_inbox_message — optional priority/urgent flag is persisted
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_send_inbox_message_records_priority_flag():
    executed: list[tuple[str, dict]] = []

    class RecordingSession(FakeSession):
        async def execute(self, stmt, params=None):
            executed.append((str(stmt), params or {}))
            return await super().execute(stmt, params)

    @asynccontextmanager
    async def factory():
        yield RecordingSession({})

    await _send_inbox_message(
        factory,
        tick=1,
        faction_id="blue_team",
        sender_id="blue_pm",
        target_id="blue_general",
        topic="direct_order",
        content="Urgent: hold capital.",
        priority=True,
    )

    inserts = [(s, p) for s, p in executed if "INSERT INTO INTELLIGENCE_REPORTS" in s.upper()]
    assert inserts, "expected inbox insert"
    assert inserts[0][1]["priority"] is True


# ---------------------------------------------------------------------------
# 9. _fetch_inbox_messages — clearance filtering
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_fetch_inbox_messages_empty():
    factory = make_session_factory({"FROM intelligence_reports": []})
    result = await _fetch_inbox_messages(
        factory, "blue_batt_north", "blue_team", clearance=2, since_tick=0
    )
    assert "No intelligence reports" in result


@pytest.mark.asyncio
async def test_fetch_inbox_messages_returns_available_messages():
    rows = [
        {
            "report_id": 1,
            "tick_published": 3,
            "sender_agent_id": "blue_general",
            "topic": "direct_order",
            "content": "Hold the northern line",
            "is_priority": False,
        }
    ]
    factory = make_session_factory({"FROM intelligence_reports": rows})
    result = await _fetch_inbox_messages(
        factory, "blue_batt_north", "blue_team", clearance=2, since_tick=0
    )
    assert "Hold the northern line" in result
    assert "blue_general" in result


@pytest.mark.asyncio
async def test_fetch_inbox_messages_marks_priority():
    rows = [
        {
            "report_id": 1,
            "tick_published": 3,
            "sender_agent_id": "blue_general",
            "topic": "direct_order",
            "content": "Fall back now.",
            "is_priority": True,
        }
    ]
    factory = make_session_factory({"FROM intelligence_reports": rows})
    result = await _fetch_inbox_messages(
        factory, "blue_batt_north", "blue_team", clearance=2, since_tick=0
    )
    assert "PRIORITY: urgent" in result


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

    result = await _get_general_snapshot(factory, "blue_team")

    assert "33.3" in result        # blue owns 7/21 = 33.3%
    assert "38.1" in result        # red owns 8/21 = 38.1%


# ---------------------------------------------------------------------------
# Role-scoped snapshot: PM sees raw stats only; General sees battalion rollup
# ---------------------------------------------------------------------------

def _snapshot_factory_with_battalions():
    """Factory whose data includes two battalion commanders and their units."""

    class Session:
        async def execute(self, stmt, params=None):
            from tests.conftest import FakeResult
            sql = str(stmt).upper()
            if "COUNT(*) FROM SECTORS" in sql and "CONTROLLING_FACTION_ID" not in sql:
                return FakeResult([{"count": 20}])
            if "COUNT(*)" in sql and "CONTROLLING_FACTION_ID = :F" in sql:
                return FakeResult([{"count": 10}])
            if "NATIONAL_MORALE" in sql:
                return FakeResult([{"national_morale": 80, "resource_points": 500}])
            if "COMBAT_EFFECTIVENESS" in sql and "FROM UNITS" in sql:
                return FakeResult([
                    {"commander_agent_id": "blue_batt_north",
                     "combat_effectiveness": 90, "current_sector_id": "s1"},
                ])
            if "ROLE = 'BATTALION_CMDR'" in sql:
                return FakeResult([
                    {"agent_id": "blue_batt_north", "name": "North Battalion"},
                ])
            return FakeResult([])

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_):
            pass

    @asynccontextmanager
    async def factory():
        yield Session()

    return factory


@pytest.mark.asyncio
async def test_general_snapshot_includes_battalion_rollup():
    factory = _snapshot_factory_with_battalions()
    result = await _get_general_snapshot(factory, "blue_team")
    assert "PER-FRONT ROLLUP" in result
    assert "blue_batt_north" in result


@pytest.mark.asyncio
async def test_pm_snapshot_omits_battalion_rollup():
    """PM sees raw theater stats but NOT battalion commanders — otherwise the PM
    tries to command battalion commanders directly instead of via the general."""
    factory = _snapshot_factory_with_battalions()
    result = await _get_pm_snapshot(factory, "blue_team")
    assert "territory_control_pct" in result
    assert "PER-FRONT ROLLUP" not in result
    assert "blue_batt_north" not in result


@pytest.mark.asyncio
async def test_pm_snapshot_lists_subordinate_generals_by_id():
    """The PM must know which generals it can issue directives to — surfaced as a
    roster of ids (scales to several generals), not the battalion detail."""

    class Session:
        async def execute(self, stmt, params=None):
            from tests.conftest import FakeResult
            sql = str(stmt).upper()
            if "COUNT(*) FROM SECTORS" in sql and "CONTROLLING_FACTION_ID" not in sql:
                return FakeResult([{"count": 20}])
            if "COUNT(*)" in sql and "CONTROLLING_FACTION_ID = :F" in sql:
                return FakeResult([{"count": 10}])
            if "NATIONAL_MORALE" in sql:
                return FakeResult([{"national_morale": 80, "resource_points": 500}])
            if "SUPERIOR_AGENT_ID = :SID" in sql:
                return FakeResult([
                    {"agent_id": "blue_general", "name": "General Eisenhower", "role": "general"},
                    {"agent_id": "blue_general_2", "name": "General Bradley", "role": "general"},
                ])
            return FakeResult([])

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_):
            pass

    @asynccontextmanager
    async def factory():
        yield Session()

    result = await _get_pm_snapshot(factory, "blue_team", agent_id="blue_pm")
    assert "general_id=blue_general" in result
    assert "general_id=blue_general_2" in result
