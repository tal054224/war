"""
Battalion-commander-specific tactical tools.

Battalion Commander Tools — tactical, local:
  - issue_order: Issue an operational order (move/attack/defend/retreat) to a unit
  - request_unit_status: Get status of commanded units
  - get_local_map: Own units + one-hop neighboring sectors, with direction/distance
  - read_directives: Read objectives from the general
  - consult_intel: Same-tick pull consultation with the intel officer
  - send_situation_report: Send a sitrep up to the general
"""

import logging
import math

import networkx as nx
from sqlalchemy import text as sql_text

from agent.tools.shared import (
    _fetch_inbox_messages,
    _get_superior_agent_id,
    _send_inbox_message,
)
from agent.tools.intel_officer import consult_intel as consult_intel_assessment
from core.constants import TERRAIN_DEFENSE_BONUS

logger = logging.getLogger(__name__)

# Ordered compass points for angle → direction lookup (clockwise from East).
# Screen coords: dx > 0 = East, dy > 0 = South — matches atan2(dy, dx).
_COMPASS = ("E", "SE", "S", "SW", "W", "NW", "N", "NE")

_VALID_ACTIONS = frozenset({"move", "attack", "defend", "retreat"})


def _node_attrs(graph: nx.Graph, sector_id: str) -> dict:
    return graph.nodes[sector_id] if graph.has_node(sector_id) else {}


def _direction(dx: int, dy: int) -> str:
    """
    Return a compass direction (N/NE/E/SE/S/SW/W/NW) for a map-coordinate delta.

    Screen-coordinate convention: dx > 0 = East, dy > 0 = South.
    Uses angle binning into 45° slices rather than a linear threshold scan.
    """
    if dx == 0 and dy == 0:
        return "same location"
    angle = math.degrees(math.atan2(dy, dx)) % 360
    return _COMPASS[int((angle + 22.5) / 45) % 8]


