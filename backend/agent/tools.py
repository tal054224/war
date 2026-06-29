"""
Role-specific tools for war simulation agents.

Tools are plain async functions that get registered with ADK agents.
They interact with the database through an async session factory,
scoped to the agent's identity and current tick via closures.

PM Tools:
  - issue_directive: Send strategic orders to a general
  - read_intel_reports: Read available intelligence reports
  - request_situation_report: Request a sitrep from a general

General Tools:
  - issue_order: Issue an operational order (move/attack/defend/retreat) to a unit
  - request_unit_status: Get status of commanded units
  - send_situation_report: Send a sitrep to the PM
  - read_directives: Read directives from the PM
"""

import logging
from sqlalchemy import text as sql_text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

logger = logging.getLogger(__name__)

# async def _get_possible_destinations_from_direction(direction="east", src_sector_id=""):


async def _send_intel_report(
    session_factory, tick, faction_id, sender_id, target_id, topic, content, clearance=3
):
    """Helper to send a message to the intelligence report stream."""
    async with session_factory() as session:
        async with session.begin():
            await session.execute(
                sql_text("""
                    INSERT INTO intelligence_reports
                        (tick_published, classification_level, faction_id,
                         sender_agent_id, target_agent_id, topic, content)
                    VALUES (:tick, :clearance, :faction, :sender, :target, :topic, :content)
                """),
                {
                    "tick": tick,
                    "clearance": clearance,
                    "faction": faction_id,
                    "sender": sender_id,
                    "target": target_id,
                    "topic": topic,
                    "content": content,
                },
            )


async def _fetch_intel_reports(
    session_factory, agent_id, faction_id, clearance, since_tick, filter_target=False
):
    """Helper to fetch and format intelligence reports."""
    query = """
        SELECT report_id, tick_published, sender_agent_id, topic, content
        FROM intelligence_reports
        WHERE classification_level <= :clearance AND tick_published >= :since_tick
    """
    if filter_target:
        query += " AND target_agent_id = :agent"
    else:
        query += " AND (faction_id = :faction OR faction_id IS NULL) AND (target_agent_id = :agent OR target_agent_id IS NULL)"

    async with session_factory() as session:
        result = await session.execute(
            sql_text(query + " ORDER BY tick_published DESC, report_id DESC"),
            {
                "faction": faction_id,
                "clearance": clearance,
                "since_tick": since_tick,
                "agent": agent_id,
            },
        )
        rows = result.mappings().all()

    if not rows:
        return "No intelligence reports available."
    return "\n\n---\n\n".join(
        [
            f"[Tick {r['tick_published']}] From: {r['sender_agent_id'] or 'SYSTEM'} | Topic: {r['topic']}\n{r['content']}"
            for r in rows
        ]
    )


async def _get_terrain(session_factory):
    """Helper to fetch map topology."""
    async with session_factory() as session:
        sectors = (
            (
                await session.execute(
                    sql_text(
                        "SELECT sector_id, name, terrain_type, controlling_faction_id FROM sectors"
                    )
                )
            )
            .mappings()
            .all()
        )
        conns = (
            (
                await session.execute(
                    sql_text(
                        "SELECT sector_a_id, sector_b_id, travel_time_ticks FROM sector_connections"
                    )
                )
            )
            .mappings()
            .all()
        )

    lines = ["SECTORS:"] + [
        f"  • {s['sector_id']}: {s['name']} ({s['terrain_type']}) - {s['controlling_faction_id'] or 'Neutral'}"
        for s in sectors
    ]
    lines += ["\nCONNECTIONS:"] + [
        f"  • {c['sector_a_id']} <-> {c['sector_b_id']} ({c['travel_time_ticks']} ticks)"
        for c in conns
    ]
    return "\n".join(lines)


def create_pm_tools(
    agent_id, faction_id, clearance_level, current_tick_fn, session_factory
):
    """Create PM-specific tools bound to an agent's identity."""

    async def issue_directive(target_general_id: str, content: str) -> str:
        """Issue a strategic directive to a general."""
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
        """Request a situation report from a general."""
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

    async def get_terrain() -> str:
        """Get the current map topology including sectors, terrain types, and connections."""
        try:
            return await _get_terrain(session_factory)
        except Exception as e:
            logger.exception("Error in get_terrain: %s", e)
            return f"ERROR: {e}"

    return [issue_directive, read_intel_reports, request_situation_report, get_terrain]


