"""
Seam 1 — Orchestrator morale feedback from common-people public mood.
"""

import pytest
from contextlib import asynccontextmanager

from core.orchestrator import Orchestrator
from tests.conftest import FakeResult


@pytest.mark.asyncio
async def test_apply_public_mood_feedback_updates_morale_with_clamping_and_logs_events():
    reports = [
        {
            "sender_agent_id": "blue_people",
            "faction_id": "blue_team",
            "mood_score": 80,
        },
        {
            "sender_agent_id": "red_people",
            "faction_id": "red_team",
            "mood_score": -100,
        },
    ]
    faction_morale = {
        "blue_team": 98,
        "red_team": 2,
    }
    updates: list[tuple[int, str, int]] = []

    class Session:
        async def execute(self, stmt, params=None):
            sql = str(stmt).upper()
            p = params or {}
            if "FROM INTELLIGENCE_REPORTS" in sql and "TOPIC = 'PUBLIC_MOOD'" in sql:
                rows = []
                for r in reports:
                    rows.append(
                        {
                            "sender_agent_id": r["sender_agent_id"],
                            "faction_id": r["faction_id"],
                            "content": {"mood_score": r["mood_score"]},
                        }
                    )
                return FakeResult(rows)
            if "SELECT NATIONAL_MORALE FROM FACTIONS" in sql:
                return FakeResult([{"national_morale": faction_morale[p["faction"]]}])
            if "UPDATE FACTIONS" in sql and "SET NATIONAL_MORALE" in sql:
                faction_morale[p["faction"]] = p["new_morale"]
                updates.append((p["new_morale"], p["faction"], p["before"]))
                return FakeResult([])
            return FakeResult([])

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_):
            pass

        def begin(self):
            return self

        async def commit(self):
            pass

    @asynccontextmanager
    async def factory():
        yield Session()

    orch = Orchestrator(factory)
    seen_events: list[tuple[str, dict]] = []

    async def fake_log(tick, phase, agent_id, event_type, detail):
        seen_events.append((event_type, detail))

    orch._log_tick = fake_log

    result = await orch._apply_public_mood_feedback(6)

    assert len(result) == 2
    assert faction_morale["blue_team"] == 100  # +4 then clamped
    assert faction_morale["red_team"] == 0     # -5 then clamped
    assert updates == [
        (100, "blue_team", 98),
        (0, "red_team", 2),
    ]
    assert [event for event, _ in seen_events] == [
        "public_mood_morale_applied",
        "public_mood_morale_applied",
    ]
