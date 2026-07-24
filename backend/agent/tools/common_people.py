"""
Common-people tools.

Common-People Tools:
  - read_faction_press: Read own faction's press messages (one-tick delayed)
  - get_war_impact: Read recent felt war impact (casualties and territory shifts)
  - publish_public_mood: Publish the faction public mood signal
"""

import json
import logging

from sqlalchemy import text as sql_text

from agent.tools.shared import _send_inbox_message

logger = logging.getLogger(__name__)


def create_common_people_tools(
    agent_id, faction_id, clearance_level, current_tick_fn, session_factory
):
    """Create common-people tools bound to an agent identity."""
    own_press_id = f"{faction_id.split('_')[0]}_press"
    enemy_faction = "red_team" if faction_id == "blue_team" else "blue_team"
    enemy_press_id = f"{enemy_faction.split('_')[0]}_press"

    async def read_faction_press() -> str:
        """Read your own faction press messages with one-tick delay."""
        try:
            async with session_factory() as session:
                result = await session.execute(
                    sql_text("""
                        SELECT report_id, tick_published, sender_agent_id, topic, content, is_priority
                        FROM intelligence_reports
                        WHERE classification_level <= :clearance
                          AND tick_published >= :since_tick
                          AND tick_published <= :max_tick
                          AND topic = 'press_message'
                          AND sender_agent_id = :own_press_id
                        ORDER BY tick_published DESC, report_id DESC
                    """),
                    {
                        "clearance": clearance_level,
                        "since_tick": 0,
                        "max_tick": max(0, current_tick_fn() - 1),
                        "own_press_id": own_press_id,
                    },
                )
                rows = result.mappings().all()

            if not rows:
                return "No faction press messages available."
            return "\n\n---\n\n".join(
                [
                    f"[Tick {r['tick_published']}] From: {r['sender_agent_id']}"
                    f" | Topic: {r['topic']}\n{r['content']}"
                    for r in rows
                ]
            )
        except Exception as e:
            logger.exception("Error in read_faction_press: %s", e)
            return f"ERROR: {e}"

    async def get_war_impact() -> str:
        """Read recent felt war impact from public resolve events."""
        try:
            async with session_factory() as session:
                result = await session.execute(
                    sql_text("""
                        SELECT event_type, detail
                        FROM tick_log
                        WHERE phase = 'resolve'
                          AND tick <= :max_tick
                          AND tick >= :since_tick
                          AND event_type IN ('combat_result', 'sector_captured')
                        ORDER BY tick DESC, log_id DESC
                        LIMIT 20
                    """),
                    {"max_tick": max(0, current_tick_fn() - 1), "since_tick": max(0, current_tick_fn() - 3)},
                )
                rows = result.mappings().all()

            casualties = 0.0
            captures = 0
            losses = 0

            for row in rows:
                detail = row["detail"] or {}
                if isinstance(detail, str):
                    try:
                        detail = json.loads(detail)
                    except json.JSONDecodeError:
                        detail = {}
                if row["event_type"] == "combat_result":
                    if detail.get("faction_a") == faction_id:
                        casualties += float(detail.get("damage_to_a", 0) or 0)
                    if detail.get("faction_b") == faction_id:
                        casualties += float(detail.get("damage_to_b", 0) or 0)
                elif row["event_type"] == "sector_captured":
                    if detail.get("to") == faction_id:
                        captures += 1
                    if detail.get("from") == faction_id and detail.get("to") == enemy_faction:
                        losses += 1

            return (
                "=== FELT WAR IMPACT ===\n"
                f"recent_combat_damage={round(casualties, 1)}\n"
                f"territory_gained={captures}\n"
                f"territory_lost={losses}"
            )
        except Exception as e:
            logger.exception("Error in get_war_impact: %s", e)
            return f"ERROR: {e}"

    async def read_enemy_press() -> str:
        """Read enemy faction press messages (OSINT) with one-tick delay."""
        try:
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

    async def publish_public_mood(mood_score: int, summary: str) -> str:
        """Publish a faction public mood signal in range [-100, 100]."""
        try:
            tick = current_tick_fn()
            bounded_mood = max(-100, min(100, int(mood_score)))
            payload = json.dumps({"mood_score": bounded_mood, "summary": summary})
            await _send_inbox_message(
                session_factory=session_factory,
                tick=tick,
                faction_id=faction_id,
                sender_id=agent_id,
                target_id=None,
                topic="public_mood",
                content=payload,
                clearance=1,
                priority=False,
            )
            async with session_factory() as session:
                async with session.begin():
                    await session.execute(
                        sql_text("""
                            INSERT INTO tick_log (tick, phase, agent_id, event_type, detail, created_at)
                            VALUES (:tick, 'plan', :agent_id, 'public_mood_published', :detail, NOW())
                        """),
                        {
                            "tick": tick,
                            "agent_id": agent_id,
                            "detail": json.dumps(
                                {
                                    "mood_score": bounded_mood,
                                    "summary": summary,
                                    "topic": "public_mood",
                                }
                            ),
                        },
                    )
            return "Public mood published."
        except Exception as e:
            logger.exception("Error in publish_public_mood: %s", e)
            return f"ERROR: {e}"

    return [read_faction_press, read_enemy_press, get_war_impact, publish_public_mood]
