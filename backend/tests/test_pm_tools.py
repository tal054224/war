"""
PM-specific tool behaviors.

The PM commands its General(s) by id via issue_directive/request_situation_report.
Because a PM may command *several* generals (future org), the target must be one
of the PM's own subordinate generals — the tool validates against the live
chain of command rather than trusting whatever id the model emits.
"""

import pytest

from agent.tools.pm import create_pm_tools
from tests.conftest import make_session_factory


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
