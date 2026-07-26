"""
Role-specific tools for war simulation agents.

Tools are plain async functions that get registered with ADK agents.
They interact with the database through an async session factory,
scoped to the agent's identity and current tick via closures.

Chain of command: battalion_cmdr -> general (theater) -> pm

Each role's tool factory lives in its own module:
  - pm.py: create_pm_tools
  - general.py: create_general_tools (theater command, no direct unit control)
  - battalion.py: create_battalion_tools (tactical, local)
  - intel_officer.py: create_intel_officer_tools (randomized collection + consult/push)
  - press.py: create_press_tools (public info ecosystem)
  - common_people.py: create_common_people_tools (public mood signal)
  - shared.py: intel-report messaging, chain-of-command lookup, strategic snapshot

Re-exported here so callers can `from agent.tools import create_pm_tools, ...`.
"""

from agent.tools.battalion import create_battalion_tools
from agent.tools.common_people import create_common_people_tools
from agent.tools.general import create_general_tools
from agent.tools.intel_officer import create_intel_officer_tools
from agent.tools.pm import create_pm_tools
from agent.tools.press import create_press_tools

__all__ = [
    "create_pm_tools",
    "create_general_tools",
    "create_battalion_tools",
    "create_intel_officer_tools",
    "create_press_tools",
    "create_common_people_tools",
]