async def _get_local_map(
    session_factory, agent_id, faction_id,
    sector_graph: nx.Graph,
) -> str:
    """
    Battalion commander's tactical map: own units, own sectors, and sectors one hop away.

    Uses two DB queries:
      1. Own units + their current sector (dynamic: positions + effectiveness change each tick).
      2. Neighbor sectors: only controlling_faction + enemy count (dynamic).
    Static topology (adjacency, terrain, positions) comes from the pre-built
    NetworkX graph — no SQL for the map structure.
    """
    enemy_faction = "red_team" if faction_id == "blue_team" else "blue_team"

    async with session_factory() as session:
        result = await session.execute(
            sql_text("""
                SELECT u.unit_id, u.name, u.unit_type, u.combat_effectiveness, u.status,
                       s.sector_id, s.controlling_faction_id
                FROM units u
                JOIN sectors s ON u.current_sector_id = s.sector_id
                WHERE u.commander_agent_id = :agent
                ORDER BY u.unit_id
            """),
            {"agent": agent_id},
        )
        own_units = result.mappings().all()

        if not own_units:
            return "You currently have no units under your command."

        # Pending (in-flight) orders per unit, so the commander can see a unit is
        # already executing an order and does not re-issue it every tick.
        pending_orders: dict = {}
        unit_ids = [u["unit_id"] for u in own_units]
        if unit_ids:
            result = await session.execute(
                sql_text("""
                    SELECT unit_id, action_type, target_sector_id, ticks_remaining
                    FROM active_orders
                    WHERE status = 'pending' AND unit_id = ANY(:ids)
                """),
                {"ids": unit_ids},
            )
            pending_orders = {r["unit_id"]: r for r in result.mappings().all()}

        own_sectors: dict = {u["sector_id"]: u for u in own_units}

        # Enemies standing in the SAME sector as one of your units. Only a bare
        # count — no further intel (per design: you only detect co-located enemies).
        same_sector_enemies: dict = {}
        own_sector_ids = list(own_sectors)
        if own_sector_ids:
            result = await session.execute(
                sql_text("""
                    SELECT current_sector_id, COUNT(*) AS enemy_count
                    FROM units
                    WHERE faction_id = :enemy AND combat_effectiveness > 0
                      AND current_sector_id = ANY(:ids)
                    GROUP BY current_sector_id
                """),
                {"enemy": enemy_faction, "ids": own_sector_ids},
            )
            same_sector_enemies = {
                r["current_sector_id"]: r["enemy_count"] for r in result.mappings().all()
            }

        # One-hop neighbors via NetworkX — no SQL needed for topology.
        # neighbor_links: neighbor_id -> (own_sid, travel_time_ticks)
        neighbor_links: dict[str, tuple[str, int]] = {}
        for own_sid in own_sectors:
            if own_sid not in sector_graph:
                continue
            for neighbor_id in sector_graph.neighbors(own_sid):
                if neighbor_id not in own_sectors and neighbor_id not in neighbor_links:
                    travel_time = sector_graph[own_sid][neighbor_id]["travel_time_ticks"]
                    neighbor_links[neighbor_id] = (own_sid, travel_time)

        neighbor_ids = list(neighbor_links)

        # Only query dynamic data for neighbors: who controls them + enemy unit count.
        neighbor_dynamic: dict = {}
        if neighbor_ids:
            result = await session.execute(
                sql_text("""
                    SELECT
                        s.sector_id,
                        s.controlling_faction_id,
                        COUNT(u.unit_id) FILTER (
                            WHERE u.faction_id = :enemy AND u.combat_effectiveness > 0
                        ) AS enemy_count
                    FROM sectors s
                    LEFT JOIN units u ON u.current_sector_id = s.sector_id
                    WHERE s.sector_id = ANY(:ids)
                    GROUP BY s.sector_id, s.controlling_faction_id
                """),
                {"enemy": enemy_faction, "ids": neighbor_ids},
            )
            neighbor_dynamic = {r["sector_id"]: r for r in result.mappings().all()}

    lines = ["=== LOCAL TACTICAL FACTS ===", "YOUR UNITS:"]
    for u in own_units:
        eff = u["combat_effectiveness"]
        emoji = "🟢" if eff >= 70 else "🟡" if eff >= 40 else "🔴"
        attrs = _node_attrs(sector_graph, u["sector_id"])
        order = pending_orders.get(u["unit_id"])
        if order:
            order_str = (
                f" ORDER=IN_PROGRESS ({order['action_type']}→{order['target_sector_id']}, "
                f"ETA={order['ticks_remaining']} ticks — do NOT re-issue)"
            )
        else:
            order_str = " ORDER=none (awaiting orders)"
        enemies_here = same_sector_enemies.get(u["sector_id"], 0)
        contact_str = (
            f" ⚔️ ENEMY_IN_SECTOR={enemies_here} (engaged here)" if enemies_here else ""
        )
        lines.append(
            f"  {emoji} unit_id={u['unit_id']} type={u['unit_type']} eff={eff}% "
            f"status={u['status']} sector_id={u['sector_id']} "
            f"sector_name={attrs.get('name', u['sector_id'])} terrain={attrs.get('terrain_type', '?')}"
            f"{order_str}{contact_str}"
        )

    lines.append("\nYOUR SECTORS:")
    for s_id, u in own_sectors.items():
        attrs = _node_attrs(sector_graph, s_id)
        bonus = TERRAIN_DEFENSE_BONUS.get(attrs.get("terrain_type", ""), 1.0)
        lines.append(
            f"  • sector_id={s_id} name={attrs.get('name', s_id)} terrain={attrs.get('terrain_type', '?')} "
            f"defense_bonus={bonus} controlled_by={u['controlling_faction_id'] or 'Neutral'} "
            f"strategic_value={attrs.get('strategic_value', '?')}"
        )

    if neighbor_links:
        lines.append("\nNEIGHBORING SECTORS (one hop):")
        for nid, (own_sid, travel_time) in sorted(neighbor_links.items()):
            origin_attrs = _node_attrs(sector_graph, own_sid)
            n_attrs = _node_attrs(sector_graph, nid)
            n_dyn = neighbor_dynamic.get(nid, {})
            direction = _direction(
                n_attrs.get("pos_x", 0) - origin_attrs.get("pos_x", 0),
                n_attrs.get("pos_y", 0) - origin_attrs.get("pos_y", 0),
            )
            bonus = TERRAIN_DEFENSE_BONUS.get(n_attrs.get("terrain_type", ""), 1.0)
            control = n_dyn.get("controlling_faction_id") or "Neutral/Contested"
            enemy_count = n_dyn.get("enemy_count", 0)
            lines.append(
                f"  • sector_id={nid} name={n_attrs.get('name', nid)} terrain={n_attrs.get('terrain_type', '?')} "
                f"defense_bonus={bonus} direction={direction} from={own_sid} travel_time={travel_time} "
                f"controlled_by={control} enemy_count={enemy_count}"
            )
    else:
        lines.append("")
        lines.append("No neighboring sectors detected.")

    return "\n".join(lines)


