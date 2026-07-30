"""
Theater-General-specific tools.

General (theater) Tools — no direct unit control:
  - get_strategic_map: Faction-wide aggregate view (territory %, per-front rollup)
  - assign_objective: Task a battalion commander with an objective
  - read_directives: Read directives from the PM
  - read_intel_reports: Read available intelligence reports
  - consult_intel: Same-tick pull consultation with the intel officer
  - send_situation_report: Send a sitrep up to the PM
"""

import logging

from sqlalchemy import text as sql_text

from agent.tools.shared import (
    _fetch_inbox_messages,
    _get_general_snapshot,
    _get_superior_agent_id,
    _send_inbox_message,
)
from agent.tools.intel_officer import consult_intel as consult_intel_assessment

logger = logging.getLogger(__name__)


def create_general_tools(
    agent_id, faction_id, clearance_level, current_tick_fn, session_factory, intel_rng=None
):
    """
    Create theater-General-specific tools bound to an agent's identity.

    Generals do NOT command units directly — they set intent for their
    battalion commanders via assign_objective().
    intel_rng is an optional injected RNG source for deterministic consult_intel tests.
    """

    async def get_strategic_map() -> str:
        """Get the faction-wide strategic picture: territory control %, morale/resources, and per-front rollup."""
        try:
            return await _get_general_snapshot(session_factory, faction_id)
        except Exception as e:
            logger.exception("Error in get_strategic_map: %s", e)
            return f"ERROR: {e}"

    async def assign_objective(
        battalion_cmdr_id: str, content: str, priority: bool = False
    ) -> str:
        """Assign an objective to one of your battalion commanders."""
        try:
            async with session_factory() as session:
                subordinate = (
                    await session.execute(
                        sql_text("""
                            SELECT agent_id FROM agents
                            WHERE agent_id = :bid AND superior_agent_id = :general
                        """),
                        {"bid": battalion_cmdr_id, "general": agent_id},
                    )
                ).scalar_one_or_none()
            if not subordinate:
                return f"ERROR: '{battalion_cmdr_id}' is not one of your battalion commanders."

            await _send_inbox_message(
                session_factory,
                current_tick_fn(),
                faction_id,
                agent_id,
                battalion_cmdr_id,
                "direct_order",
                content,
                priority=priority,
            )
            logger.info("General %s assigned objective to %s", agent_id, battalion_cmdr_id)
            return f"Objective assigned to {battalion_cmdr_id}."
        except Exception as e:
            logger.exception("Error in assign_objective: %s", e)
            return f"ERROR: {e}"

    async def read_directives() -> str:
        """Read directives addressed to you from the PM."""
        try:
            return await _fetch_inbox_messages(
                session_factory,
                agent_id,
                faction_id,
                clearance_level,
                0,
                filter_target=True,
                max_tick=max(0, current_tick_fn() - 1),
            )
        except Exception as e:
            logger.exception("Error in read_directives: %s", e)
            return f"ERROR: {e}"

    async def read_intel_reports() -> str:
        """Read all available intelligence reports."""
        try:
            return await _fetch_inbox_messages(
                session_factory,
                agent_id,
                faction_id,
                clearance_level,
                0,
                max_tick=max(0, current_tick_fn() - 1),
            )
        except Exception as e:
            logger.exception("Error in read_intel_reports: %s", e)
            return f"ERROR: {e}"

    async def send_situation_report(content: str, priority: bool = False) -> str:
        """Send a sitrep up to the PM."""
        try:
            superior = await _get_superior_agent_id(session_factory, agent_id)
            if not superior:
                return "ERROR: No PM found in your chain of command."
            await _send_inbox_message(
                session_factory,
                current_tick_fn(),
                faction_id,
                agent_id,
                superior,
                "sitrep",
                content,
                priority=priority,
            )
            return "Sitrep sent to PM."
        except Exception as e:
            logger.exception("Error in send_situation_report: %s", e)
            return f"ERROR: {e}"

    async def consult_intel(question: str) -> str:
        """Consult your faction intel officer synchronously and get a same-tick assessment."""
        try:
            return await consult_intel_assessment(
                session_factory=session_factory,
                faction_id=faction_id,
                current_tick=current_tick_fn(),
                question=question,
                rng=intel_rng,
            )
        except Exception as e:
            logger.exception("Error in consult_intel: %s", e)
            return f"ERROR: {e}"

    return [
        get_strategic_map,
        assign_objective,
        read_directives,
        read_intel_reports,
        consult_intel,
        send_situation_report,
    ]
