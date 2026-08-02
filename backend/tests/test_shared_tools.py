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
from agent.tools.general import create_general_tools
from agent.tools.pm import create_pm_tools
from agent.tools.battalion import create_battalion_tools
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


@pytest.mark.asyncio
async def test_chain_of_command_messages_propagate_one_hop_per_tick():
    """
    With decoupled concurrent planning, same-tick command propagation is blocked:
    a directive sent at tick T is first visible at tick T+1.
    """
    reports: list[dict] = []
    tick = {"value": 1}

    class Session:
        async def execute(self, stmt, params=None):
            from tests.conftest import FakeResult
            sql = str(stmt).upper()
            p = params or {}

            if "SELECT AGENT_ID, NAME, ROLE FROM AGENTS" in sql and "SUPERIOR_AGENT_ID = :SID" in sql:
                return FakeResult([{"agent_id": "blue_general", "name": "Blue General", "role": "general"}])
            if "SELECT AGENT_ID FROM AGENTS" in sql and "SUPERIOR_AGENT_ID = :GENERAL" in sql:
                if p.get("bid") == "blue_batt_north" and p.get("general") == "blue_general":
                    return FakeResult([{"agent_id": "blue_batt_north"}])
                return FakeResult([])

            if "DELETE FROM INTELLIGENCE_REPORTS" in sql:
                reports[:] = [
                    r for r in reports
                    if not (
                        r["tick_published"] == p["tick"]
                        and r["faction_id"] == p["faction"]
                        and r["sender_agent_id"] == p["sender"]
                        and r["target_agent_id"] == p["target"]
                        and r["topic"] == p["topic"]
                    )
                ]
                return FakeResult([])

            if "INSERT INTO INTELLIGENCE_REPORTS" in sql:
                reports.append(
                    {
                        "report_id": len(reports) + 1,
                        "tick_published": p["tick"],
                        "classification_level": p["clearance"],
                        "faction_id": p["faction"],
                        "sender_agent_id": p["sender"],
                        "target_agent_id": p["target"],
                        "topic": p["topic"],
                        "content": p["content"],
                        "is_priority": p["priority"],
                    }
                )
                return FakeResult([])

            if "FROM INTELLIGENCE_REPORTS" in sql:
                visible = []
                for r in reports:
                    if r["classification_level"] > p["clearance"]:
                        continue
                    if r["tick_published"] < p["since_tick"]:
                        continue
                    if "max_tick" in p and r["tick_published"] > p["max_tick"]:
                        continue
                    if "TARGET_AGENT_ID = :AGENT" in sql and r["target_agent_id"] != p["agent"]:
                        continue
                    visible.append(
                        {
                            "report_id": r["report_id"],
                            "tick_published": r["tick_published"],
                            "sender_agent_id": r["sender_agent_id"],
                            "topic": r["topic"],
                            "content": r["content"],
                            "is_priority": r["is_priority"],
                        }
                    )
                visible.sort(key=lambda r: (r["tick_published"], r["report_id"]), reverse=True)
                return FakeResult(visible)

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

    pm_tools = {
        t.__name__: t
        for t in create_pm_tools(
            agent_id="blue_pm",
            faction_id="blue_team",
            clearance_level=3,
            current_tick_fn=lambda: tick["value"],
            session_factory=factory,
        )
    }
    general_tools = {
        t.__name__: t
        for t in create_general_tools(
            agent_id="blue_general",
            faction_id="blue_team",
            clearance_level=3,
            current_tick_fn=lambda: tick["value"],
            session_factory=factory,
        )
    }

    await pm_tools["issue_directive"]("blue_general", "Hold the center.")

    same_tick = await general_tools["read_directives"]()
    assert "No intelligence reports" in same_tick

    tick["value"] = 2
    next_tick = await general_tools["read_directives"]()
    assert "Hold the center." in next_tick


