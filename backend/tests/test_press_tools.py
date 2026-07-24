"""
Tests for press tools.

Behavior covered:
  1. publish_press_message writes a public press message and logs a plan event
  2. read_enemy_press returns enemy press OSINT and excludes non-press messages
"""

from contextlib import asynccontextmanager

import pytest

from agent.tools.press import create_press_tools
from agent.tools.pm import create_pm_tools
from agent.tools.shared import _fetch_inbox_messages
from tests.conftest import FakeResult


@pytest.mark.asyncio
async def test_publish_press_message_writes_public_message_and_logs_event():
    executed: list[tuple[str, dict]] = []

    class Session:
        async def execute(self, stmt, params=None):
            executed.append((str(stmt), params or {}))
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

    by_name = {
        t.__name__: t
        for t in create_press_tools(
            agent_id="blue_press",
            faction_id="blue_team",
            clearance_level=1,
            current_tick_fn=lambda: 4,
            session_factory=factory,
        )
    }

    result = await by_name["publish_press_message"]("Heavy fighting near the center.")

    assert result == "Press message published."

    inbox_inserts = [p for s, p in executed if "INSERT INTO INTELLIGENCE_REPORTS" in s.upper()]
    assert inbox_inserts, "expected public inbox message insert"
    assert inbox_inserts[0]["faction"] is None
    assert inbox_inserts[0]["target"] is None
    assert inbox_inserts[0]["topic"] == "press_message"
    assert inbox_inserts[0]["sender"] == "blue_press"

    tick_log_inserts = [p for s, p in executed if "INSERT INTO TICK_LOG" in s.upper()]
    assert tick_log_inserts, "expected press event in tick_log"
    assert tick_log_inserts[0]["tick"] == 4
    assert tick_log_inserts[0]["agent_id"] == "blue_press"
    assert "Heavy fighting near the center." in tick_log_inserts[0]["detail"]


@pytest.mark.asyncio
async def test_read_enemy_press_returns_only_enemy_press_messages():
    reports = [
        {
            "report_id": 1,
            "tick_published": 2,
            "classification_level": 1,
            "sender_agent_id": "red_press",
            "topic": "press_message",
            "content": "Red forces report defensive success.",
            "is_priority": False,
        },
        {
            "report_id": 2,
            "tick_published": 2,
            "classification_level": 1,
            "sender_agent_id": "red_general",
            "topic": "direct_order",
            "content": "Secret order.",
            "is_priority": False,
        },
        {
            "report_id": 3,
            "tick_published": 2,
            "classification_level": 1,
            "sender_agent_id": "blue_press",
            "topic": "press_message",
            "content": "Blue internal story.",
            "is_priority": False,
        },
    ]

    class Session:
        async def execute(self, stmt, params=None):
            sql = str(stmt).upper()
            p = params or {}
            if "FROM INTELLIGENCE_REPORTS" not in sql:
                return FakeResult([])
            visible = [
                {
                    "report_id": r["report_id"],
                    "tick_published": r["tick_published"],
                    "sender_agent_id": r["sender_agent_id"],
                    "topic": r["topic"],
                    "content": r["content"],
                    "is_priority": r["is_priority"],
                }
                for r in reports
                if r["classification_level"] <= p["clearance"]
                and r["tick_published"] >= p["since_tick"]
                and r["tick_published"] <= p["max_tick"]
                and r["topic"] == "press_message"
                and r["sender_agent_id"] == p["enemy_press_id"]
            ]
            return FakeResult(visible)

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_):
            pass

    @asynccontextmanager
    async def factory():
        yield Session()

    by_name = {
        t.__name__: t
        for t in create_press_tools(
            agent_id="blue_press",
            faction_id="blue_team",
            clearance_level=1,
            current_tick_fn=lambda: 3,
            session_factory=factory,
        )
    }

    result = await by_name["read_enemy_press"]()

    assert "Red forces report defensive success." in result
    assert "Secret order." not in result
    assert "Blue internal story." not in result


