"""
PM-specific tool behaviors.

The PM commands its General(s) by id via issue_directive/request_situation_report.
Because a PM may command *several* generals (future org), the target must be one
of the PM's own subordinate generals — the tool validates against the live
chain of command rather than trusting whatever id the model emits.
"""

import pytest

from agent.tools.pm import create_pm_tools
from tests.conftest import FakeResult, make_session_factory


def _pm_tools(factory):
    tools = create_pm_tools(
        agent_id="blue_pm",
        faction_id="blue_team",
        clearance_level=5,
        current_tick_fn=lambda: 1,
        session_factory=factory,
    )
    by_name = {t.__name__: t for t in tools}
    return by_name


@pytest.mark.asyncio
async def test_issue_directive_rejects_a_non_subordinate_target():
    factory = make_session_factory({
        "SUPERIOR_AGENT_ID": [
            {"agent_id": "blue_general", "name": "General Eisenhower", "role": "general"},
        ],
    })
    issue_directive = _pm_tools(factory)["issue_directive"]

    result = await issue_directive("blue_batt_north", "Hold the line.")

    assert result.startswith("ERROR")
    assert "blue_general" in result  # tells the model who its valid generals are


@pytest.mark.asyncio
async def test_issue_directive_accepts_a_subordinate_general():
    factory = make_session_factory({
        "SUPERIOR_AGENT_ID": [
            {"agent_id": "blue_general", "name": "General Eisenhower", "role": "general"},
        ],
    })
    issue_directive = _pm_tools(factory)["issue_directive"]

    result = await issue_directive("blue_general", "Push north aggressively.")

    assert result == "Directive issued to blue_general."


@pytest.mark.asyncio
async def test_request_situation_report_rejects_a_non_subordinate_target():
    factory = make_session_factory({
        "SUPERIOR_AGENT_ID": [
            {"agent_id": "blue_general", "name": "General Eisenhower", "role": "general"},
        ],
    })
    request_situation_report = _pm_tools(factory)["request_situation_report"]

    result = await request_situation_report("red_general")

    assert result.startswith("ERROR")


class _FixedRng:
    def __init__(self, values: list[float]):
        self._values = values
        self._i = 0

    def random(self) -> float:
        if self._i >= len(self._values):
            return 0.0
        v = self._values[self._i]
        self._i += 1
        return v


@pytest.mark.asyncio
async def test_consult_intel_returns_same_tick_assessment():
    class Session:
        async def execute(self, stmt, params=None):
            sql = str(stmt).upper()
            if "ROLE = 'INTEL_OFFICER'" in sql:
                return FakeResult([{"agent_id": "blue_intel_officer"}])
            if "COUNT(*) AS C" in sql and "FROM ACTIVE_ORDERS" in sql:
                return FakeResult([{"c": 1}])
            if "FROM ACTIVE_ORDERS" in sql:
                return FakeResult([{"action_type": "attack", "target_sector_id": "no_mans_land_north"}])
            if "AVG(COMBAT_EFFECTIVENESS)" in sql:
                return FakeResult([{"a": 72.0}])
            if "COUNT(*) AS C" in sql and "FROM UNITS" in sql and "COMBAT_EFFECTIVENESS > 0" in sql:
                return FakeResult([{"c": 5}])
            if "COUNT(*) AS C FROM SECTORS" in sql:
                return FakeResult([{"c": 8}])
            if "COUNT(*) AS C" in sql and "FROM INTELLIGENCE_REPORTS" in sql:
                return FakeResult([{"c": 4}])
            if "TOPIC = 'PRESS_MESSAGE'" in sql:
                return FakeResult([{"content": "Enemy press frames this as defensive."}])
            return FakeResult([])

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_):
            pass

        def begin(self):
            return self

    from contextlib import asynccontextmanager

    @asynccontextmanager
    async def factory():
        yield Session()

    tools = {
        t.__name__: t
        for t in create_pm_tools(
            agent_id="blue_pm",
            faction_id="blue_team",
            clearance_level=5,
            current_tick_fn=lambda: 9,
            session_factory=factory,
            intel_rng=_FixedRng([0.1, 0.9, 0.9, 0.9, 0.5, 0.2, 0.9]),
        )
    }

    result = await tools["consult_intel"]("Where is enemy pressure highest right now?")

    assert "[CONSULT consultant=blue_intel_officer]" in result
    assert "question=Where is enemy pressure highest right now?" in result
    assert "answer=[Intel consult by blue_intel_officer]" in result