def create_battalion_tools(
    agent_id, faction_id, clearance_level, current_tick_fn, session_factory,
    sector_graph: nx.Graph | None = None, intel_rng=None,
):
    """Create battalion-commander-specific tactical tools bound to an agent's identity.

    intel_rng is an optional injected RNG source for deterministic consult_intel tests.
    """
    _sector_graph = sector_graph if sector_graph is not None else nx.Graph()

    async def issue_order(
        unit_id: str, action_type: str, target_sector_id: str, force: bool = False
    ) -> str:
        """Issue move/attack/defend/retreat orders to a unit.

        If the unit already has an order to a DIFFERENT action/destination, this
        redirects it immediately (the old order is cancelled) — use this to react
        to emergencies. If the unit already has the SAME order in progress,
        re-issuing is blocked by default to avoid resetting its countdown (which
        would freeze the unit in place); pass force=True to deliberately override
        and restart it anyway.
        """
        if action_type not in _VALID_ACTIONS:
            return f"ERROR: Invalid action_type '{action_type}'. Must be one of: {', '.join(sorted(_VALID_ACTIONS))}."

        try:
            async with session_factory() as session:
                async with session.begin():
                    result = await session.execute(
                        sql_text("""
                            SELECT u.unit_id, u.current_sector_id, u.combat_effectiveness,
                                   c.travel_time_ticks
                            FROM units u
                            LEFT JOIN sector_connections c ON
                                (c.sector_a_id = u.current_sector_id AND c.sector_b_id = :target) OR
                                (c.sector_a_id = :target AND c.sector_b_id = u.current_sector_id)
                            WHERE u.unit_id = :unit_id AND u.commander_agent_id = :commander
                        """),
                        {"unit_id": unit_id, "commander": agent_id, "target": target_sector_id},
                    )
                    unit = result.mappings().first()

                    if not unit:
                        return f"ERROR: Unit '{unit_id}' not found or not under your command."
                    if unit["combat_effectiveness"] <= 0:
                        return "ERROR: Unit destroyed."

                    travel_time = unit["travel_time_ticks"]
                    if travel_time is None:
                        if action_type == "defend":
                            travel_time = 0
                        else:
                            return f"ERROR: Sector '{target_sector_id}' not connected."

                    # Idempotent re-issue guard: if this unit already has a pending
                    # order for the SAME action+target, re-issuing would cancel the
                    # in-flight order and reset its countdown, livelocking the unit
                    # so the move never resolves. Block it UNLESS the commander
                    # explicitly forces an override (e.g. to deliberately restart).
                    # A DIFFERENT order (new destination/action) always supersedes,
                    # so the commander can still redirect forces in an emergency.
                    if not force:
                        existing = await session.execute(
                            sql_text(
                                "SELECT ticks_remaining FROM active_orders"
                                " WHERE unit_id = :uid AND status = 'pending'"
                                " AND action_type = :action AND target_sector_id = :target"
                            ),
                            {"uid": unit_id, "action": action_type, "target": target_sector_id},
                        )
                        existing_row = existing.mappings().first()
                        if existing_row is not None:
                            eta = existing_row["ticks_remaining"]
                            return (
                                f"No change: {unit_id} is already executing {action_type} to "
                                f"{target_sector_id} (ETA: {eta} ticks). To redirect it elsewhere, "
                                f"issue a new target; to deliberately restart this same order, "
                                f"call again with force=True."
                            )

                    # Supersede any existing pending order (redirect or forced restart).
                    await session.execute(
                        sql_text(
                            "UPDATE active_orders SET status = 'cancelled'"
                            " WHERE unit_id = :uid AND status = 'pending'"
                        ),
                        {"uid": unit_id},
                    )
                    await session.execute(
                        sql_text("""
                            INSERT INTO active_orders
                                (tick_issued, agent_id, unit_id, action_type,
                                 target_sector_id, ticks_remaining, status)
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
                result = await session.execute(
                    sql_text("""
                        SELECT u.unit_id, u.unit_type, u.current_sector_id,
                               u.combat_effectiveness, u.status, s.terrain_type
                        FROM units u
                        JOIN sectors s ON u.current_sector_id = s.sector_id
                        WHERE u.commander_agent_id = :commander
                        ORDER BY u.unit_id
                    """),
                    {"commander": agent_id},
                )
                units = result.mappings().all()

                pending_orders: dict = {}
                unit_ids = [u["unit_id"] for u in units]
                if unit_ids:
                    result = await session.execute(
                        sql_text("""
                            SELECT unit_id, action_type, target_sector_id, ticks_remaining
                            FROM active_orders
                            WHERE status = 'pending' AND unit_id = ANY(:ids)
                        """),
                        {"ids": unit_ids},
                    )
                    pending_orders = {r["unit_id"]: r for r in result.mappings().all()}

            if not units:
                return "No units under your command."

            def _order_str(unit_id: str) -> str:
                o = pending_orders.get(unit_id)
                if o:
                    return (
                        f" — IN-FLIGHT ORDER: {o['action_type']}→{o['target_sector_id']}"
                        f" (ETA {o['ticks_remaining']} ticks, do not re-issue)"
                    )
                return " — no active order"

            return "\n".join(
                f"• {u['unit_id']} ({u['unit_type']}) — {u['current_sector_id']}"
                f" ({u['terrain_type']}) — {u['combat_effectiveness']}% — {u['status']}"
                f"{_order_str(u['unit_id'])}"
                for u in units
            )
        except Exception as e:
            logger.exception("Error in request_unit_status: %s", e)
            return f"ERROR: {e}"

    async def get_local_map() -> str:
        """Get your local tactical map: your units, your sectors, and sectors one hop away with direction/distance/contact."""
        try:
            return await _get_local_map(session_factory, agent_id, faction_id, _sector_graph)
        except Exception as e:
            logger.exception("Error in get_local_map: %s", e)
            return f"ERROR: {e}"

    async def read_directives() -> str:
        """Read objectives addressed to you from your general."""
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

    async def send_situation_report(content: str, priority: bool = False) -> str:
        """Send a sitrep up to your general."""
        try:
            superior = await _get_superior_agent_id(session_factory, agent_id)
            if not superior:
                return "ERROR: No general found in your chain of command."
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
            return "Sitrep sent to your general."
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
        issue_order,
        request_unit_status,
        get_local_map,
        read_directives,
        consult_intel,
        send_situation_report,
    ]
