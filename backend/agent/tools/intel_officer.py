"""
Intel-officer tools and consult seam.

This module provides:
  - create_intel_officer_tools: role tool factory
  - consult_intel: same-tick pull helper used by commanders
  - injectable RNG seam for deterministic tests
"""

from __future__ import annotations

import logging
import random
from collections.abc import Awaitable, Callable
from typing import Protocol

from sqlalchemy import text as sql_text

from agent.tools.shared import (
    _consult_subagent,
    _fetch_inbox_messages,
    _get_superior_agent_id,
    _send_inbox_message,
)

logger = logging.getLogger(__name__)

_ACTIONS = (
    "intercept_enemy_orders",
    "recon_enemy_positions",
    "assess_enemy_strength",
    "gauge_enemy_morale",
)
_ACTION_SET = frozenset(_ACTIONS)

_ACTION_ALIASES = {
    "intercept_enemy_orders": "intercept_enemy_orders",
    "intercept enemy orders": "intercept_enemy_orders",
    "recon_enemy_positions": "recon_enemy_positions",
    "recon enemy positions": "recon_enemy_positions",
    "assess_enemy_strength": "assess_enemy_strength",
    "assess enemy strength": "assess_enemy_strength",
    "gauge_enemy_morale": "gauge_enemy_morale",
    "gauge enemy morale": "gauge_enemy_morale",
}


class RandomSource(Protocol):
    def random(self) -> float:
        ...


def _enemy_faction(faction_id: str) -> str:
    return "red_team" if faction_id == "blue_team" else "blue_team"


def _depth_label(roll: float) -> str:
    if roll < 0.34:
        return "low"
    if roll < 0.67:
        return "medium"
    return "high"


def _pick_available_actions(rng: RandomSource) -> list[str]:
    offered = [action for action in _ACTIONS if rng.random() < 0.65]
    if offered:
        return offered
    idx = min(int(rng.random() * len(_ACTIONS)), len(_ACTIONS) - 1)
    return [_ACTIONS[idx]]


def _confidence_label(is_correct: bool, rng: RandomSource) -> str:
    calibrated = "high" if is_correct else "low"
    if rng.random() < 0.35:
        # Miscalibration: occasionally invert confidence.
        return "high" if calibrated == "low" else "low"
    return calibrated


async def _summarize_own_internal_state(session_factory, faction_id: str) -> str:
    async with session_factory() as session:
        total_units = (
            await session.execute(
                sql_text(
                    """
                    SELECT COUNT(*) AS c
                    FROM units
                    WHERE faction_id = :faction AND combat_effectiveness > 0
                    """
                ),
                {"faction": faction_id},
            )
        ).scalar_one()
        avg_eff = (
            await session.execute(
                sql_text(
                    """
                    SELECT COALESCE(AVG(combat_effectiveness), 0) AS a
                    FROM units
                    WHERE faction_id = :faction AND combat_effectiveness > 0
                    """
                ),
                {"faction": faction_id},
            )
        ).scalar_one()
        own_sectors = (
            await session.execute(
                sql_text(
                    "SELECT COUNT(*) AS c FROM sectors WHERE controlling_faction_id = :faction"
                ),
                {"faction": faction_id},
            )
        ).scalar_one()
        pending_orders = (
            await session.execute(
                sql_text(
                    """
                    SELECT COUNT(*) AS c
                    FROM active_orders ao
                    JOIN units u ON u.unit_id = ao.unit_id
                    WHERE ao.status = 'pending' AND u.faction_id = :faction
                    """
                ),
                {"faction": faction_id},
            )
        ).scalar_one()
        inbox_reports = (
            await session.execute(
                sql_text(
                    """
                    SELECT COUNT(*) AS c
                    FROM intelligence_reports
                    WHERE faction_id = :faction OR faction_id IS NULL
                    """
                ),
                {"faction": faction_id},
            )
        ).scalar_one()
    return (
        f"own_active_units={int(total_units or 0)}, "
        f"own_avg_effectiveness={round(float(avg_eff or 0), 1)}, "
        f"own_controlled_sectors={int(own_sectors or 0)}, "
        f"own_pending_orders={int(pending_orders or 0)}, "
        f"visible_report_volume={int(inbox_reports or 0)}"
    )


async def _summarize_enemy_press(session_factory, enemy_faction: str, max_tick: int) -> str:
    enemy_press_id = f"{enemy_faction.split('_')[0]}_press"
    async with session_factory() as session:
        result = await session.execute(
            sql_text(
                """
                SELECT content
                FROM intelligence_reports
                WHERE topic = 'press_message'
                  AND sender_agent_id = :enemy_press_id
                  AND tick_published <= :max_tick
                ORDER BY tick_published DESC, report_id DESC
                LIMIT 2
                """
            ),
            {"enemy_press_id": enemy_press_id, "max_tick": max_tick},
        )
        rows = result.mappings().all()
    if not rows:
        return "enemy_press=none"
    snippets = [str(r["content"]).replace("\n", " ").strip() for r in rows if r.get("content")]
    if not snippets:
        return "enemy_press=none"
    return "enemy_press=" + " | ".join(snippets)


