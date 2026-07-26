"""
Seam 1 — Orchestrator plan-phase agent step (issue #18).

The plan phase no longer hardcodes a PM→General→Battalion pipeline. Instead,
every loaded agent runs once per tick as one concurrent agent-step.
"""

from core.orchestrator import Orchestrator

from .conftest import make_session_factory


class _StubAgent:
    def __init__(self, agent_id: str, role: str, name: str = "Stub", faction_id: str = "blue_team"):
        self.agent_id = agent_id
        self.role = role
        self.name = name
        self.faction_id = faction_id


async def test_phase_plan_runs_every_loaded_agent_once_per_tick():
    orch = Orchestrator(make_session_factory({}))
    orch._agents = {
        "blue_pm": _StubAgent("blue_pm", "pm", "Blue PM"),
        "blue_general": _StubAgent("blue_general", "general", "Blue General"),
        "blue_batt_north": _StubAgent("blue_batt_north", "battalion_cmdr", "Blue North"),
        "blue_intel_officer": _StubAgent("blue_intel_officer", "intel_officer", "Blue Intel"),
        "blue_press": _StubAgent("blue_press", "press", "Blue Press"),
        "red_press": _StubAgent("red_press", "press", "Red Press"),
    }

    seen: list[str] = []

    async def fake_run(agent, _context, _tick):
        seen.append(agent.agent_id)
        return f"{agent.agent_id} OK"

    orch._run_agent_safe = fake_run

    results = await orch._phase_plan(3)

    assert set(results) == set(orch._agents)
    assert set(seen) == set(orch._agents)


def test_build_plan_context_is_role_specific_for_supported_roles():
    orch = Orchestrator(make_session_factory({}))

    pm_context = orch._build_plan_context(_StubAgent("blue_pm", "pm", "Blue PM"), 2)
    general_context = orch._build_plan_context(_StubAgent("blue_general", "general", "Blue General"), 2)
    batt_context = orch._build_plan_context(_StubAgent("blue_batt_north", "battalion_cmdr", "Blue North"), 2)
    press_context = orch._build_plan_context(_StubAgent("blue_press", "press", "Blue Press"), 2)
    people_context = orch._build_plan_context(_StubAgent("blue_people", "common_people", "Blue People"), 2)
    intel_context = orch._build_plan_context(_StubAgent("blue_intel_officer", "intel_officer", "Blue Intel"), 2)

    assert "Prime Minister" in pm_context
    assert "theater commander" in general_context
    assert "local tactical map" in batt_context
    assert "press voice" in press_context
    assert "public mood" in people_context
    assert "intelligence officer" in intel_context
