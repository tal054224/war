"""
PM-specific tools.

PM Tools:
  - issue_directive: Send strategic orders to the theater general
  - read_intel_reports: Read available intelligence reports
  - consult_intel: Same-tick pull consultation with the intel officer
  - request_situation_report: Request a sitrep from a general
  - get_strategic_map: Faction-wide raw stats (territory %, morale, resources, readiness)
  - request_talks: Request diplomatic talks with the enemy PM (posts talk_request to their inbox)
  - accept_talks: Accept a talk request from the enemy PM (posts talk_accepted)
  - decline_talks: Decline a talk request from the enemy PM (posts talk_declined)
"""

import logging

from agent.tools.shared import (
    _fetch_inbox_messages,
    _get_enemy_pm_id,
    _get_pm_snapshot,
    _get_subordinates,
    _send_inbox_message,
    _write_tick_event,
)
from agent.tools.intel_officer import consult_intel as consult_intel_assessment

logger = logging.getLogger(__name__)


def create_pm_tools(
    agent_id, faction_id, clearance_level, current_tick_fn, session_factory, intel_rng=None
):
    """Create PM-specific tools bound to an agent's identity.

    intel_rng is an optional injected RNG source for deterministic consult_intel tests.
    """

    async def _resolve_general(target_id: str) -> tuple[bool, str]:
        """Validate that target_id is one of this PM's subordinate generals.

        Returns (ok, message). On failure the message lists the valid general
        ids so the model can correct itself. A PM may command several generals,
        so we check membership against the live roster rather than assuming one.
        """
        generals = await _get_subordinates(session_factory, agent_id, role="general")
        valid = {g["agent_id"] for g in generals}
        if target_id in valid:
            return True, ""
        return False, (
            f"ERROR: '{target_id}' is not one of your generals. "
            f"Your generals: {sorted(valid) or '(none)'}."
        )

    async def issue_directive(
        target_general_id: str, content: str, priority: bool = False
    ) -> str:
        """Issue a strategic directive to one of your theater generals."""
        try:
            ok, msg = await _resolve_general(target_general_id)
            if not ok:
                return msg
            await _send_inbox_message(
                session_factory,
                current_tick_fn(),
                faction_id,
                agent_id,
                target_general_id,
                "direct_order",
                content,
                priority=priority,
            )
            logger.info("PM %s issued directive to %s", agent_id, target_general_id)
            return f"Directive issued to {target_general_id}."
        except Exception as e:
            logger.exception("Error in issue_directive: %s", e)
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

    async def request_situation_report(
        general_id: str, priority: bool = False
    ) -> str:
        """Request a situation report from one of your theater generals."""
        try:
            ok, msg = await _resolve_general(general_id)
            if not ok:
                return msg
            await _send_inbox_message(
                session_factory,
                current_tick_fn(),
                faction_id,
                agent_id,
                general_id,
                "sitrep_request",
                "The PM requests a sitrep.",
                priority=priority,
            )
            return f"Situation report requested from {general_id}."
        except Exception as e:
            logger.exception("Error in request_situation_report: %s", e)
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

    async def get_strategic_map() -> str:
        """Get the faction-wide strategic picture: territory control %, morale/resources, overall readiness, and your general roster."""
        try:
            return await _get_pm_snapshot(session_factory, faction_id, agent_id=agent_id)
        except Exception as e:
            logger.exception("Error in get_strategic_map: %s", e)
            return f"ERROR: {e}"

    async def request_talks(opening_message: str) -> str:
        """Request diplomatic talks with the enemy PM.

        Posts a talk_request to the enemy PM's inbox and records a talk_requested
        event in the event stream. The enemy PM sees this on their next turn and
        may accept or decline. If accepted, talks run two ticks later (before the
        plan phase) so both PMs can act on the exchange's outcome.
        """
        try:
            enemy_pm_id = await _get_enemy_pm_id(session_factory, faction_id)
            if enemy_pm_id is None:
                return "ERROR: No enemy PM found to request talks with."
            tick = current_tick_fn()
            await _send_inbox_message(
                session_factory,
                tick,
                None,  # cross-faction: no faction filter
                agent_id,
                enemy_pm_id,
                "talk_request",
                opening_message,
                clearance=5,
            )
            await _write_tick_event(
                session_factory, tick, "diplomacy", agent_id, "talk_requested",
                {"requester_id": agent_id, "target_id": enemy_pm_id, "opening_message": opening_message[:200]},
            )
            logger.info("PM %s requested talks with %s", agent_id, enemy_pm_id)
            return f"Talk request sent to {enemy_pm_id}. They will respond on their next turn."
        except Exception as e:
            logger.exception("Error in request_talks: %s", e)
            return f"ERROR: {e}"

    async def accept_talks(from_pm_id: str) -> str:
        """Accept a diplomatic talk request from the enemy PM.

        Posts a talk_accepted message to the requester's inbox and records a
        diplomacy_accepted event. The orchestrator will detect this acceptance
        next tick and run the bounded exchange before the plan phase.
        """
        try:
            tick = current_tick_fn()
            await _send_inbox_message(
                session_factory,
                tick,
                None,  # cross-faction
                agent_id,
                from_pm_id,
                "talk_accepted",
                f"{agent_id} has accepted diplomatic talks.",
                clearance=5,
            )
            await _write_tick_event(
                session_factory, tick, "diplomacy", agent_id, "diplomacy_accepted",
                {"acceptor_id": agent_id, "requester_id": from_pm_id},
            )
            logger.info("PM %s accepted talks from %s", agent_id, from_pm_id)
            return f"Talks accepted. Notified {from_pm_id}."
        except Exception as e:
            logger.exception("Error in accept_talks: %s", e)
            return f"ERROR: {e}"

    async def decline_talks(from_pm_id: str) -> str:
        """Decline a diplomatic talk request from the enemy PM.

        Posts a talk_declined message to the requester's inbox and records a
        talk_declined event so spectators can follow the diplomacy.
        """
        try:
            tick = current_tick_fn()
            await _send_inbox_message(
                session_factory,
                tick,
                None,  # cross-faction
                agent_id,
                from_pm_id,
                "talk_declined",
                f"{agent_id} has declined diplomatic talks.",
                clearance=5,
            )
            await _write_tick_event(
                session_factory, tick, "diplomacy", agent_id, "talk_declined",
                {"decliner_id": agent_id, "requester_id": from_pm_id},
            )
            logger.info("PM %s declined talks from %s", agent_id, from_pm_id)
            return f"Talks declined. Notified {from_pm_id}."
        except Exception as e:
            logger.exception("Error in decline_talks: %s", e)
            return f"ERROR: {e}"

    return [
        issue_directive,
        read_intel_reports,
        consult_intel,
        request_situation_report,
        get_strategic_map,
        request_talks,
        accept_talks,
        decline_talks,
    ]
