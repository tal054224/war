"""
Shared helpers used across role-specific tool modules (pm.py, general.py, battalion.py).

Keeps the intel-report messaging primitives, chain-of-command lookup, and the
faction-wide strategic snapshot (used by both PM and General) in one place so
each role's tool module only contains what's unique to that role.
"""

import json
from datetime import datetime, timezone

from sqlalchemy import text as sql_text


async def _write_tick_event(
    session_factory,
    tick: int,
    phase: str,
    agent_id: str | None,
    event_type: str,
    detail: dict,
) -> None:
    """
    Write a structured event directly to tick_log from within a tool.

    Tools have session_factory and current_tick but not the Orchestrator's
    _log_tick (which also broadcasts over WebSocket). This helper writes the
    persistent event record only; live broadcast is skipped.
    The event still appears in the event stream / timeline replay.
    """
    async with session_factory() as session:
        await session.execute(
            sql_text("""
                INSERT INTO tick_log (tick, phase, agent_id, event_type, detail, created_at)
                VALUES (:tick, :phase, :agent, :etype, :detail, :now)
            """),
            {
                "tick": tick,
                "phase": phase,
                "agent": agent_id,
                "etype": event_type,
                "detail": json.dumps(detail),
                "now": datetime.now(timezone.utc).replace(tzinfo=None),
            },
        )
        await session.commit()


async def _send_inbox_message(
    session_factory,
    tick,
    faction_id,
    sender_id,
    target_id,
    topic,
    content,
    clearance=3,
    priority=False,
):
    """Helper to send a targeted message to an agent inbox.

    Idempotent per (tick, faction, sender, target, topic): re-publishing the
    same kind of report for the same tick REPLACES the earlier one instead of
    appending a duplicate. This matters because a malformed-function-call retry
    re-runs the whole agent turn, so tool calls that already committed in the
    failed attempt execute a second time (see agent.run). Mirrors issue_order's
    cancel-then-insert pattern for unit orders.
    """
    async with session_factory() as session:
        async with session.begin():
            await session.execute(
                sql_text("""
                    DELETE FROM intelligence_reports
                    WHERE tick_published = :tick
                      AND ((faction_id = :faction) OR (faction_id IS NULL AND :faction IS NULL))
                      AND ((sender_agent_id = :sender) OR (sender_agent_id IS NULL AND :sender IS NULL))
                      AND ((target_agent_id = :target) OR (target_agent_id IS NULL AND :target IS NULL))
                      AND topic = :topic
                """),
                {
                    "tick": tick,
                    "faction": faction_id,
                    "sender": sender_id,
                    "target": target_id,
                    "topic": topic,
                },
            )
            await session.execute(
                sql_text("""
                    INSERT INTO intelligence_reports
                        (tick_published, classification_level, faction_id,
                         sender_agent_id, target_agent_id, topic, content, is_priority)
                    VALUES (:tick, :clearance, :faction, :sender, :target, :topic, :content, :priority)
                """),
                {
                    "tick": tick,
                    "clearance": clearance,
                    "faction": faction_id,
                    "sender": sender_id,
                    "target": target_id,
                    "topic": topic,
                    "content": content,
                    "priority": priority,
                },
            )


async def _fetch_inbox_messages(
    session_factory,
    agent_id,
    faction_id,
    clearance,
    since_tick,
    filter_target=False,
    max_tick=None,
):
    """Helper to fetch and format inbox messages visible to an agent."""
    query = """
        SELECT report_id, tick_published, sender_agent_id, topic, content, is_priority
        FROM intelligence_reports
        WHERE classification_level <= :clearance AND tick_published >= :since_tick
    """
    params = {
        "faction": faction_id,
        "clearance": clearance,
        "since_tick": since_tick,
        "agent": agent_id,
    }
    if max_tick is not None:
        query += " AND tick_published <= :max_tick"
        params["max_tick"] = max_tick
    if filter_target:
        query += " AND target_agent_id = :agent"
    else:
        query += " AND (faction_id = :faction OR faction_id IS NULL) AND (target_agent_id = :agent OR target_agent_id IS NULL)"

    async with session_factory() as session:
        result = await session.execute(
            sql_text(query + " ORDER BY is_priority DESC, tick_published DESC, report_id DESC"), params
        )
        rows = result.mappings().all()

    if not rows:
        return "No intelligence reports available."
    return "\n\n---\n\n".join(
        [
            f"[Tick {r['tick_published']}] From: {r['sender_agent_id'] or 'SYSTEM'}"
            f" | Topic: {r['topic']}"
            f"{' | PRIORITY: urgent' if r.get('is_priority') else ''}\n{r['content']}"
            for r in rows
        ]
    )


