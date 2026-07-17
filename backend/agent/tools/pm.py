"""
PM-specific tools.

PM Tools:
  - issue_directive: Send strategic orders to the theater general
  - read_intel_reports: Read available intelligence reports
  - request_situation_report: Request a sitrep from a general
  - get_strategic_map: Faction-wide aggregate view (territory %, per-front rollup)
"""

import logging

from agent.tools.shared import (
    _fetch_intel_reports,
    _get_strategic_snapshot,
    _send_intel_report,
)

logger = logging.getLogger(__name__)


def create_pm_tools(
    agent_id, faction_id, clearance_level, current_tick_fn, session_factory
):
    """Create PM-specific tools bound to an agent's identity."""

    async def issue_directive(target_general_id: str, content: str) -> str:
        """Issue a strategic directive to the theater general."""
        try:
            await _send_intel_report(
                session_factory,
                current_tick_fn(),
                faction_id,
                agent_id,
                target_general_id,
                "direct_order",
                content,
            )
            logger.info("PM %s issued directive to %s", agent_id, target_general_id)
            return f"Directive issued to {target_general_id}."
        except Exception as e:
            logger.exception("Error in issue_directive: %s", e)
            return f"ERROR: {e}"

    async def read_intel_reports() -> str:
        """Read all available intelligence reports."""
        try:
            return await _fetch_intel_reports(
                session_factory,
                agent_id,
                faction_id,
                clearance_level,
                max(0, current_tick_fn() - 1),
            )
        except Exception as e:
            logger.exception("Error in read_intel_reports: %s", e)
            return f"ERROR: {e}"

    async def request_situation_report(general_id: str) -> str:
        """Request a situation report from the theater general."""
        try:
            await _send_intel_report(
                session_factory,
                current_tick_fn(),
                faction_id,
                agent_id,
                general_id,
                "sitrep_request",
                "The PM requests a sitrep.",
            )
            return f"Situation report requested from {general_id}."
        except Exception as e:
            logger.exception("Error in request_situation_report: %s", e)
            return f"ERROR: {e}"

    async def get_strategic_map() -> str:
        """Get the faction-wide strategic picture: territory control %, morale/resources, and overall readiness."""
        try:
            return await _get_strategic_snapshot(
                session_factory, faction_id, include_battalions=False
            )
        except Exception as e:
            logger.exception("Error in get_strategic_map: %s", e)
            return f"ERROR: {e}"

    return [issue_directive, read_intel_reports, request_situation_report, get_strategic_map]
