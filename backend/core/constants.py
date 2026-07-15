"""
Shared simulation constants used by both the orchestrator (combat resolution)
and agent tools (map intelligence rendering). Kept dependency-free to avoid
circular imports between core.orchestrator and agent.tools.
"""

# Terrain defense bonus multipliers used in combat resolution and map rendering.
TERRAIN_DEFENSE_BONUS = {
    "plains": 1.0,
    "hills": 1.15,
    "mountains": 1.3,
    "forest": 1.2,
    "urban": 1.25,
    "desert": 1.0,
    "swamp": 1.1,
}

# Rock-paper-scissors: attacker_type -> defender_type -> modifier
# > 1.0 means attacker has advantage
UNIT_TYPE_MATCHUP = {
    "armor": {"infantry": 1.3, "artillery": 0.7, "armor": 1.0},
    "infantry": {"artillery": 1.3, "armor": 0.7, "infantry": 1.0},
    "artillery": {"armor": 1.3, "infantry": 0.7, "artillery": 1.0},
}