async def _fetch_urgent_same_tick_messages(
    session_factory,
    *,
    agent_id: str,
    clearance: int,
    tick: int,
) -> str:
    """
    Fetch priority messages sent to ``agent_id`` at exactly ``tick``, formatted
    for injection into an interrupt briefing.

    Returns the formatted block (same format as _fetch_inbox_messages) or ""
    when there are no urgent same-tick messages for this agent.
    """
    async with session_factory() as session:
        result = await session.execute(
            sql_text("""
                SELECT report_id, tick_published, sender_agent_id, topic, content
                FROM intelligence_reports
                WHERE is_priority = true
                  AND tick_published = :tick
                  AND target_agent_id = :agent
                  AND classification_level <= :clearance
                ORDER BY report_id DESC
            """),
            {"tick": tick, "agent": agent_id, "clearance": clearance},
        )
        rows = result.mappings().all()

    if not rows:
        return ""
    return "\n\n---\n\n".join(
        [
            f"[Tick {r['tick_published']}] From: {r['sender_agent_id'] or 'SYSTEM'}"
            f" | Topic: {r['topic']}"
            f" | PRIORITY: urgent\n{r['content']}"
            for r in rows
        ]
    )



async def _send_intel_report(
    session_factory, tick, faction_id, sender_id, target_id, topic, content, clearance=3, priority=False
):
    """Backward-compatible wrapper over the inbox abstraction."""
    await _send_inbox_message(
        session_factory=session_factory,
        tick=tick,
        faction_id=faction_id,
        sender_id=sender_id,
        target_id=target_id,
        topic=topic,
        content=content,
        clearance=clearance,
        priority=priority,
    )


async def _fetch_intel_reports(
    session_factory,
    agent_id,
    faction_id,
    clearance,
    since_tick,
    filter_target=False,
    max_tick=None,
):
    """Backward-compatible wrapper over the inbox abstraction."""
    return await _fetch_inbox_messages(
        session_factory=session_factory,
        agent_id=agent_id,
        faction_id=faction_id,
        clearance=clearance,
        since_tick=since_tick,
        filter_target=filter_target,
        max_tick=max_tick,
    )


async def _consult_subagent(
    consultant_id: str,
    question: str,
    answer: str,
) -> str:
    """
    Generic synchronous consult seam.

    Callers provide the consultant identity and a same-tick answer payload,
    then receive a normalized consult envelope.
    """
    return "\n".join(
        [
            f"[CONSULT consultant={consultant_id}]",
            f"question={question}",
            f"answer={answer}",
        ]
    )


async def _get_superior_agent_id(session_factory, agent_id) -> str | None:
    """Resolve the agent's superior in the chain of command (battalion_cmdr -> general -> pm)."""
    async with session_factory() as session:
        result = await session.execute(
            sql_text("SELECT superior_agent_id FROM agents WHERE agent_id = :aid"),
            {"aid": agent_id},
        )
        return result.scalar_one_or_none()


async def _get_enemy_pm_id(session_factory, own_faction_id: str) -> str | None:
    """Return the agent_id of the enemy faction's PM, or None if not found."""
    async with session_factory() as session:
        result = await session.execute(
            sql_text(
                "SELECT agent_id FROM agents"
                " WHERE role = 'pm' AND faction_id != :faction"
                " LIMIT 1"
            ),
            {"faction": own_faction_id},
        )
        return result.scalar_one_or_none()