@pytest.mark.asyncio
async def test_public_press_message_is_readable_by_other_faction_pm():
    reports = [
        {
            "report_id": 1,
            "tick_published": 2,
            "classification_level": 1,
            "faction_id": None,
            "sender_agent_id": "red_press",
            "target_agent_id": None,
            "topic": "press_message",
            "content": "Red public narrative.",
            "is_priority": False,
        }
    ]

    class Session:
        async def execute(self, stmt, params=None):
            sql = str(stmt).upper()
            p = params or {}

            if "FROM INTELLIGENCE_REPORTS" not in sql:
                return FakeResult([])

            visible = []
            for r in reports:
                if r["classification_level"] > p["clearance"]:
                    continue
                if r["tick_published"] < p["since_tick"]:
                    continue
                if "max_tick" in p and r["tick_published"] > p["max_tick"]:
                    continue
                if not (r["faction_id"] == p["faction"] or r["faction_id"] is None):
                    continue
                if not (r["target_agent_id"] == p["agent"] or r["target_agent_id"] is None):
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
            return FakeResult(visible)

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_):
            pass

    @asynccontextmanager
    async def factory():
        yield Session()

    pm_tools = {
        t.__name__: t
        for t in create_pm_tools(
            agent_id="blue_pm",
            faction_id="blue_team",
            clearance_level=5,
            current_tick_fn=lambda: 3,
            session_factory=factory,
        )
    }

    result = await pm_tools["read_intel_reports"]()

    assert "Red public narrative." in result


@pytest.mark.asyncio
async def test_public_press_message_is_readable_by_intel_officer_inbox_view():
    reports = [
        {
            "report_id": 1,
            "tick_published": 2,
            "classification_level": 1,
            "faction_id": None,
            "sender_agent_id": "blue_press",
            "target_agent_id": None,
            "topic": "press_message",
            "content": "Blue public bulletin.",
            "is_priority": False,
        }
    ]

    class Session:
        async def execute(self, stmt, params=None):
            sql = str(stmt).upper()
            p = params or {}

            if "FROM INTELLIGENCE_REPORTS" not in sql:
                return FakeResult([])

            visible = []
            for r in reports:
                if r["classification_level"] > p["clearance"]:
                    continue
                if r["tick_published"] < p["since_tick"]:
                    continue
                if "max_tick" in p and r["tick_published"] > p["max_tick"]:
                    continue
                if not (r["faction_id"] == p["faction"] or r["faction_id"] is None):
                    continue
                if not (r["target_agent_id"] == p["agent"] or r["target_agent_id"] is None):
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
            return FakeResult(visible)

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_):
            pass

    @asynccontextmanager
    async def factory():
        yield Session()

    result = await _fetch_inbox_messages(
        factory,
        agent_id="red_intel_officer",
        faction_id="red_team",
        clearance=4,
        since_tick=0,
        max_tick=2,
    )

    assert "Blue public bulletin." in result


@pytest.mark.asyncio
async def test_read_public_mood_reads_own_people_with_one_tick_delay():
    reports = [
        {
            "report_id": 1,
            "tick_published": 2,
            "classification_level": 1,
            "sender_agent_id": "blue_people",
            "topic": "public_mood",
            "content": '{"mood_score": 20, "summary": "Cautious optimism"}',
            "is_priority": False,
        },
        {
            "report_id": 2,
            "tick_published": 3,
            "classification_level": 1,
            "sender_agent_id": "blue_people",
            "topic": "public_mood",
            "content": '{"mood_score": -10, "summary": "Same tick"}',
            "is_priority": False,
        },
        {
            "report_id": 3,
            "tick_published": 2,
            "classification_level": 1,
            "sender_agent_id": "red_people",
            "topic": "public_mood",
            "content": '{"mood_score": 90, "summary": "Enemy mood"}',
            "is_priority": False,
        },
    ]

    class Session:
        async def execute(self, stmt, params=None):
            sql = str(stmt).upper()
            p = params or {}
            if "FROM INTELLIGENCE_REPORTS" not in sql:
                return FakeResult([])
            visible = [
                {
                    "report_id": r["report_id"],
                    "tick_published": r["tick_published"],
                    "sender_agent_id": r["sender_agent_id"],
                    "topic": r["topic"],
                    "content": r["content"],
                    "is_priority": r["is_priority"],
                }
                for r in reports
                if r["classification_level"] <= p["clearance"]
                and r["tick_published"] >= p["since_tick"]
                and r["tick_published"] <= p["max_tick"]
                and r["topic"] == "public_mood"
                and r["sender_agent_id"] == p["own_people_id"]
            ]
            return FakeResult(visible)

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_):
            pass

    @asynccontextmanager
    async def factory():
        yield Session()

    by_name = {
        t.__name__: t
        for t in create_press_tools(
            agent_id="blue_press",
            faction_id="blue_team",
            clearance_level=1,
            current_tick_fn=lambda: 3,
            session_factory=factory,
        )
    }

    result = await by_name["read_public_mood"]()
    assert "Cautious optimism" in result
    assert "Enemy mood" not in result
    assert "Same tick" not in result
