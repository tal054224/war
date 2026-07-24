"""
Tests for common-people tools.

Behavior covered:
  1. publish_public_mood writes faction-scoped mood output and logs a plan event
  2. read_faction_press reads own press messages with one-tick delay
  3. read_enemy_press reads enemy press messages with one-tick delay
"""

from contextlib import asynccontextmanager

import pytest

from agent.tools.common_people import create_common_people_tools
from tests.conftest import FakeResult


@pytest.mark.asyncio
async def test_publish_public_mood_writes_message_and_logs_event():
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

    tools = {
        t.__name__: t
        for t in create_common_people_tools(
            agent_id="blue_people",
            faction_id="blue_team",
            clearance_level=1,
            current_tick_fn=lambda: 5,
            session_factory=factory,
        )
    }

    result = await tools["publish_public_mood"](40, "Supportive but concerned.")

    assert result == "Public mood published."
    inbox_inserts = [p for s, p in executed if "INSERT INTO INTELLIGENCE_REPORTS" in s.upper()]
    assert inbox_inserts
    assert inbox_inserts[0]["topic"] == "public_mood"
    assert inbox_inserts[0]["sender"] == "blue_people"
    assert inbox_inserts[0]["faction"] == "blue_team"
    assert inbox_inserts[0]["target"] is None

    tick_log_inserts = [p for s, p in executed if "INSERT INTO TICK_LOG" in s.upper()]
    assert tick_log_inserts
    assert tick_log_inserts[0]["tick"] == 5
    assert tick_log_inserts[0]["agent_id"] == "blue_people"
    assert "Supportive but concerned." in tick_log_inserts[0]["detail"]


@pytest.mark.asyncio
async def test_read_faction_press_reads_only_own_press_with_one_tick_delay():
    reports = [
        {
            "report_id": 1,
            "tick_published": 3,
            "classification_level": 1,
            "sender_agent_id": "blue_press",
            "topic": "press_message",
            "content": "Blue press message.",
            "is_priority": False,
        },
        {
            "report_id": 2,
            "tick_published": 4,
            "classification_level": 1,
            "sender_agent_id": "blue_press",
            "topic": "press_message",
            "content": "Same-tick should not be visible.",
            "is_priority": False,
        },
        {
            "report_id": 3,
            "tick_published": 3,
            "classification_level": 1,
            "sender_agent_id": "red_press",
            "topic": "press_message",
            "content": "Enemy message.",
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
                and r["sender_agent_id"] == p["own_press_id"]
            ]
            return FakeResult(visible)

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_):
            pass

    @asynccontextmanager
    async def factory():
        yield Session()

    tools = {
        t.__name__: t
        for t in create_common_people_tools(
            agent_id="blue_people",
            faction_id="blue_team",
            clearance_level=1,
            current_tick_fn=lambda: 4,
            session_factory=factory,
        )
    }

    result = await tools["read_faction_press"]()
    assert "Blue press message." in result
    assert "Enemy message." not in result
    assert "Same-tick should not be visible." not in result


@pytest.mark.asyncio
async def test_read_enemy_press_reads_only_enemy_press_with_one_tick_delay():
    reports = [
        {
            "report_id": 1,
            "tick_published": 3,
            "classification_level": 1,
            "sender_agent_id": "red_press",
            "topic": "press_message",
            "content": "Red press message.",
            "is_priority": False,
        },
        {
            "report_id": 2,
            "tick_published": 4,
            "classification_level": 1,
            "sender_agent_id": "red_press",
            "topic": "press_message",
            "content": "Same-tick red message should not be visible.",
            "is_priority": False,
        },
        {
            "report_id": 3,
            "tick_published": 3,
            "classification_level": 1,
            "sender_agent_id": "blue_press",
            "topic": "press_message",
            "content": "Own press message.",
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

    tools = {
        t.__name__: t
        for t in create_common_people_tools(
            agent_id="blue_people",
            faction_id="blue_team",
            clearance_level=1,
            current_tick_fn=lambda: 4,
            session_factory=factory,
        )
    }

    result = await tools["read_enemy_press"]()
    assert "Red press message." in result
    assert "Own press message." not in result
    assert "Same-tick red message should not be visible." not in result