async def _get_subordinates(session_factory, superior_agent_id, role: str | None = None):
    """
    Resolve the agents directly commanded by ``superior_agent_id`` (downward
    chain-of-command lookup — the mirror of _get_superior_agent_id).

    Optional ``role`` filters to a tier (e.g. 'general' for a PM, 'battalion_cmdr'
    for a General). Returns a list of {agent_id, name, role} mappings ordered by
    id; callers must NOT assume a single subordinate — a PM may command several
    generals and a General several battalion commanders.
    """
    query = "SELECT agent_id, name, role FROM agents WHERE superior_agent_id = :sid"
    params: dict = {"sid": superior_agent_id}
    if role is not None:
        query += " AND role = :role"
        params["role"] = role
    query += " ORDER BY agent_id"
    async with session_factory() as session:
        result = await session.execute(sql_text(query), params)
        return result.mappings().all()


async def _get_pm_snapshot(session_factory, faction_id, agent_id: str | None = None) -> str:
    """
    PM's theater view: raw, faction-wide stats only (territory %, morale,
    resources, total active units, overall readiness). Deliberately does NOT
    name battalion commanders — the PM commands its General(s), not the
    battalions, and exposing battalion_cmdr ids led the PM to try to command
    them directly.

    When ``agent_id`` is given, appends a COMMAND ROSTER naming the PM's own
    subordinate generals by id so it knows exactly who to issue directives to
    (scales to several generals).

    Kept as a separate function from the General's snapshot: today they share the
    aggregate stats, but the two roles' strategic pictures are expected to
    diverge (the PM will get national/political/economic framing, the General
    operational detail), so they own distinct seams.
    """
    base = await _build_strategic_snapshot(session_factory, faction_id, include_battalions=False)
    if agent_id is None:
        return base
    generals = await _get_subordinates(session_factory, agent_id, role="general")
    if not generals:
        return base
    lines = [base, "", "YOUR GENERALS (issue directives to these ids):"]
    for g in generals:
        lines.append(f"  • general_id={g['agent_id']} name={g['name']}")
    return "\n".join(lines)


async def _get_general_snapshot(session_factory, faction_id) -> str:
    """
    General's theater view: the faction-wide aggregate stats PLUS a per-front
    rollup naming each battalion commander (sectors held, contested borders,
    readiness, enemy pressure) so the General can task them via assign_objective.

    Separate from the PM's snapshot (see _get_pm_snapshot) so the two can diverge.
    """
    return await _build_strategic_snapshot(session_factory, faction_id, include_battalions=True)