@pytest.mark.asyncio
async def test_chain_of_command_pm_to_general_to_battalion_is_multi_tick():
    """
    End-to-end hop latency:
      - PM directive sent at T is first read by General at T+1.
      - General objective sent at T+1 is first read by Battalion at T+2.
    """
    reports: list[dict] = []
    tick = {"value": 1}

    class Session:
        async def execute(self, stmt, params=None):
            from tests.conftest import FakeResult
            sql = str(stmt).upper()
            p = params or {}

            if "SELECT AGENT_ID, NAME, ROLE FROM AGENTS" in sql and "SUPERIOR_AGENT_ID = :SID" in sql:
                return FakeResult([{"agent_id": "blue_general", "name": "Blue General", "role": "general"}])
            if "SELECT AGENT_ID FROM AGENTS" in sql and "SUPERIOR_AGENT_ID = :GENERAL" in sql:
                if p.get("bid") == "blue_batt_north" and p.get("general") == "blue_general":
                    return FakeResult([{"agent_id": "blue_batt_north"}])
                return FakeResult([])
            if "DELETE FROM INTELLIGENCE_REPORTS" in sql:
                reports[:] = [
                    r for r in reports
                    if not (
                        r["tick_published"] == p["tick"]
                        and r["faction_id"] == p["faction"]
                        and r["sender_agent_id"] == p["sender"]
                        and r["target_agent_id"] == p["target"]
                        and r["topic"] == p["topic"]
                    )
                ]
                return FakeResult([])
            if "INSERT INTO INTELLIGENCE_REPORTS" in sql:
                reports.append(
                    {
                        "report_id": len(reports) + 1,
                        "tick_published": p["tick"],
                        "classification_level": p["clearance"],
                        "faction_id": p["faction"],
                        "sender_agent_id": p["sender"],
                        "target_agent_id": p["target"],
                        "topic": p["topic"],
                        "content": p["content"],
                        "is_priority": p["priority"],
                    }
                )
                return FakeResult([])
            if "FROM INTELLIGENCE_REPORTS" in sql:
                visible = []
                for r in reports:
                    if r["classification_level"] > p["clearance"]:
                        continue
                    if r["tick_published"] < p["since_tick"]:
                        continue
                    if "max_tick" in p and r["tick_published"] > p["max_tick"]:
                        continue
                    if "TARGET_AGENT_ID = :AGENT" in sql and r["target_agent_id"] != p["agent"]:
                        continue
                    visible.append(
                        {
                            "report_id": r["report_id"],
                            "tick_published": r["tick_published"],
                            "sender_agent_id": r["sender_agent_id"],
                            "topic": r["topic"],
                            "content": r["content"],
                            "is_priority": r["is_priority"],
                        }
                    )
                visible.sort(key=lambda r: (r["tick_published"], r["report_id"]), reverse=True)
                return FakeResult(visible)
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

    pm_tools = {
        t.__name__: t
        for t in create_pm_tools(
            agent_id="blue_pm",
            faction_id="blue_team",
            clearance_level=3,
            current_tick_fn=lambda: tick["value"],
            session_factory=factory,
        )
    }
    general_tools = {
        t.__name__: t
        for t in create_general_tools(
            agent_id="blue_general",
            faction_id="blue_team",
            clearance_level=3,
            current_tick_fn=lambda: tick["value"],
            session_factory=factory,
        )
    }
    battalion_tools = {
        t.__name__: t
        for t in create_battalion_tools(
            agent_id="blue_batt_north",
            faction_id="blue_team",
            clearance_level=3,
            current_tick_fn=lambda: tick["value"],
            session_factory=factory,
        )
    }

    await pm_tools["issue_directive"]("blue_general", "Hold the center.")
    assert "No intelligence reports" in await general_tools["read_directives"]()

    tick["value"] = 2
    assert "Hold the center." in await general_tools["read_directives"]()
    await general_tools["assign_objective"]("blue_batt_north", "Secure north sector.")
    assert "No intelligence reports" in await battalion_tools["read_directives"]()

    tick["value"] = 3
    battalion_view = await battalion_tools["read_directives"]()
    assert "Secure north sector." in battalion_view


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


