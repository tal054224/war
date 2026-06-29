"""
Orchestrator — the 5-phase tick engine for the war simulation.

Manages the game clock and coordinates the Generative Agents architecture:
  Phase 1: Observe  — Inject world-state observations as memories per agent
  Phase 2: Plan     — Both factions' PMs plan simultaneously, then Generals
  Phase 3: Commit   — Lock orders, decrement ticks_remaining on existing orders
  Phase 4: Resolve  — Execute ready orders, resolve combat, update world state
  Phase 5: Reflect  — Check importance threshold, generate reflections

Supports both manual tick advance (POST /api/advance-tick) and autonomous
background execution (POST /api/start-simulation).
"""

import asyncio
import json
import logging
import os
from datetime import datetime, timezone

from sqlalchemy import text as sql_text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from agent.agent import WarAgent

logger = logging.getLogger(__name__)

MAX_TICKS = int(os.getenv("MAX_TICKS", "50"))

# Combat modifiers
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


class Orchestrator:
    """
    The simulation engine. Coordinates agents, game state, and the tick loop.
    """

    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._session_factory = session_factory
        self._agents: dict[str, WarAgent] = {}
        self._current_tick = 0
        self._running = False
        self._task: asyncio.Task | None = None

    async def initialize(self) -> None:
        """Load all agents from the DB and create WarAgent instances."""
        async with self._session_factory() as session:
            result = await session.execute(
                sql_text("""
                    SELECT agent_id, name, role, faction_id, clearance_level
                    FROM agents
                    WHERE role IN ('pm', 'general')
                """)
            )
            agents_data = result.mappings().all()

            # Load current tick
            result = await session.execute(
                sql_text("SELECT current_tick FROM game_state WHERE id = 1")
            )
            self._current_tick = result.scalar_one_or_none() or 0

        for a in agents_data:
            agent = WarAgent(
                agent_id=a["agent_id"],
                name=a["name"],
                role=a["role"],
                faction_id=a["faction_id"],
                clearance_level=a["clearance_level"],
                current_tick=self._current_tick,
                session_factory=self._session_factory,
            )
            self._agents[a["agent_id"]] = agent
            logger.info("Initialized agent: %s (%s, %s)", a["agent_id"], a["role"], a["faction_id"])

        logger.info("Orchestrator initialized with %d agents at tick %d", len(self._agents), self._current_tick)

    async def advance_tick(self) -> dict:
        """
        Run all 5 phases of a single tick. Returns a summary of what happened.
        """
        self._current_tick += 1
        tick = self._current_tick
        logger.info("=" * 60)
        logger.info("TICK %d STARTING", tick)
        logger.info("=" * 60)

        # Update tick for all agents
        for agent in self._agents.values():
            agent.set_tick(tick)

        summary = {"tick": tick, "phases": {}}

        # Phase 1: Observe
        logger.info("--- Phase 1: OBSERVE ---")
        observe_results = await self._phase_observe(tick)
        summary["phases"]["observe"] = observe_results

        # Phase 2: Plan (simultaneous)
        logger.info("--- Phase 2: PLAN ---")
        plan_results = await self._phase_plan(tick)
        summary["phases"]["plan"] = plan_results

        # Phase 3: Commit
        logger.info("--- Phase 3: COMMIT ---")
        commit_results = await self._phase_commit(tick)
        summary["phases"]["commit"] = commit_results

        # Phase 4: Resolve
        logger.info("--- Phase 4: RESOLVE ---")
        resolve_results = await self._phase_resolve(tick)
        summary["phases"]["resolve"] = resolve_results

        # Phase 5: Reflect
        logger.info("--- Phase 5: REFLECT ---")
        reflect_results = await self._phase_reflect(tick)
        summary["phases"]["reflect"] = reflect_results

        # Update game state
        async with self._session_factory() as session:
            await session.execute(
                sql_text("""
                    UPDATE game_state
                    SET current_tick = :tick, last_tick_at = :now
                    WHERE id = 1
                """),
                {"tick": tick, "now": datetime.now(timezone.utc).replace(tzinfo=None)},
            )
            await session.commit()

        # Check win conditions
        winner = await self._check_win_conditions(tick)
        if winner:
            summary["winner"] = winner
            async with self._session_factory() as session:
                await session.execute(
                    sql_text("""
                        UPDATE game_state
                        SET status = 'finished', winner_faction_id = :winner
                        WHERE id = 1
                    """),
                    {"winner": winner},
                )
                await session.commit()
            logger.info("GAME OVER! Winner: %s", winner)
            self._running = False

        logger.info("TICK %d COMPLETE", tick)
        return summary

    # ------------------------------------------------------------------
    # Phase implementations
    # ------------------------------------------------------------------

    async def _phase_observe(self, tick: int) -> dict:
        """
        Inject natural-language observations as memories for each agent.

        Visibility rules:
        - Own faction: full details of all units and sectors
        - Adjacent enemy: "unidentified enemy unit detected at [sector]"
        - No visibility into deep enemy territory
        """
        results = {}

        for agent_id, agent in self._agents.items():
            observation = await self._generate_observation(agent, tick)
            if observation:
                memory = await agent.memory.create_memory(observation, memory_type="observation")
                await self._log_tick(tick, "observe", agent_id, "observation_injected", {
                    "description": observation[:200],
                    "importance": memory["importance_score"],
                })
                results[agent_id] = observation[:200]

        return results

    async def _generate_observation(self, agent: WarAgent, tick: int) -> str:
        """Generate a natural-language observation for an agent based on fog-of-war visibility."""
        async with self._session_factory() as session:
            # Get own faction's units
            result = await session.execute(
                sql_text("""
                    SELECT u.name, u.unit_type, u.combat_effectiveness, u.status,
                           s.name AS sector_name, s.sector_id, s.terrain_type
                    FROM units u
                    JOIN sectors s ON u.current_sector_id = s.sector_id
                    WHERE u.faction_id = :faction
                    ORDER BY u.unit_id
                """),
                {"faction": agent.faction_id},
            )
            own_units = result.mappings().all()

            # Get own faction's sectors
            result = await session.execute(
                sql_text("""
                    SELECT sector_id, name, terrain_type, strategic_value, controlling_faction_id
                    FROM sectors
                    WHERE controlling_faction_id = :faction
                """),
                {"faction": agent.faction_id},
            )
            own_sectors = result.mappings().all()
            own_sector_ids = {s["sector_id"] for s in own_sectors}

            # Get adjacent sectors (from all own sectors)
            if own_sector_ids:
                result = await session.execute(
                    sql_text("""
                        SELECT DISTINCT
                            CASE
                                WHEN sector_a_id = ANY(:own_ids) THEN sector_b_id
                                ELSE sector_a_id
                            END AS adjacent_sector_id
                        FROM sector_connections
                        WHERE sector_a_id = ANY(:own_ids) OR sector_b_id = ANY(:own_ids)
                    """),
                    {"own_ids": list(own_sector_ids)},
                )
                adjacent_ids = {r["adjacent_sector_id"] for r in result.mappings().all()}
                adjacent_ids -= own_sector_ids  # Only enemy/neutral adjacent sectors
            else:
                adjacent_ids = set()

            # Detect enemy units in adjacent sectors
            enemy_detections = []
            if adjacent_ids:
                enemy_faction = "red_team" if agent.faction_id == "blue_team" else "blue_team"
                result = await session.execute(
                    sql_text("""
                        SELECT s.name AS sector_name, s.sector_id, COUNT(*) AS unit_count
                        FROM units u
                        JOIN sectors s ON u.current_sector_id = s.sector_id
                        WHERE u.faction_id = :enemy
                          AND u.current_sector_id = ANY(:adjacent)
                          AND u.combat_effectiveness > 0
                        GROUP BY s.name, s.sector_id
                    """),
                    {"enemy": enemy_faction, "adjacent": list(adjacent_ids)},
                )
                enemy_detections = result.mappings().all()

            # Get recent combat results
            result = await session.execute(
                sql_text("""
                    SELECT detail
                    FROM tick_log
                    WHERE tick = :prev_tick
                      AND phase = 'resolve'
                      AND event_type = 'combat_result'
                """),
                {"prev_tick": tick - 1},
            )
            combat_results = result.mappings().all()

            # Get faction morale
            result = await session.execute(
                sql_text("""
                    SELECT national_morale, resource_points
                    FROM factions
                    WHERE faction_id = :faction
                """),
                {"faction": agent.faction_id},
            )
            faction_info = result.mappings().first()

        # Build the observation text
        lines = [f"=== Situation Report — Tick {tick} ===\n"]

        # Role-specific header
        if agent.role == "pm":
            lines.append(f"National Morale: {faction_info['national_morale']}%")
            lines.append(f"Resource Points: {faction_info['resource_points']}\n")

        # Own forces (PM gets summary, Generals get details of their units)
        lines.append("YOUR FORCES:")
        for u in own_units:
            if agent.role == "general" and agent.agent_id not in (u.get("commander_agent_id", "") or ""):
                # Generals only see summary of other generals' units
                continue
            status_emoji = "🟢" if u["combat_effectiveness"] >= 70 else ("🟡" if u["combat_effectiveness"] >= 40 else "🔴")
            lines.append(
                f"  {status_emoji} {u['name']} ({u['unit_type']}) at {u['sector_name']} — "
                f"{u['combat_effectiveness']}% effectiveness — Status: {u['status']}"
            )

        # PM gets full force picture
        if agent.role == "pm":
            pass  # Already showing all units above

        # Enemy detections
        if enemy_detections:
            lines.append("\nENEMY ACTIVITY DETECTED:")
            for det in enemy_detections:
                lines.append(
                    f"  ⚠️ {det['unit_count']} unidentified enemy unit(s) detected near {det['sector_name']}"
                )
        else:
            lines.append("\nNo enemy activity detected in adjacent sectors.")

        # Combat results from previous tick
        relevant_combats = []
        for cr in combat_results:
            detail = cr["detail"] if isinstance(cr["detail"], dict) else json.loads(cr["detail"])
            if detail.get("faction_a") == agent.faction_id or detail.get("faction_b") == agent.faction_id:
                relevant_combats.append(detail)

        if relevant_combats:
            lines.append("\nCOMBAT RESULTS FROM PREVIOUS TICK:")
            for c in relevant_combats:
                lines.append(f"  ⚔️ {c.get('summary', 'Combat occurred')}")

        return "\n".join(lines)

    async def _phase_plan(self, tick: int) -> dict:
        """
        Run all agents' planning phase with simultaneous execution per faction.

        Order: Both PMs concurrently → Both sets of Generals concurrently
        """
        results = {}

        # Separate agents by role
        pms = {aid: a for aid, a in self._agents.items() if a.role == "pm"}
        generals = {aid: a for aid, a in self._agents.items() if a.role == "general"}

        # Phase 2a: PMs plan simultaneously
        pm_tasks = {}
        for aid, agent in pms.items():
            context = (
                f"It is tick {tick} of the war. You are {agent.name}, the Prime Minister.\n"
                f"Review your intelligence and memories, then issue strategic directives "
                f"to each of your generals.\n\n"
                f"Start by calling read_intel_reports() to see the latest intelligence, "
                f"then issue_directive() to each general."
            )
            pm_tasks[aid] = asyncio.create_task(self._run_agent_safe(agent, context, tick))

        if pm_tasks:
            pm_responses = await asyncio.gather(*pm_tasks.values(), return_exceptions=True)
            for aid, response in zip(pm_tasks.keys(), pm_responses):
                if isinstance(response, Exception):
                    logger.error("PM %s failed: %s", aid, response)
                    results[aid] = f"ERROR: {response}"
                else:
                    results[aid] = response[:200]

        # Phase 2b: Generals plan simultaneously
        general_tasks = {}
        for aid, agent in generals.items():
            context = (
                f"It is tick {tick} of the war. You are {agent.name}.\n"
                f"Read your directives from the PM, check your unit status, "
                f"then issue orders to your units and send a situation report back.\n\n"
                f"Start by calling read_directives() and request_unit_status()."
            )
            general_tasks[aid] = asyncio.create_task(self._run_agent_safe(agent, context, tick))

        if general_tasks:
            gen_responses = await asyncio.gather(*general_tasks.values(), return_exceptions=True)
            for aid, response in zip(general_tasks.keys(), gen_responses):
                if isinstance(response, Exception):
                    logger.error("General %s failed: %s", aid, response)
                    results[aid] = f"ERROR: {response}"
                else:
                    results[aid] = response[:200]

        return results

    async def _run_agent_safe(self, agent: WarAgent, context: str, tick: int) -> str:
        """Run an agent with error handling and tick logging."""
        try:
            response = await agent.run(context)
            await self._log_tick(tick, "plan", agent.agent_id, "agent_response", {
                "role": agent.role,
                "response": response[:500],
            })
            return response
        except Exception as e:
            logger.exception("Agent %s failed during planning", agent.agent_id)
            await self._log_tick(tick, "plan", agent.agent_id, "agent_error", {
                "error": str(e),
            })
            raise

    async def _phase_commit(self, tick: int) -> dict:
        """
        Lock orders and decrement ticks_remaining on existing pending orders.
        Orders reaching 0 ticks_remaining are ready for resolution.
        """
        async with self._session_factory() as session:
            # Decrement ticks_remaining on all pending orders (not from this tick)
            result = await session.execute(
                sql_text("""
                    UPDATE active_orders
                    SET ticks_remaining = ticks_remaining - 1
                    WHERE status = 'pending' AND tick_issued < :tick
                    RETURNING order_id, unit_id, action_type, target_sector_id, ticks_remaining
                """),
                {"tick": tick},
            )
            updated = result.mappings().all()
            await session.commit()

            # Count orders ready for resolution
            result = await session.execute(
                sql_text("""
                    SELECT COUNT(*) FROM active_orders
                    WHERE status = 'pending' AND ticks_remaining <= 0
                """)
            )
            ready_count = result.scalar_one()

        summary = {
            "orders_decremented": len(updated),
            "orders_ready": ready_count,
        }
        await self._log_tick(tick, "commit", None, "orders_committed", summary)
        return summary

    async def _phase_resolve(self, tick: int) -> dict:
        """
        Execute all ready orders:
        - Move: Update unit position
        - Attack: Resolve combat if enemies present
        - Defend: Apply defensive stance
        - Retreat: Move toward capital
        """
        results = {"movements": [], "combats": [], "sector_changes": []}

        async with self._session_factory() as session:
            # Get all ready orders
            ready = await session.execute(
                sql_text("""
                    SELECT o.order_id, o.agent_id, o.unit_id, o.action_type,
                           o.target_sector_id, u.name AS unit_name, u.unit_type,
                           u.combat_effectiveness, u.faction_id,
                           u.current_sector_id
                    FROM active_orders o
                    JOIN units u ON o.unit_id = u.unit_id
                    WHERE o.status = 'pending' AND o.ticks_remaining <= 0
                    ORDER BY o.order_id
                """)
            )
            orders = ready.mappings().all()

            # Process movements first (non-attack)
            move_params = []
            defend_params = []
            resolved_params = []
            for order in orders:
                resolved_params.append({"oid": order["order_id"]})
                if order["action_type"] in ("move", "retreat"):
                    move_params.append({"target": order["target_sector_id"], "uid": order["unit_id"]})
                    results["movements"].append({
                        "unit": order["unit_name"],
                        "from": order["current_sector_id"],
                        "to": order["target_sector_id"],
                        "action": order["action_type"],
                    })
                    logger.info(
                        "%s moved from %s to %s (%s)",
                        order["unit_name"], order["current_sector_id"],
                        order["target_sector_id"], order["action_type"],
                    )
                elif order["action_type"] == "defend":
                    defend_params.append({"uid": order["unit_id"]})

            if move_params:
                await session.execute(
                    sql_text("UPDATE units SET current_sector_id = :target, status = 'idle' WHERE unit_id = :uid"),
                    move_params
                )
            if defend_params:
                await session.execute(
                    sql_text("UPDATE units SET status = 'defending' WHERE unit_id = :uid"),
                    defend_params
                )
            if resolved_params:
                await session.execute(
                    sql_text("UPDATE active_orders SET status = 'resolved' WHERE order_id = :oid"),
                    resolved_params
                )

            await session.commit()

            # Process attacks — check for combat in target sectors
            attack_orders = [o for o in orders if o["action_type"] == "attack"]
            if attack_orders:
                await session.execute(
                    sql_text("""
                        UPDATE units SET current_sector_id = :target, status = 'in_combat'
                        WHERE unit_id = :uid
                    """),
                    [{"target": o["target_sector_id"], "uid": o["unit_id"]} for o in attack_orders]
                )
                await session.commit()

            # Now resolve combat in each contested sector
            # Find sectors where units from both factions are present
            combat_result = await session.execute(
                sql_text("""
                    SELECT s.sector_id, s.name AS sector_name, s.terrain_type,
                           s.controlling_faction_id
                    FROM sectors s
                    WHERE s.sector_id IN (
                        SELECT DISTINCT u1.current_sector_id
                        FROM units u1
                        JOIN units u2 ON u1.current_sector_id = u2.current_sector_id
                        WHERE u1.faction_id != u2.faction_id
                          AND u1.combat_effectiveness > 0
                          AND u2.combat_effectiveness > 0
                    )
                """)
            )
            contested_sectors = combat_result.mappings().all()

            for sector in contested_sectors:
                combat = await self._resolve_combat(session, sector, tick)
                results["combats"].append(combat)
                await self._log_tick(tick, "resolve", None, "combat_result", combat)

            await session.commit()

        # Check for sector control changes
        results["sector_changes"] = await self._update_sector_control(tick)

        return results

    async def _resolve_combat(self, session: AsyncSession, sector: dict, tick: int) -> dict:
        """
        Resolve combat in a contested sector using deterministic formula.

        Strength = Σ(effectiveness × type_modifier × terrain_modifier)
        Damage is proportional to relative strength.
        """
        sector_id = sector["sector_id"]
        terrain = sector["terrain_type"]
        controlling_faction = sector["controlling_faction_id"]
        terrain_bonus = TERRAIN_DEFENSE_BONUS.get(terrain, 1.0)

        # Get units in this sector grouped by faction
        result = await session.execute(
            sql_text("""
                SELECT unit_id, name, unit_type, combat_effectiveness, faction_id
                FROM units
                WHERE current_sector_id = :sector AND combat_effectiveness > 0
            """),
            {"sector": sector_id},
        )
        units = result.mappings().all()

        factions_in_combat: dict[str, list] = {}
        for u in units:
            fid = u["faction_id"]
            factions_in_combat.setdefault(fid, []).append(dict(u))

        if len(factions_in_combat) < 2:
            return {"sector": sector["sector_name"], "result": "no_combat", "summary": "No opposing forces."}

        faction_ids = list(factions_in_combat.keys())
        faction_a, faction_b = faction_ids[0], faction_ids[1]
        units_a, units_b = factions_in_combat[faction_a], factions_in_combat[faction_b]

        # Calculate strength for each side
        def calc_strength(own_units, enemy_units, is_defender):
            total = 0
            for u in own_units:
                # Average type matchup against all enemy unit types
                type_mod = 1.0
                enemy_types = [e["unit_type"] for e in enemy_units]
                if enemy_types:
                    matchups = [
                        UNIT_TYPE_MATCHUP.get(u["unit_type"], {}).get(et, 1.0)
                        for et in enemy_types
                    ]
                    type_mod = sum(matchups) / len(matchups)

                terrain_mod = terrain_bonus if is_defender else 1.0
                total += u["combat_effectiveness"] * type_mod * terrain_mod
            return total

        # Defender is the faction controlling the sector, attacker is the other
        is_a_defender = (faction_a == controlling_faction)
        strength_a = calc_strength(units_a, units_b, is_defender=is_a_defender)
        strength_b = calc_strength(units_b, units_a, is_defender=not is_a_defender)

        total_strength = strength_a + strength_b
        if total_strength == 0:
            return {"sector": sector["sector_name"], "result": "stalemate", "summary": "Both sides too weak."}

        # Damage dealt is proportional to enemy's relative strength
        # A stronger enemy deals more damage to you
        damage_to_a = (strength_b / total_strength) * 30  # Base damage scaling factor
        damage_to_b = (strength_a / total_strength) * 30

        # Apply damage
        for u in units_a:
            new_eff = max(0, int(u["combat_effectiveness"] - damage_to_a))
            await session.execute(
                sql_text("UPDATE units SET combat_effectiveness = :eff WHERE unit_id = :uid"),
                {"eff": new_eff, "uid": u["unit_id"]},
            )
            u["new_effectiveness"] = new_eff

        for u in units_b:
            new_eff = max(0, int(u["combat_effectiveness"] - damage_to_b))
            await session.execute(
                sql_text("UPDATE units SET combat_effectiveness = :eff WHERE unit_id = :uid"),
                {"eff": new_eff, "uid": u["unit_id"]},
            )
            u["new_effectiveness"] = new_eff

        # Update morale (losing side loses more morale)
        await session.execute(
            sql_text("""
                UPDATE factions
                SET national_morale = GREATEST(0, national_morale - CASE 
                    WHEN faction_id = :fa THEN :la ELSE :lb END)
                WHERE faction_id IN (:fa, :fb)
            """),
            {"fa": faction_a, "la": int(damage_to_a / 5), "fb": faction_b, "lb": int(damage_to_b / 5)},
        )

        winner = faction_a if strength_a > strength_b else faction_b
        summary = (
            f"Combat at {sector['sector_name']}: "
            f"{faction_a} (str={strength_a:.0f}) vs {faction_b} (str={strength_b:.0f}). "
            f"Advantage: {winner}. "
            f"Damage: {faction_a} takes {damage_to_a:.0f}, {faction_b} takes {damage_to_b:.0f}."
        )
        logger.info(summary)

        return {
            "sector": sector["sector_name"],
            "sector_id": sector_id,
            "faction_a": faction_a,
            "faction_b": faction_b,
            "strength_a": round(strength_a, 1),
            "strength_b": round(strength_b, 1),
            "damage_to_a": round(damage_to_a, 1),
            "damage_to_b": round(damage_to_b, 1),
            "result": "combat",
            "summary": summary,
        }

    async def _update_sector_control(self, tick: int) -> list[dict]:
        """Update sector control based on which faction has units present."""
        changes = []
        async with self._session_factory() as session:
            # Build a map of sectors to their sole occupier
            # We need to check sectors that have ONLY one faction
            result2 = await session.execute(
                sql_text("""
                    SELECT s.sector_id, s.name, s.controlling_faction_id,
                           MIN(u.faction_id) AS sole_faction
                    FROM sectors s
                    JOIN units u ON u.current_sector_id = s.sector_id
                    WHERE u.combat_effectiveness > 0
                    GROUP BY s.sector_id, s.name, s.controlling_faction_id
                    HAVING COUNT(DISTINCT u.faction_id) = 1
                """)
            )
            sole_occupations = result2.mappings().all()

            captured = [occ for occ in sole_occupations if occ["sole_faction"] != occ["controlling_faction_id"]]
            if captured:
                await session.execute(
                    sql_text("UPDATE sectors SET controlling_faction_id = :faction WHERE sector_id = :sid"),
                    [{"faction": occ["sole_faction"], "sid": occ["sector_id"]} for occ in captured]
                )

            for occ in captured:
                change = {
                    "sector": occ["name"],
                    "sector_id": occ["sector_id"],
                    "from": occ["controlling_faction_id"],
                    "to": occ["sole_faction"],
                }
                changes.append(change)
                await self._log_tick(tick, "resolve", None, "sector_captured", change)
                logger.info(
                    "SECTOR CAPTURED: %s — %s → %s",
                    occ["name"], occ["controlling_faction_id"], occ["sole_faction"],
                )

            await session.commit()
        return changes

    async def _phase_reflect(self, tick: int) -> dict:
        """Check and generate reflections for each agent."""
        results = {}
        for agent_id, agent in self._agents.items():
            reflections = await agent.memory.check_and_generate_reflections()
            if reflections:
                results[agent_id] = [r["description"][:100] for r in reflections]
                for r in reflections:
                    await self._log_tick(tick, "reflect", agent_id, "reflection_generated", {
                        "description": r["description"][:200],
                    })
        return results

    # ------------------------------------------------------------------
    # Win condition checks
    # ------------------------------------------------------------------

    async def _check_win_conditions(self, tick: int) -> str | None:
        """Check if any win condition is met. Returns winner faction_id or None."""
        async with self._session_factory() as session:
            # Check capital capture
            result = await session.execute(
                sql_text("""
                    SELECT sector_id, name, controlling_faction_id
                    FROM sectors
                    WHERE is_capital = TRUE
                """)
            )
            capitals = result.mappings().all()

            for cap in capitals:
                # Capital controlled by the enemy?
                if cap["controlling_faction_id"] and cap["sector_id"].startswith("blue") and cap["controlling_faction_id"] == "red_team":
                    logger.info("Red team captured Blue capital!")
                    return "red_team"
                if cap["controlling_faction_id"] and cap["sector_id"].startswith("red") and cap["controlling_faction_id"] == "blue_team":
                    logger.info("Blue team captured Red capital!")
                    return "blue_team"

            # Check morale
            result = await session.execute(
                sql_text("SELECT faction_id, national_morale FROM factions")
            )
            factions = result.mappings().all()
            for f in factions:
                if f["national_morale"] <= 0:
                    winner = "red_team" if f["faction_id"] == "blue_team" else "blue_team"
                    logger.info("%s morale collapsed! Winner: %s", f["faction_id"], winner)
                    return winner

            # Check max ticks
            if tick >= MAX_TICKS:
                logger.info("Max ticks (%d) reached — draw.", MAX_TICKS)
                return "draw"

        return None

    # ------------------------------------------------------------------
    # Auto-advance background loop
    # ------------------------------------------------------------------

    async def start_auto_advance(self, interval_seconds: int = 30) -> None:
        """Start the autonomous tick loop."""
        if self._running:
            logger.warning("Simulation already running.")
            return
        self._running = True
        async with self._session_factory() as session:
            await session.execute(
                sql_text("""
                    UPDATE game_state
                    SET status = 'running',
                        started_at = :now,
                        tick_interval_seconds = :interval
                    WHERE id = 1
                """),
                {"now": datetime.now(timezone.utc).replace(tzinfo=None), "interval": interval_seconds},
            )
            await session.commit()

        self._task = asyncio.create_task(self._auto_loop(interval_seconds))
        logger.info("Auto-advance started with interval %ds", interval_seconds)

    async def stop(self) -> None:
        """Stop the autonomous tick loop."""
        self._running = False
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None
        async with self._session_factory() as session:
            await session.execute(
                sql_text("UPDATE game_state SET status = 'paused' WHERE id = 1")
            )
            await session.commit()
        logger.info("Simulation stopped.")

    async def _auto_loop(self, interval: int) -> None:
        """Background loop that advances ticks on a timer."""
        while self._running:
            try:
                result = await self.advance_tick()
                if result.get("winner"):
                    break
                await asyncio.sleep(interval)
            except asyncio.CancelledError:
                break
            except Exception:
                logger.exception("Error in auto-advance loop")
                await asyncio.sleep(5)  # Brief pause before retry

    # ------------------------------------------------------------------
    # Tick logging
    # ------------------------------------------------------------------

    async def _log_tick(
        self, tick: int, phase: str, agent_id: str | None,
        event_type: str, detail: dict
    ) -> None:
        """Write a structured log entry to the tick_log table."""
        try:
            async with self._session_factory() as session:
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
        except Exception:
            logger.exception("Failed to log tick event")