async def _build_strategic_snapshot(session_factory, faction_id, include_battalions: bool = True) -> str:
    """
    Shared builder for the theater-level snapshot. Prefer the role-specific
    wrappers (_get_pm_snapshot / _get_general_snapshot) at call sites — this
    exists only to avoid duplicating the aggregate-stats + per-front SQL while
    the two roles' views still overlap.
    """
    enemy_faction = "red_team" if faction_id == "blue_team" else "blue_team"

    async with session_factory() as session:
        total_sectors = (
            await session.execute(sql_text("SELECT COUNT(*) FROM sectors"))
        ).scalar_one()
        own_sectors = (
            await session.execute(
                sql_text("SELECT COUNT(*) FROM sectors WHERE controlling_faction_id = :f"),
                {"f": faction_id},
            )
        ).scalar_one()
        enemy_sectors = (
            await session.execute(
                sql_text("SELECT COUNT(*) FROM sectors WHERE controlling_faction_id = :f"),
                {"f": enemy_faction},
            )
        ).scalar_one()

        faction_info = (
            (
                await session.execute(
                    sql_text("SELECT national_morale, resource_points FROM factions WHERE faction_id = :f"),
                    {"f": faction_id},
                )
            )
            .mappings()
            .first()
        )

        all_units = (
            (
                await session.execute(
                    sql_text("""
                        SELECT commander_agent_id, combat_effectiveness, current_sector_id
                        FROM units
                        WHERE faction_id = :f AND combat_effectiveness > 0
                    """),
                    {"f": faction_id},
                )
            )
            .mappings()
            .all()
        )

        battalions = (
            (
                await session.execute(
                    sql_text("""
                        SELECT agent_id, name FROM agents
                        WHERE faction_id = :f AND role = 'battalion_cmdr'
                        ORDER BY agent_id
                    """),
                    {"f": faction_id},
                )
            )
            .mappings()
            .all()
        ) if include_battalions else []

    total_units = len(all_units)
    overall_readiness_pct = (
        round(sum(u["combat_effectiveness"] for u in all_units) / total_units, 1)
        if total_units else 0.0
    )

    lines = ["=== STRATEGIC FACTS ==="]
    lines.append(f"territory_control_pct={round(own_sectors / total_sectors * 100, 1)}")
    lines.append(f"sectors_owned={own_sectors}")
    lines.append(f"sectors_total={total_sectors}")
    lines.append(f"enemy_control_pct={round(enemy_sectors / total_sectors * 100, 1)}")
    neutral = total_sectors - own_sectors - enemy_sectors
    lines.append(f"neutral_contested_pct={round(neutral / total_sectors * 100, 1)}")
    if faction_info:
        lines.append(f"national_morale={faction_info['national_morale']}")
        lines.append(f"resource_points={faction_info['resource_points']}")
    lines.append(f"total_active_units={total_units}")
    lines.append(f"overall_readiness_pct={overall_readiness_pct}")

    if battalions:
        lines.append("")
        lines.append("PER-FRONT ROLLUP:")
        for b in battalions:
            batt_units = [u for u in all_units if u["commander_agent_id"] == b["agent_id"]]
            unit_count = len(batt_units)
            healthy = sum(1 for u in batt_units if u["combat_effectiveness"] >= 70)
            degraded = sum(1 for u in batt_units if 40 <= u["combat_effectiveness"] < 70)
            critical = sum(1 for u in batt_units if u["combat_effectiveness"] < 40)

            own_sector_ids = list({u["current_sector_id"] for u in batt_units})
            contested_border_count = 0
            enemy_pressure = 0
            if own_sector_ids:
                async with session_factory() as session:
                    neighbor_rows = (
                        (
                            await session.execute(
                                sql_text("""
                                    SELECT DISTINCT
                                        CASE WHEN sector_a_id = ANY(:ids) THEN sector_b_id ELSE sector_a_id END AS neighbor_id
                                    FROM sector_connections
                                    WHERE sector_a_id = ANY(:ids) OR sector_b_id = ANY(:ids)
                                """),
                                {"ids": own_sector_ids},
                            )
                        )
                        .mappings()
                        .all()
                    )
                    neighbor_ids = [r["neighbor_id"] for r in neighbor_rows if r["neighbor_id"] not in own_sector_ids]

                    if neighbor_ids:
                        border_rows = (
                            (
                                await session.execute(
                                    sql_text("""
                                        SELECT sector_id, controlling_faction_id
                                        FROM sectors
                                        WHERE sector_id = ANY(:ids)
                                    """),
                                    {"ids": neighbor_ids},
                                )
                            )
                            .mappings()
                            .all()
                        )
                        contested_border_count = sum(
                            1 for r in border_rows if r["controlling_faction_id"] != faction_id
                        )

                        pressure_rows = (
                            (
                                await session.execute(
                                    sql_text("""
                                        SELECT COUNT(DISTINCT current_sector_id) AS c
                                        FROM units
                                        WHERE faction_id = :enemy
                                          AND current_sector_id = ANY(:ids)
                                          AND combat_effectiveness > 0
                                    """),
                                    {"enemy": enemy_faction, "ids": neighbor_ids},
                                )
                            )
                            .mappings()
                            .first()
                        )
                        enemy_pressure = pressure_rows["c"] if pressure_rows else 0

            lines.append(
                f"  • battalion_cmdr_id={b['agent_id']} name={b['name']} sectors_held={len(own_sector_ids)} "
                f"contested_border_count={contested_border_count} unit_count={unit_count} "
                f"healthy={healthy} degraded={degraded} critical={critical} enemy_pressure={enemy_pressure}"
            )

    return "\n".join(lines)