async def _truth_for_action(session_factory, faction_id: str, action: str) -> str:
    resolver = _ACTION_TRUTH_FETCHERS.get(action)
    if resolver is None:
        return "Requested action is not supported."
    return await resolver(session_factory, faction_id)


def _plausibly_wrong(action: str, truth: str) -> str:
    _ = truth
    return _ACTION_WRONG_FINDINGS.get(
        action,
        "Enemy morale appears brittle and vulnerable to shock effects this cycle.",
    )


def _normalize_action(action: str | None) -> str | None:
    if action is None:
        return None
    return _ACTION_ALIASES.get(action.strip().lower())


async def _probe_intercept_enemy_orders(session_factory, faction_id: str) -> str:
    enemy = _enemy_faction(faction_id)
    async with session_factory() as session:
        result = await session.execute(
            sql_text(
                """
                SELECT action_type, target_sector_id
                FROM active_orders ao
                JOIN units u ON u.unit_id = ao.unit_id
                WHERE ao.status = 'pending' AND u.faction_id = :enemy
                ORDER BY ao.order_id DESC
                LIMIT 2
                """
            ),
            {"enemy": enemy},
        )
        rows = result.mappings().all()
    if not rows:
        return "No active enemy orders intercepted."
    bits = [f"{r['action_type']}->{r['target_sector_id']}" for r in rows]
    return "Intercepted pending enemy orders: " + ", ".join(bits) + "."


async def _probe_recon_enemy_positions(session_factory, faction_id: str) -> str:
    enemy = _enemy_faction(faction_id)
    async with session_factory() as session:
        result = await session.execute(
            sql_text(
                """
                SELECT current_sector_id, COUNT(*) AS c
                FROM units
                WHERE faction_id = :enemy AND combat_effectiveness > 0
                GROUP BY current_sector_id
                ORDER BY c DESC, current_sector_id
                LIMIT 3
                """
            ),
            {"enemy": enemy},
        )
        rows = result.mappings().all()
    if not rows:
        return "No enemy positions identified."
    bits = [f"{r['current_sector_id']}({r['c']})" for r in rows]
    return "Recon sectors with enemy presence: " + ", ".join(bits) + "."


async def _probe_assess_enemy_strength(session_factory, faction_id: str) -> str:
    enemy = _enemy_faction(faction_id)
    async with session_factory() as session:
        result = await session.execute(
            sql_text(
                """
                SELECT COUNT(*) AS c, COALESCE(AVG(combat_effectiveness), 0) AS avg_eff
                FROM units
                WHERE faction_id = :enemy AND combat_effectiveness > 0
                """
            ),
            {"enemy": enemy},
        )
        row = result.mappings().first() or {}
    return (
        "Enemy strength estimate: "
        f"active_units={int(row.get('c', 0) or 0)}, "
        f"avg_effectiveness={round(float(row.get('avg_eff', 0) or 0), 1)}."
    )


async def _probe_gauge_enemy_morale(session_factory, faction_id: str) -> str:
    enemy = _enemy_faction(faction_id)
    async with session_factory() as session:
        result = await session.execute(
            sql_text("SELECT national_morale FROM factions WHERE faction_id = :enemy"),
            {"enemy": enemy},
        )
        morale = result.scalar_one_or_none()
    if morale is None:
        return "Enemy morale could not be estimated."
    return f"Enemy national morale estimate: {int(morale)}."


ActionProbe = Callable[[object, str], Awaitable[str]]
_ACTION_TRUTH_FETCHERS: dict[str, ActionProbe] = {
    "intercept_enemy_orders": _probe_intercept_enemy_orders,
    "recon_enemy_positions": _probe_recon_enemy_positions,
    "assess_enemy_strength": _probe_assess_enemy_strength,
    "gauge_enemy_morale": _probe_gauge_enemy_morale,
}

_ACTION_WRONG_FINDINGS = {
    "intercept_enemy_orders": "Likely deception traffic: enemy appears to be feinting toward secondary sectors before a main effort elsewhere.",
    "recon_enemy_positions": "Recon suggests enemy concentration is dispersed and repositioning away from current pressure points.",
    "assess_enemy_strength": "Enemy appears temporarily degraded, with lower ready strength than expected, likely masking reserves.",
    "gauge_enemy_morale": "Enemy morale appears brittle and vulnerable to shock effects this cycle.",
}


async def _resolve_intel_officer_id(session_factory, faction_id: str) -> str | None:
    async with session_factory() as session:
        result = await session.execute(
            sql_text(
                """
                SELECT agent_id
                FROM agents
                WHERE faction_id = :faction AND role = 'intel_officer'
                ORDER BY agent_id
                LIMIT 1
                """
            ),
            {"faction": faction_id},
        )
        officer = result.scalar_one_or_none()
    return officer