# ---------------------------------------------------------------------------
# Diplomacy tools
# ---------------------------------------------------------------------------

def _pm_tools_with_rows(rows_by_keyword, agent_id="blue_pm", faction_id="blue_team"):
    factory = make_session_factory(rows_by_keyword)
    tools = create_pm_tools(
        agent_id=agent_id,
        faction_id=faction_id,
        clearance_level=5,
        current_tick_fn=lambda: 3,
        session_factory=factory,
    )
    return {t.__name__: t for t in tools}


@pytest.mark.asyncio
async def test_request_talks_sends_talk_request_to_enemy_pm():
    """request_talks should post a talk_request to the enemy PM's inbox."""
    tools = _pm_tools_with_rows({
        "role = 'pm' AND faction_id": [{"agent_id": "red_pm"}],
    })

    result = await tools["request_talks"]("Let us negotiate a ceasefire.")

    assert "red_pm" in result
    assert "request" in result.lower()


@pytest.mark.asyncio
async def test_request_talks_returns_error_when_no_enemy_pm_found():
    """request_talks should return an error if no enemy PM exists in the DB."""
    tools = _pm_tools_with_rows({
        "role = 'pm' AND faction_id": [],
    })

    result = await tools["request_talks"]("Let us negotiate.")

    assert result.startswith("ERROR")


@pytest.mark.asyncio
async def test_accept_talks_posts_acceptance_to_requesting_pm():
    """accept_talks should post a talk_accepted message to the requester's inbox."""
    tools = _pm_tools_with_rows({})

    result = await tools["accept_talks"]("blue_pm")

    assert "accepted" in result.lower()
    assert "blue_pm" in result


@pytest.mark.asyncio
async def test_decline_talks_posts_decline_to_requesting_pm():
    """decline_talks should post a talk_declined message to the requester's inbox."""
    tools = _pm_tools_with_rows({})

    result = await tools["decline_talks"]("blue_pm")

    assert "declined" in result.lower()
    assert "blue_pm" in result


# ---------------------------------------------------------------------------
# Event emission from diplomacy tools (via _write_tick_event)
# ---------------------------------------------------------------------------

def _make_tracking_factory(rows_by_keyword: dict):
    """Factory that records all SQL executed across all sessions."""
    from contextlib import asynccontextmanager
    from tests.conftest import FakeSession

    executed: list[str] = []

    @asynccontextmanager
    async def factory():
        session = FakeSession(rows_by_keyword)
        yield session
        executed.extend(session._executed)

    return factory, executed


@pytest.mark.asyncio
async def test_request_talks_emits_talk_requested_event():
    """request_talks writes a talk_requested event to tick_log."""
    factory, executed = _make_tracking_factory({
        "role = 'pm' AND faction_id": [{"agent_id": "red_pm"}],
    })
    tools = {
        t.__name__: t
        for t in create_pm_tools(
            agent_id="blue_pm", faction_id="blue_team", clearance_level=5,
            current_tick_fn=lambda: 5, session_factory=factory,
        )
    }

    await tools["request_talks"]("Let us talk.")

    assert any("tick_log" in sql.lower() for sql in executed)


@pytest.mark.asyncio
async def test_accept_talks_emits_diplomacy_accepted_event():
    """accept_talks writes a diplomacy_accepted event to tick_log."""
    factory, executed = _make_tracking_factory({})
    tools = {
        t.__name__: t
        for t in create_pm_tools(
            agent_id="red_pm", faction_id="red_team", clearance_level=5,
            current_tick_fn=lambda: 5, session_factory=factory,
        )
    }

    await tools["accept_talks"]("blue_pm")

    assert any("tick_log" in sql.lower() for sql in executed)


@pytest.mark.asyncio
async def test_decline_talks_emits_talk_declined_event():
    """decline_talks writes a talk_declined event to tick_log."""
    factory, executed = _make_tracking_factory({})
    tools = {
        t.__name__: t
        for t in create_pm_tools(
            agent_id="red_pm", faction_id="red_team", clearance_level=5,
            current_tick_fn=lambda: 5, session_factory=factory,
        )
    }

    await tools["decline_talks"]("blue_pm")

    assert any("tick_log" in sql.lower() for sql in executed)
