import pytest

from agent.agent import WarAgent


@pytest.mark.parametrize(
    ("agent_id", "role", "must_include"),
    [
        ("blue_general", "general", "IDF doctrine"),
        ("blue_batt_north", "battalion_cmdr", "IDF doctrine"),
        ("blue_batt_south", "battalion_cmdr", "IDF doctrine"),
        ("blue_intel_officer", "intel_officer", "IDF doctrine"),
        ("red_general", "general", "Hamas doctrine"),
        ("red_batt_north", "battalion_cmdr", "Hamas doctrine"),
        ("red_batt_south", "battalion_cmdr", "Hamas doctrine"),
        ("red_intel_officer", "intel_officer", "Hamas doctrine"),
    ],
)
def test_load_prompt_layers_expected_persona_for_ground_command(agent_id, role, must_include):
    agent = WarAgent.__new__(WarAgent)
    prompt = agent._load_prompt(role, agent_id)
    assert must_include in prompt


def test_blue_ground_personas_do_not_include_red_doctrine():
    agent = WarAgent.__new__(WarAgent)
    blue_general_prompt = agent._load_prompt("general", "blue_general")
    blue_batt_prompt = agent._load_prompt("battalion_cmdr", "blue_batt_north")

    assert "Hamas doctrine" not in blue_general_prompt
    assert "Hamas doctrine" not in blue_batt_prompt


def test_red_ground_personas_do_not_include_blue_doctrine():
    agent = WarAgent.__new__(WarAgent)
    red_general_prompt = agent._load_prompt("general", "red_general")
    red_batt_prompt = agent._load_prompt("battalion_cmdr", "red_batt_north")

    assert "IDF doctrine" not in red_general_prompt
    assert "IDF doctrine" not in red_batt_prompt


def test_agents_without_persona_file_are_unaffected():
    agent = WarAgent.__new__(WarAgent)
    base_general_prompt = agent._load_prompt("general", None)

    assert agent._load_prompt("general", "no_such_agent") == base_general_prompt