# ---------------------------------------------------------------------------
# _fetch_inbox_messages — priority ordering (issue #23 Part A)
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_fetch_inbox_messages_orders_priority_before_normal():
    """
    The SQL query must include `is_priority DESC` before tick_published so that
    priority mail surfaces first in every normal inbox read.
    """
    executed_sqls: list[str] = []

    class RecordingSession(FakeSession):
        async def execute(self, stmt, params=None):
            executed_sqls.append(str(stmt))
            return await super().execute(stmt, params)

    from contextlib import asynccontextmanager

    @asynccontextmanager
    async def factory():
        yield RecordingSession({"FROM intelligence_reports": []})

    await _fetch_inbox_messages(
        factory, "blue_general", "blue_team", clearance=3, since_tick=0
    )

    assert executed_sqls, "expected at least one SQL statement"
    order_sql = executed_sqls[-1].upper()
    # is_priority DESC must come before tick_published DESC
    assert "IS_PRIORITY DESC" in order_sql, "ORDER BY must include IS_PRIORITY DESC"
    priority_pos = order_sql.index("IS_PRIORITY DESC")
    tick_pos = order_sql.index("TICK_PUBLISHED DESC")
    assert priority_pos < tick_pos, "IS_PRIORITY DESC must precede TICK_PUBLISHED DESC"


# ---------------------------------------------------------------------------
# _fetch_urgent_same_tick_messages — comms helper seam (issue #23 Part B)
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_fetch_urgent_same_tick_messages_returns_only_priority_same_tick():
    """
    _fetch_urgent_same_tick_messages returns rows that are is_priority and
    tick_published == tick; normal or different-tick rows are excluded.
    """
    from agent.tools.shared import _fetch_urgent_same_tick_messages

    rows = [
        {
            "report_id": 10,
            "tick_published": 3,
            "sender_agent_id": "blue_intel_officer",
            "topic": "urgent_intel",
            "content": "Tick-3 urgent finding",
            "is_priority": True,
        },
    ]
    factory = make_session_factory({"FROM intelligence_reports": rows})
    result = await _fetch_urgent_same_tick_messages(
        factory, agent_id="blue_general", clearance=3, tick=3
    )
    assert "Tick-3 urgent finding" in result
    assert "PRIORITY: urgent" in result
    assert "[Tick 3]" in result


@pytest.mark.asyncio
async def test_fetch_urgent_same_tick_messages_returns_empty_string_when_none():
    """Returns empty string when there are no urgent same-tick messages."""
    from agent.tools.shared import _fetch_urgent_same_tick_messages

    factory = make_session_factory({"FROM intelligence_reports": []})
    result = await _fetch_urgent_same_tick_messages(
        factory, agent_id="blue_general", clearance=3, tick=5
    )
    assert result == ""


@pytest.mark.asyncio
async def test_fetch_urgent_same_tick_messages_formats_multiple():
    """Multiple urgent rows are joined with separator in the returned block."""
    from agent.tools.shared import _fetch_urgent_same_tick_messages

    rows = [
        {
            "report_id": 20,
            "tick_published": 4,
            "sender_agent_id": "blue_intel_officer",
            "topic": "urgent_intel",
            "content": "Finding A",
            "is_priority": True,
        },
        {
            "report_id": 21,
            "tick_published": 4,
            "sender_agent_id": "blue_intel_officer",
            "topic": "urgent_intel",
            "content": "Finding B",
            "is_priority": True,
        },
    ]
    factory = make_session_factory({"FROM intelligence_reports": rows})
    result = await _fetch_urgent_same_tick_messages(
        factory, agent_id="blue_general", clearance=3, tick=4
    )
    assert "Finding A" in result
    assert "Finding B" in result
    assert "---" in result  # separator between entries