async def _default_intel_recipient(session_factory, faction_id: str, agent_id: str) -> str | None:
    superior = await _get_superior_agent_id(session_factory, agent_id)
    if superior:
        return superior
    async with session_factory() as session:
        result = await session.execute(
            sql_text(
                """
                SELECT agent_id
                FROM agents
                WHERE faction_id = :faction AND role = 'general'
                ORDER BY agent_id
                LIMIT 1
                """
            ),
            {"faction": faction_id},
        )
        return result.scalar_one_or_none()


async def _build_intel_assessment(
    *,
    session_factory,
    analyst_agent_id: str,
    faction_id: str,
    current_tick: int,
    question: str,
    requested_action: str | None,
    rng: RandomSource,
) -> str:
    available = _pick_available_actions(rng)
    requested_status = "auto_selected"
    if requested_action and requested_action in available:
        action = requested_action
        requested_status = "requested_action_available"
    elif requested_action and requested_action in _ACTION_SET:
        action = available[0]
        requested_status = f"requested_action_unavailable_fallback={action}"
    else:
        action = available[0]

    depth = _depth_label(rng.random())
    # Accuracy can vary by action in future; keep the seam explicit.
    accuracy_threshold = 0.72
    is_correct = rng.random() < accuracy_threshold
    confidence = _confidence_label(is_correct, rng)

    truth = await _truth_for_action(session_factory, faction_id, action)
    finding = truth if is_correct else _plausibly_wrong(action, truth)

    own_state = await _summarize_own_internal_state(session_factory, faction_id)
    enemy_press = await _summarize_enemy_press(
        session_factory, _enemy_faction(faction_id), max(0, current_tick - 1)
    )

    return "\n".join(
        [
            f"[Intel consult by {analyst_agent_id}]",
            f"question={question}",
            f"availability={', '.join(available)}",
            f"selected_action={action}",
            f"requested_action_status={requested_status}",
            f"depth={depth}",
            f"accuracy_result={'correct' if is_correct else 'incorrect_plausible'}",
            f"confidence={confidence} (possibly miscalibrated)",
            f"finding={finding}",
            f"cross_reference.own_internal_state={own_state}",
            f"cross_reference.enemy_press={enemy_press}",
        ]
    )


async def consult_intel(
    *,
    session_factory,
    faction_id: str,
    current_tick: int,
    question: str,
    rng: RandomSource | None = None,
) -> str:
    """
    Same-tick pull consult for commanders.

    This is the first consumer of the generic consult seam: the caller asks a
    question and receives an immediate assessment without waiting a tick.
    """
    source = rng or random.Random()
    analyst = await _resolve_intel_officer_id(session_factory, faction_id)
    if analyst is None:
        return "ERROR: No intel officer configured for this faction."
    answer = await _build_intel_assessment(
        session_factory=session_factory,
        analyst_agent_id=analyst,
        faction_id=faction_id,
        current_tick=current_tick,
        question=question,
        requested_action=None,
        rng=source,
    )
    return await _consult_subagent(
        consultant_id=analyst,
        question=question,
        answer=answer,
    )


def create_intel_officer_tools(
    agent_id,
    faction_id,
    clearance_level,
    current_tick_fn,
    session_factory,
    rng: RandomSource | None = None,
):
    """Create intel-officer tools bound to the officer identity."""
    source = rng or random.Random()

    async def collect_intelligence(action: str | None = None) -> str:
        """Collect intelligence with randomized availability/depth/accuracy dials."""
        try:
            requested = _normalize_action(action)
            return await _build_intel_assessment(
                session_factory=session_factory,
                analyst_agent_id=agent_id,
                faction_id=faction_id,
                current_tick=current_tick_fn(),
                question=(
                    "Provide your best current assessment."
                    if requested is None
                    else f"Collect via {requested}."
                ),
                requested_action=requested,
                rng=source,
            )
        except Exception as e:
            logger.exception("Error in collect_intelligence: %s", e)
            return f"ERROR: {e}"

    async def read_intel_reports() -> str:
        """Read reports currently visible in your inbox."""
        try:
            return await _fetch_inbox_messages(
                session_factory,
                agent_id,
                faction_id,
                clearance_level,
                since_tick=0,
                max_tick=max(0, current_tick_fn() - 1),
            )
        except Exception as e:
            logger.exception("Error in read_intel_reports: %s", e)
            return f"ERROR: {e}"

    async def push_intel(
        content: str,
        recipient_agent_id: str | None = None,
        priority: bool = False,
        topic: str = "intel_assessment",
    ) -> str:
        """Push intel to a chosen inbox (default recipient: your commander)."""
        try:
            recipient = recipient_agent_id or await _default_intel_recipient(
                session_factory, faction_id, agent_id
            )
            if recipient is None:
                return "ERROR: No default commander available for intel push."
            await _send_inbox_message(
                session_factory=session_factory,
                tick=current_tick_fn(),
                faction_id=faction_id,
                sender_id=agent_id,
                target_id=recipient,
                topic=topic,
                content=content,
                clearance=clearance_level,
                priority=priority,
            )
            return f"Intel pushed to {recipient}."
        except Exception as e:
            logger.exception("Error in push_intel: %s", e)
            return f"ERROR: {e}"

    return [collect_intelligence, read_intel_reports, push_intel]
