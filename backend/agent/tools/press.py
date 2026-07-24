"""
Press-specific tools.

Press Tools:
  - get_public_situation: Publicly observable own-faction situation snapshot
  - read_enemy_press: Read enemy public press messages (OSINT only)
  - publish_press_message: Publish a public press message
"""

import json
import logging

from sqlalchemy import text as sql_text

from agent.tools.shared import _send_inbox_message

logger = logging.getLogger(__name__)


def create_press_tools(
    agent_id, faction_id, clearance_level, current_tick_fn, session_factory
):
    """Create press tools bound to a press agent identity."""
    enemy_faction = "red_team" if faction_id == "blue_team" else "blue_team"
    own_people_id = f"{faction_id.split('_')[0]}_people"

    async def get_public_situation() -> str:
        """Get publicly observable own-faction war facts (territory, morale, recent public combat outcomes)."""
        try:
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
                faction_info = (
                    (
                        await session.execute(
                            sql_text(
                                "SELECT national_morale FROM factions WHERE faction_id = :f"
                            ),
                            {"f": faction_id},
                        )
                    )
                    .mappings()
                    .first()
                )
                recent_combats = (
                    (
                        await session.execute(
                            sql_text("""
                                SELECT detail
                                FROM tick_log
                                WHERE phase = 'resolve'
                                  AND event_type = 'combat_result'
                                  AND tick <= :tick
                                ORDER BY tick DESC, log_id DESC
                                LIMIT 5
                            """),
                            {"tick": current_tick_fn() - 1},
                        )
                    )
                    .mappings()
                    .all()
                )

            lines = ["=== PUBLIC SITUATION BRIEF ==="]
            territory_pct = round((own_sectors / total_sectors) * 100, 1) if total_sectors else 0.0
            lines.append(f"territory_control_pct={territory_pct}")
            lines.append(f"sectors_owned={own_sectors}")
            lines.append(f"sectors_total={total_sectors}")
            if faction_info:
                lines.append(f"national_morale={faction_info['national_morale']}")

            if recent_combats:
                lines.append("")
                lines.append("RECENT PUBLIC COMBAT OUTCOMES:")
                for row in recent_combats:
                    detail = row["detail"] or {}
                    summary = detail.get("summary")
                    if summary:
                        lines.append(f"  • {summary}")

            return "\n".join(lines)
        except Exception as e:
            logger.exception("Error in get_public_situation: %s", e)
            return f"ERROR: {e}"

    async def read_enemy_press() -> str:
        """Read enemy public press messages (OSINT)."""
        try:
            enemy_press_id = f"{enemy_faction.split('_')[0]}_press"
            async with session_factory() as session:
                result = await session.execute(
                    sql_text("""
                        SELECT report_id, tick_published, sender_agent_id, topic, content, is_priority
                        FROM intelligence_reports
                        WHERE classification_level <= :clearance
                          AND tick_published >= :since_tick
                          AND tick_published <= :max_tick
                          AND topic = 'press_message'
                          AND sender_agent_id = :enemy_press_id
                        ORDER BY tick_published DESC, report_id DESC
                    """),
                    {
                        "clearance": clearance_level,
                        "since_tick": 0,
                        "max_tick": max(0, current_tick_fn() - 1),
                        "enemy_press_id": enemy_press_id,
                    },
                )
                rows = result.mappings().all()

            if not rows:
                return "No enemy press messages available."
            return "\n\n---\n\n".join(
                [
                    f"[Tick {r['tick_published']}] From: {r['sender_agent_id']}"
                    f" | Topic: {r['topic']}\n{r['content']}"
                    for r in rows
                ]
            )
        except Exception as e:
            logger.exception("Error in read_enemy_press: %s", e)
            return f"ERROR: {e}"

    async def publish_press_message(content: str) -> str:
        """Publish a public press message readable by all agents."""
        try:
            tick = current_tick_fn()
            await _send_inbox_message(
                session_factory=session_factory,
                tick=tick,
                faction_id=None,
                sender_id=agent_id,
                target_id=None,
                topic="press_message",
                content=content,
                clearance=1,
                priority=False,
            )
            async with session_factory() as session:
                async with session.begin():
                    await session.execute(
                        sql_text("""
                            INSERT INTO tick_log (tick, phase, agent_id, event_type, detail, created_at)
                            VALUES (:tick, 'plan', :agent_id, 'press_message_published', :detail, NOW())
                        """),
                        {
                            "tick": tick,
                            "agent_id": agent_id,
                            "detail": json.dumps(
                                {
                                    "topic": "press_message",
                                    "audience": "public",
                                    "content": content,
                                }
                            ),
                        },
                    )
            return "Press message published."
        except Exception as e:
            logger.exception("Error in publish_press_message: %s", e)
            return f"ERROR: {e}"

    async def read_public_mood() -> str:
        """Read your own public mood signal with one-tick delay."""
        try:
            async with session_factory() as session:
                result = await session.execute(
                    sql_text("""
                        SELECT report_id, tick_published, sender_agent_id, topic, content, is_priority
                        FROM intelligence_reports
                        WHERE classification_level <= :clearance
                          AND tick_published >= :since_tick
                          AND tick_published <= :max_tick
                          AND topic = 'public_mood'
                          AND sender_agent_id = :own_people_id
                        ORDER BY tick_published DESC, report_id DESC
                    """),
                    {
                        "clearance": clearance_level,
                        "since_tick": 0,
                        "max_tick": max(0, current_tick_fn() - 1),
                        "own_people_id": own_people_id,
                    },
                )
                rows = result.mappings().all()

            if not rows:
                return "No public mood signal available."
            return "\n\n---\n\n".join(
                [
                    f"[Tick {r['tick_published']}] From: {r['sender_agent_id']}"
                    f" | Topic: {r['topic']}\n{r['content']}"
                    for r in rows
                ]
            )
        except Exception as e:
            logger.exception("Error in read_public_mood: %s", e)
            return f"ERROR: {e}"

    return [get_public_situation, read_enemy_press, read_public_mood, publish_press_message]