def create_general_tools(
    agent_id, faction_id, clearance_level, current_tick_fn, session_factory
):
    """Create General-specific tools bound to an agent's identity."""

    async def issue_order(unit_id: str, action_type: str, target_sector_id: str) -> str:
        """Issue move/attack/defend/retreat orders to a unit."""
        if action_type not in ("move", "attack", "defend", "retreat"):
            return f"ERROR: Invalid action_type '{action_type}'."

        try:
            async with session_factory() as session:
                async with session.begin():
                    # Joined query to check unit ownership and connectivity in one trip
                    res = await session.execute(
                        sql_text("""
                        SELECT u.unit_id, u.current_sector_id, u.combat_effectiveness, c.travel_time_ticks
                        FROM units u
                        LEFT JOIN sector_connections c ON 
                            (c.sector_a_id = u.current_sector_id AND c.sector_b_id = :target) OR
                            (c.sector_a_id = :target AND c.sector_b_id = u.current_sector_id)
                        WHERE u.unit_id = :unit_id AND u.commander_agent_id = :commander
                    """),
                        {
                            "unit_id": unit_id,
                            "commander": agent_id,
                            "target": target_sector_id,
                        },
                    )
                    unit = res.mappings().first()

                    if not unit:
                        return f"ERROR: Unit '{unit_id}' not found or not under your command."
                    if unit["combat_effectiveness"] <= 0:
                        return f"ERROR: Unit destroyed."

                    travel_time = (
                        unit["travel_time_ticks"]
                        if unit["travel_time_ticks"] is not None
                        else (0 if action_type == "defend" else None)
                    )
                    if travel_time is None:
                        return f"ERROR: Sector '{target_sector_id}' not connected."

                    await session.execute(
                        sql_text(
                            "UPDATE active_orders SET status = 'cancelled' WHERE unit_id = :uid AND status = 'pending'"
                        ),
                        {"uid": unit_id},
                    )
                    await session.execute(
                        sql_text("""
                        INSERT INTO active_orders (tick_issued, agent_id, unit_id, action_type, target_sector_id, ticks_remaining, status)
                        VALUES (:tick, :agent, :unit, :action, :target, :ticks, 'pending')
                    """),
                        {
                            "tick": current_tick_fn(),
                            "agent": agent_id,
                            "unit": unit_id,
                            "action": action_type,
                            "target": target_sector_id,
                            "ticks": travel_time,
                        },
                    )

            return f"Order issued: {unit_id} will {action_type} to {target_sector_id} (ETA: {travel_time} ticks)."
        except Exception as e:
            logger.exception("Error in issue_order: %s", e)
            return f"ERROR: {e}"

    async def request_unit_status() -> str:
        """Get status of commanded units."""
        try:
            async with session_factory() as session:
                res = await session.execute(
                    sql_text("""
                    SELECT u.unit_id, u.unit_type, u.current_sector_id, u.combat_effectiveness, u.status, s.terrain_type
                    FROM units u JOIN sectors s ON u.current_sector_id = s.sector_id
                    WHERE u.commander_agent_id = :commander ORDER BY u.unit_id
                """),
                    {"commander": agent_id},
                )
                units = res.mappings().all()
            if not units:
                return "No units under your command."
            return "\n".join(
                [
                    f"• {u['unit_id']} ({u['unit_type']}) — {u['current_sector_id']} ({u['terrain_type']}) — {u['combat_effectiveness']}% — {u['status']}"
                    for u in units
                ]
            )
        except Exception as e:
            logger.exception("Error in request_unit_status: %s", e)
            return f"ERROR: {e}"

    async def send_situation_report(content: str) -> str:
        """Send a sitrep to the PM."""
        try:
            async with session_factory() as session:
                pm = (
                    await session.execute(
                        sql_text(
                            "SELECT agent_id FROM agents WHERE faction_id = :f AND role = 'pm' LIMIT 1"
                        ),
                        {"f": faction_id},
                    )
                ).scalar_one_or_none()
            if not pm:
                return "ERROR: No PM found."
            await _send_intel_report(
                session_factory,
                current_tick_fn(),
                faction_id,
                agent_id,
                pm,
                "sitrep",
                content,
            )
            return f"Sitrep sent to PM."
        except Exception as e:
            logger.exception("Error in send_situation_report: %s", e)
            return f"ERROR: {e}"

    async def read_directives() -> str:
        """Read directives addressed to you."""
        try:
            return await _fetch_intel_reports(
                session_factory,
                agent_id,
                faction_id,
                clearance_level,
                max(0, current_tick_fn() - 1),
                filter_target=True,
            )
        except Exception as e:
            logger.exception("Error in read_directives: %s", e)
            return f"ERROR: {e}"

    async def get_terrain() -> str:
        """Get the current map topology including sectors, terrain types, and connections."""
        try:
            return await _get_terrain(session_factory)
        except Exception as e:
            logger.exception("Error in get_terrain: %s", e)
            return f"ERROR: {e}"

    return [
        issue_order,
        request_unit_status,
        send_situation_report,
        read_directives,
        get_terrain,
    ]
