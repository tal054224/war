"""
Orchestrator — the tick engine for the war simulation.

Manages the game clock and coordinates the Generative Agents architecture:
  Phase 1: Observe    — Inject world-state observations as memories per agent
  Phase 2: Diplomacy  — Bounded PM↔PM exchanges for talks accepted last tick
  Phase 3: Plan       — All agents run concurrently (one step per tick)
  Phase 3.5: Interrupt — Bounded post-plan sweep for priority same-tick mail (ADR 0003)
  Phase 4: Commit     — Lock orders, decrement ticks_remaining on existing orders
  Phase 5: Resolve    — Execute ready orders, resolve combat, update world state
  Phase 6: Reflect    — Check importance threshold, generate reflections

Supports both manual tick advance (POST /api/advance-tick) and autonomous
background execution (POST /api/start-simulation).
"""

import asyncio
import json
import logging
import os
import uuid
from collections import OrderedDict
from datetime import datetime, timezone

import networkx as nx
from sqlalchemy import text as sql_text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from agent.agent import WarAgent
from agent.memory import resolve_memory_budget
from agent.roles import RoleFactory
from agent.tools.battalion import _get_local_map
from agent.tools.shared import _get_general_snapshot, _get_pm_snapshot, _send_inbox_message, _fetch_urgent_same_tick_messages
from core.constants import TERRAIN_DEFENSE_BONUS, UNIT_TYPE_MATCHUP

logger = logging.getLogger(__name__)

MAX_TICKS = int(os.getenv("MAX_TICKS", "50"))
MAX_DIPLOMACY_ROUNDS = int(os.getenv("MAX_DIPLOMACY_ROUNDS", "5"))


from pydantic import BaseModel as _PydanticBase


class FeatureFlags(_PydanticBase):
    """Per-simulation feature toggles. All enabled by default."""
    enable_press: bool = True
    enable_intel_officer: bool = True
    enable_common_people: bool = True
    enable_diplomacy: bool = True

    def disabled_roles(self) -> set[str]:
        """Returns the set of agent roles that should be skipped this simulation."""
        disabled: set[str] = set()
        if not self.enable_press:
            disabled.add("press")
        if not self.enable_intel_officer:
            disabled.add("intel_officer")
        if not self.enable_common_people:
            disabled.add("common_people")
        return disabled
        return disabled


def _extract_agreement(response: str) -> str | None:
    """
    Pull the 'AGREEMENT: ...' line from a diplomacy response, if present.

    Returns the agreement text (everything after 'AGREEMENT:'), or None if not found.
    """
    for line in response.splitlines():
        stripped = line.strip()
        if stripped.upper().startswith("AGREEMENT:"):
            return stripped[len("AGREEMENT:"):].strip()
    return None


def _extract_intent(response: str) -> str:
    """
    Pull the 'INTENT: ...' line the agent is asked to emit as its rationale.

    Falls back to the trimmed full response if the agent didn't follow the format,
    so a non-compliant tick still stores some signal rather than nothing.
    """
    if not response:
        return ""
    for line in response.splitlines():
        stripped = line.strip()
        if stripped.upper().startswith("INTENT:"):
            return stripped[len("INTENT:"):].strip()
    return response.strip()


class Orchestrator:
    """
    The simulation engine. Coordinates agents, game state, and the tick loop.
    """

    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        on_broadcast=None,
    ) -> None:
        self._session_factory = session_factory
        self._on_broadcast = on_broadcast
        self._agents: dict[str, WarAgent] = {}
        self._current_tick = 0
        self._running = False
        self._task: asyncio.Task | None = None
        # Static sector graph loaded once at startup.
        # Nodes carry: name, terrain_type, pos_x, pos_y, strategic_value
        # Edges carry: travel_time_ticks
        self._sector_graph: nx.Graph = nx.Graph()
        # Per-instance exchange cap; override in tests for determinism.
        self._max_diplomacy_exchanges: int = MAX_DIPLOMACY_ROUNDS
        # Per-simulation feature flags (all on by default).
        self._feature_flags: FeatureFlags = FeatureFlags()

    def set_features(self, flags: FeatureFlags) -> None:
        """Update the active feature flags. Call before starting a simulation."""
        self._feature_flags = flags
        logger.info(
            "Feature flags set: press=%s, intel_officer=%s, common_people=%s, diplomacy=%s",
            flags.enable_press, flags.enable_intel_officer,
            flags.enable_common_people, flags.enable_diplomacy,
        )

    def get_features(self) -> FeatureFlags:
        """Return the current feature flags."""
        return self._feature_flags

    async def initialize(self) -> None:
        """Load all agents and the static sector graph from the DB."""
        async with self._session_factory() as session:
            result = await session.execute(
                sql_text("""
                    SELECT agent_id, name, role, faction_id, clearance_level,
                           memory_budget_chars
                    FROM agents
                """)
            )
            agents_data = result.mappings().all()

            # Load current tick
            result = await session.execute(
                sql_text("SELECT current_tick FROM game_state WHERE id = 1")
            )
            self._current_tick = result.scalar_one_or_none() or 0

            # Build static sector graph (sectors don't move; only controlling_faction changes).
            result = await session.execute(sql_text(
                "SELECT sector_id, name, terrain_type, pos_x, pos_y, strategic_value FROM sectors"
            ))
            for row in result.mappings():
                self._sector_graph.add_node(row["sector_id"], **{k: v for k, v in row.items() if k != "sector_id"})

            result = await session.execute(sql_text(
                "SELECT sector_a_id, sector_b_id, travel_time_ticks FROM sector_connections"
            ))
            for conn in result.mappings():
                self._sector_graph.add_edge(
                    conn["sector_a_id"], conn["sector_b_id"],
                    travel_time_ticks=conn["travel_time_ticks"],
                )

        logger.info(
            "Sector graph loaded: %d sectors, %d connections",
            self._sector_graph.number_of_nodes(),
            self._sector_graph.number_of_edges(),
        )

        for a in agents_data:
            agent = WarAgent(
                agent_id=a["agent_id"],
                name=a["name"],
                role=a["role"],
                faction_id=a["faction_id"],
                clearance_level=a["clearance_level"],
                current_tick=self._current_tick,
                session_factory=self._session_factory,
                sector_graph=self._sector_graph,
                memory_budget_chars=a["memory_budget_chars"],
            )
            self._agents[a["agent_id"]] = agent
            logger.info("Initialized agent: %s (%s, %s)", a["agent_id"], a["role"], a["faction_id"])

        logger.info("Orchestrator initialized with %d agents at tick %d", len(self._agents), self._current_tick)

    async def advance_tick(self) -> dict:
        """
        Run all 5 phases of a single tick. Returns a summary of what happened.
        """
        # Reserve the next tick number, but only commit it to in-memory state
        # once the tick completes successfully. This prevents "skipped" tick
        # numbers when a transient exception aborts mid-tick in auto mode.
        tick = self._current_tick + 1
        logger.info("=" * 60)
        logger.info("TICK %d STARTING", tick)
        logger.info("=" * 60)

        # Update tick for all agents
        for agent in self._agents.values():
            agent.set_tick(tick)

        await self._broadcast({"type": "tick_started", "tick": tick})

        summary = {"tick": tick, "phases": {}}

        # Phase 1: Observe
        logger.info("--- Phase 1: OBSERVE ---")
        observe_results = await self._phase_observe(tick)
        summary["phases"]["observe"] = observe_results

        # Phase 2: Diplomacy — bounded PM↔PM exchanges for talks accepted last tick.
        # Runs before the cognitive loop so agents can plan with the exchange's outcome.
        logger.info("--- Phase 2: DIPLOMACY ---")
        if self._feature_flags.enable_diplomacy:
            diplomacy_results = await self._phase_diplomacy(tick)
        else:
            diplomacy_results = {"skipped": "diplomacy disabled by feature flag"}
        summary["phases"]["diplomacy"] = diplomacy_results

        # Phase 3: Plan (simultaneous agent cognitive loop)
        logger.info("--- Phase 3: PLAN ---")
        plan_results = await self._phase_plan(tick)
        summary["phases"]["plan"] = plan_results

        # Phase 3.5: Interrupt — bounded post-plan sweep for priority same-tick mail.
        # Runs once, non-recursively, after plan and before commit so urgent intel
        # can change this tick's orders before they are locked (ADR 0003).
        logger.info("--- Phase 3.5: INTERRUPT ---")
        interrupt_results = await self._phase_interrupt(tick)
        summary["phases"]["interrupt"] = interrupt_results

        # Phase 4: Commit
        logger.info("--- Phase 4: COMMIT ---")
        commit_results = await self._phase_commit(tick)
        summary["phases"]["commit"] = commit_results

        # Phase 5: Resolve
        logger.info("--- Phase 5: RESOLVE ---")
        resolve_results = await self._phase_resolve(tick)
        summary["phases"]["resolve"] = resolve_results

        # Phase 6: Reflect
        logger.info("--- Phase 6: REFLECT ---")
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

        # Snapshot the full world as of this tick so any past moment can be
        # reconstructed accurately (per ADR 0001: per-tick snapshots).
        await self._write_snapshot(tick)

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
        self._current_tick = tick
        await self._broadcast({"type": "tick_completed", "tick": tick})
        if winner:
            await self._broadcast(
                {"type": "status_changed", "status": "finished", "winner": winner}
            )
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
                # Stash for use as the retrieval query at plan time (this tick's
                # situation report is the most relevant query for recalling why
                # the agent acted around these same units/sectors before).
                agent.last_observation = observation
                memory = await agent.memory.create_memory(observation, memory_type="observation")
                await self._log_tick(tick, "observe", agent_id, "observation_injected", {
                    "description": observation[:200],
                    "importance": memory["importance_score"],
                })
                results[agent_id] = observation[:200]

        return results

    async def _generate_observation(self, agent: WarAgent, tick: int) -> str:
        """
        Generate a role-scoped natural-language observation for an agent.

        Battalion commanders get their local tactical map (own units + one-hop
        neighbors). Generals and the PM get the faction-wide strategic snapshot
        (territory %, per-front rollup) — no per-unit detail, no full-board dump.
        """
        # Recent combat results, filtered to this agent's faction
        async with self._session_factory() as session:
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

        relevant_combats = []
        for cr in combat_results:
            detail = cr["detail"] if isinstance(cr["detail"], dict) else json.loads(cr["detail"])
            if detail.get("faction_a") == agent.faction_id or detail.get("faction_b") == agent.faction_id:
                relevant_combats.append(detail)

        lines = [f"=== Situation Report — Tick {tick} ==="]

        if agent.role == "battalion_cmdr":
            local_map = await _get_local_map(
                self._session_factory, agent.agent_id, agent.faction_id,
                self._sector_graph,
            )
            lines.append(local_map)
        else:
            # general or pm: strategic, faction-wide aggregate view. The PM's
            # snapshot deliberately omits the per-front battalion rollup (it
            # commands the General, not the battalions).
            if agent.role == "pm":
                strategic = await _get_pm_snapshot(
                    self._session_factory, agent.faction_id, agent_id=agent.agent_id
                )
            else:
                strategic = await _get_general_snapshot(self._session_factory, agent.faction_id)
            lines.append(strategic)

        if relevant_combats:
            lines.append("\nCOMBAT RESULTS FROM PREVIOUS TICK:")
            for c in relevant_combats:
                lines.append(f"  ⚔️ {c.get('summary', 'Combat occurred')}")

        return "\n".join(lines)

    async def _phase_plan(self, tick: int) -> dict:
        """
        Run every loaded agent once as a single concurrent agent-step.

        No role-tier orchestration is enforced here. Inter-agent command flow now
        propagates through inbox delivery over successive ticks.
        """
        results = {}
        tasks = {}
        disabled_roles = self._feature_flags.disabled_roles()
        for aid in sorted(self._agents):
            agent = self._agents[aid]
            if agent.role in disabled_roles:
                logger.info("Skipping agent %s (role=%s disabled by feature flag)", aid, agent.role)
                continue
            context = self._build_plan_context(agent, tick)
            tasks[aid] = asyncio.create_task(self._run_agent_safe(agent, context, tick))

        if tasks:
            responses = await asyncio.gather(*tasks.values(), return_exceptions=True)
            for aid, response in zip(tasks.keys(), responses):
                if isinstance(response, Exception):
                    logger.error("Agent %s (%s) failed: %s", aid, self._agents[aid].role, response)
                    results[aid] = f"ERROR: {response}"
                elif isinstance(response, BaseException):
                    raise response
                else:
                    results[aid] = str(response)[:200]

        return results

    def _build_plan_context(self, agent: WarAgent, tick: int) -> str:
        """Role-tailored planning brief from the shared role behavior contract."""
        behavior = RoleFactory.for_role(agent.role)
        return behavior.build_plan_context(agent.name, tick)

    # ------------------------------------------------------------------
    # Diplomacy (Phase 2: runs before the plan phase, exchanges from prior tick)
    # ------------------------------------------------------------------

    async def _phase_diplomacy(self, tick: int) -> dict:
        """
        Run bounded PM↔PM conversations for talks accepted in the previous tick.

        Timing: runs between observe and plan so both PMs enter the cognitive
        loop already holding the exchange's outcome in their memories.

        Tools (request_talks, accept_talks, decline_talks) emit their own events
        to the event stream when called. This phase only handles the exchange itself.
        Emits: diplomacy_session_started, diplomacy_turn, diplomacy_agreement
        (if reached), diplomacy_session_complete.
        """
        accepted_talks = await self._find_accepted_talks(tick)
        results: dict[str, str] = {}

        for item in accepted_talks:
            acceptor_id: str = item["acceptor_id"]
            requester_id: str = item["requester_id"]
            opening_message: str = item["opening_message"]

            await self._log_tick(tick, "diplomacy", acceptor_id, "diplomacy_session_started", {
                "acceptor_id": acceptor_id,
                "requester_id": requester_id,
            })

            outcome = await self._run_diplomacy_session(
                tick, requester_id, acceptor_id, opening_message
            )
            results[f"{requester_id}_vs_{acceptor_id}"] = outcome

        return results

    async def _find_accepted_talks(self, tick: int) -> list[dict]:
        """
        Return accepted talk pairs from the previous tick, each with their opening message.

        Looks back one tick so agents act on exchange outcomes in the same tick
        the exchange runs (N+2 pattern: request N, accept N+1, exchange N+2).
        Each entry: {acceptor_id, requester_id, opening_message}.
        """
        async with self._session_factory() as session:
            result = await session.execute(
                sql_text("""
                    SELECT sender_agent_id, target_agent_id
                    FROM intelligence_reports
                    WHERE topic = 'talk_accepted' AND tick_published = :prev_tick
                """),
                {"prev_tick": max(0, tick - 1)},
            )
            accepted_rows = result.mappings().all()

        items: list[dict] = []
        for row in accepted_rows:
            acceptor_id = row["sender_agent_id"]
            requester_id = row["target_agent_id"]
            async with self._session_factory() as session:
                result = await session.execute(
                    sql_text("""
                        SELECT content
                        FROM intelligence_reports
                        WHERE topic = 'talk_request'
                          AND sender_agent_id = :requester
                          AND target_agent_id = :acceptor
                        ORDER BY tick_published DESC
                        LIMIT 1
                    """),
                    {"requester": requester_id, "acceptor": acceptor_id},
                )
                req_row = result.mappings().first()
            opening_message = req_row["content"] if req_row else "(no opening message)"
            items.append({
                "acceptor_id": acceptor_id,
                "requester_id": requester_id,
                "opening_message": opening_message,
            })

        return items

    def _build_diplomacy_context(
        self,
        current_speaker_id: str,
        other_id: str,
        transcript: list[str],
        exchange_num: int,
        max_exchanges: int,
    ) -> str:
        """
        Build the prompt context for one diplomatic exchange.

        The agent sees the full transcript and knows how many exchanges remain.
        To record a non-binding agreement, emit a line starting with 'AGREEMENT:'.
        To end talks without agreement, emit 'END_TALKS'.
        """
        transcript_text = "\n".join(transcript)
        remaining = max_exchanges - exchange_num
        return (
            f"=== DIPLOMATIC TALKS (exchange {exchange_num + 1}/{max_exchanges}) ===\n"
            f"You are {current_speaker_id}, negotiating with {other_id}.\n\n"
            f"TRANSCRIPT SO FAR:\n{transcript_text}\n\n"
            f"Exchanges remaining: {remaining}\n\n"
            "Respond to continue the negotiation. "
            "If you reach an agreement, start your response with 'AGREEMENT: <text>'. "
            "To end talks without agreement, write 'END_TALKS' anywhere in your response.\n\n"
            "IMPORTANT: Any agreement is purely non-binding — you may honor it, ignore it, "
            "or betray it in future ticks as your strategy dictates. "
            "You are free to be deceptive, buy time, or use talks for intelligence."
        )

    async def _run_diplomacy_session(
        self,
        tick: int,
        requester_id: str,
        acceptor_id: str,
        opening_message: str,
    ) -> str:
        """
        Run a bounded alternating PM↔PM exchange, completing within this tick.

        The acceptor speaks first (they just agreed); then speakers alternate.
        Stops after _max_diplomacy_exchanges exchanges, on END_TALKS, or on AGREEMENT:.
        """
        pm_requester = self._agents.get(requester_id)
        pm_acceptor = self._agents.get(acceptor_id)

        if pm_requester is None or pm_acceptor is None:
            logger.warning(
                "Diplomacy session skipped: agent not loaded (%s or %s)",
                requester_id, acceptor_id,
            )
            return "skipped"

        transcript: list[str] = [f"{requester_id}: {opening_message}"]
        # Acceptor speaks first (index 0), then requester (index 1), alternating
        speakers = [pm_acceptor, pm_requester]
        agreement_text: str | None = None
        # How the talks ended — persisted with the full transcript so failed
        # negotiations (no agreement) are not lost to the 500-char event log.
        outcome: str = "max_exchanges"

        for exchange_num in range(self._max_diplomacy_exchanges):
            current = speakers[exchange_num % 2]
            other_id = requester_id if current is pm_acceptor else acceptor_id
            context = self._build_diplomacy_context(
                current.agent_id, other_id, transcript, exchange_num, self._max_diplomacy_exchanges
            )

            try:
                briefing = await self._inject_memories(current, context)
                response = await current.run(briefing)
            except Exception as e:
                logger.exception(
                    "Diplomacy agent %s failed at exchange %d", current.agent_id, exchange_num
                )
                response = f"[error: {e}]"

            transcript.append(f"{current.agent_id}: {response}")

            await self._log_tick(tick, "diplomacy", current.agent_id, "diplomacy_turn", {
                "exchange": exchange_num,
                "requester_id": requester_id,
                "acceptor_id": acceptor_id,
                "response": response[:500],
            })

            agreement_text = _extract_agreement(response)
            if agreement_text:
                outcome = "agreement"
                await self._record_diplomatic_agreement(
                    tick, requester_id, acceptor_id, agreement_text, transcript
                )
                break

            if "END_TALKS" in response.upper():
                outcome = "end_talks"
                break

        # Persist the FULL, untruncated transcript for every session — including
        # failed talks — so no negotiation is lost (the event log truncates each
        # turn to 500 chars, and the inbox only records reached agreements).
        await self._record_diplomacy_transcript(
            tick, requester_id, acceptor_id, transcript, outcome, agreement_text
        )

        await self._log_tick(tick, "diplomacy", None, "diplomacy_session_complete", {
            "requester_id": requester_id,
            "acceptor_id": acceptor_id,
            "exchanges": len(transcript) - 1,
            "agreement": agreement_text,
        })

        return "completed"

    async def _record_diplomacy_transcript(
        self,
        tick: int,
        requester_id: str,
        acceptor_id: str,
        transcript: list[str],
        outcome: str,
        agreement_text: str | None,
    ) -> None:
        """
        Persist a full diplomacy session transcript to ``diplomacy_transcripts``.

        Stores every session regardless of outcome (agreement, END_TALKS, or
        exhausted exchanges), keeping the complete untruncated back-and-forth so
        negotiations can be reviewed later. Best-effort: a failed write is logged
        but never aborts the tick.
        """
        try:
            async with self._session_factory() as session:
                await session.execute(
                    sql_text("""
                        INSERT INTO diplomacy_transcripts
                            (tick, requester_id, acceptor_id, exchanges, outcome,
                             agreement_text, transcript)
                        VALUES
                            (:tick, :requester_id, :acceptor_id, :exchanges, :outcome,
                             :agreement_text, :transcript)
                    """),
                    {
                        "tick": tick,
                        "requester_id": requester_id,
                        "acceptor_id": acceptor_id,
                        "exchanges": len(transcript) - 1,
                        "outcome": outcome,
                        "agreement_text": agreement_text,
                        "transcript": "\n".join(transcript),
                    },
                )
                await session.commit()
        except Exception:
            logger.exception(
                "Failed to persist diplomacy transcript (tick %d, %s <-> %s)",
                tick, requester_id, acceptor_id,
            )

    async def _record_diplomatic_agreement(
        self,
        tick: int,
        requester_id: str,
        acceptor_id: str,
        agreement_text: str,
        transcript: list[str],
    ) -> None:
        """
        Record a diplomatic agreement as:
        1. A diplomacy_agreement event in the event stream (tick_log).
        2. Inbox messages to both PMs so they can reference the terms.
        3. A plan memory stored on each PM agent so future ticks can recall it.

        Agreements are purely narrative — no engine enforcement. Either PM
        may honor or betray the agreement in subsequent ticks.
        """
        full_transcript = "\n".join(transcript)
        agreement_content = (
            f"DIPLOMATIC AGREEMENT (tick {tick})\n"
            f"Parties: {requester_id} and {acceptor_id}\n"
            f"Terms: {agreement_text}\n\n"
            f"NOTE: This agreement is non-binding. Either party may betray it.\n\n"
            f"TRANSCRIPT:\n{full_transcript}"
        )

        await self._log_tick(tick, "diplomacy", None, "diplomacy_agreement", {
            "tick": tick,
            "requester_id": requester_id,
            "acceptor_id": acceptor_id,
            "text": agreement_text,
        })

        for recipient_id in [requester_id, acceptor_id]:
            await _send_inbox_message(
                self._session_factory,
                tick,
                None,  # cross-faction
                None,  # system-generated
                recipient_id,
                "agreement",
                agreement_content,
                clearance=5,
                priority=False,
            )

        for agent_id in [requester_id, acceptor_id]:
            agent = self._agents.get(agent_id)
            if agent is not None:
                try:
                    await agent.memory.store_plan(
                        f"Diplomatic agreement at tick {tick}: {agreement_text} "
                        f"(non-binding — I may honor or betray this)"
                    )
                except Exception:
                    logger.exception("Failed to store agreement memory for %s", agent_id)

    # ------------------------------------------------------------------
    # End of diplomacy
    # ------------------------------------------------------------------

    async def _inject_memories(self, agent: WarAgent, context: str) -> str:
        """
        Retrieve the agent's relevant prior memories and prepend them to the
        planning briefing.

        This is where the memory stream (observations, plans, reflections) is
        actually read back into the agent's reasoning — the ADK Agent has no
        memory tool, so without this the stored `plan` memories are never recalled.

        Query = this tick's observation (paper-faithful; naturally surfaces prior
        reasoning about the same units/sectors). Budget is system-enforced per
        agent and cannot be inflated by the agent.
        """
        query = agent.last_observation or context
        budget = resolve_memory_budget(agent.memory_budget_chars)
        block = await agent.memory.retrieve_for_context(query, budget)
        if block:
            return f"{block}\n\n{context}"
        return context

    async def _run_agent_safe(self, agent: WarAgent, context: str, tick: int) -> str:
        """Run an agent with error handling and tick logging."""
        try:
            briefing = await self._inject_memories(agent, context)
            response = await agent.run(briefing)
            # Persist the exact prompt + raw LLM response for god-mode auditing
            # (issue #6). The agent records the literal prompt it built in
            # last_prompt; store the full, untruncated text in the DB.
            await self._persist_reasoning(
                tick, agent.agent_id, agent.last_prompt or briefing, response,
                getattr(agent, "last_tool_calls", None) or [],
            )
            await self._log_tick(tick, "plan", agent.agent_id, "agent_response", {
                "role": agent.role,
                "response": response[:500],
            })
            # Persist the agent's own rationale as a 'plan' memory so that on future
            # ticks it can recall WHY it acted — not just re-derive intent from the
            # board. We store the explicit INTENT line (see _INTENT_INSTRUCTION)
            # rather than the whole response, and store_plan skips near-duplicate
            # standing intent so the stream logs pivots, not per-tick repeats.
            intent = _extract_intent(response)
            if intent:
                await agent.memory.store_plan(intent)
            return response
        except Exception as e:
            logger.exception("Agent %s failed during planning", agent.agent_id)
            await self._log_tick(tick, "plan", agent.agent_id, "agent_error", {
                "error": str(e),
            })
            raise

    # ------------------------------------------------------------------
    # Interrupt sub-phase (between plan and commit — ADR 0003)
    # ------------------------------------------------------------------

    async def _phase_interrupt(self, tick: int) -> dict:
        """
        Bounded post-plan sweep for priority same-tick messages (ADR 0003).

        Runs once, non-recursively, after _phase_plan and before _phase_commit.
        Urgent messages produced *during* an interrupt rerun are NOT swept again
        this tick — they deliver next tick per normal one-hop rules (no livelock).

        Flow:
        1. Query intelligence_reports for is_priority=true, tick_published=tick,
           target != sender. Collect distinct target_agent_ids that are loaded.
        2. If none, return {} (common case — no overhead).
        3. For each targeted recipient, fetch their urgent block, build an
           interrupt briefing, and rerun them concurrently (asyncio.gather).
        4. Emit interrupt_triggered once and agent_reran per rerun.
        5. Return {agent_id: truncated_response} summary.
        """
        # Step 1: find urgent same-tick rows posted to loaded agents (not self-sent)
        async with self._session_factory() as session:
            result = await session.execute(
                sql_text("""
                    SELECT DISTINCT target_agent_id, sender_agent_id
                    FROM intelligence_reports
                    WHERE is_priority = true
                      AND tick_published = :tick
                      AND target_agent_id IS NOT NULL
                      AND target_agent_id != sender_agent_id
                """),
                {"tick": tick},
            )
            urgent_rows = result.mappings().all()

        # Step 2: filter to loaded agents only, enforcing sender != target in Python
        # (FakeSession doesn't apply SQL WHERE; real DB does, but Python guard is safe)
        recipient_ids = {
            row["target_agent_id"]
            for row in urgent_rows
            if (
                row["target_agent_id"] in self._agents
                and row["target_agent_id"] != row["sender_agent_id"]
            )
        }
        # Count only the rows that actually triggered reruns (post-filter)
        urgent_count = sum(
            1 for row in urgent_rows
            if (
                row["target_agent_id"] in self._agents
                and row["target_agent_id"] != row["sender_agent_id"]
            )
        )

        if not recipient_ids:
            return {}

        # Step 3: emit interrupt_triggered event
        await self._log_tick(tick, "interrupt", None, "interrupt_triggered", {
            "recipient_agent_ids": sorted(recipient_ids),
            "urgent_message_count": urgent_count,
        })
        logger.info(
            "Interrupt sweep: %d urgent message(s) → reruns for %s",
            urgent_count,
            sorted(recipient_ids),
        )

        # Step 4: rerun each recipient concurrently, each exactly once
        tasks = {
            aid: asyncio.create_task(self._run_interrupt_agent(self._agents[aid], tick))
            for aid in sorted(recipient_ids)
        }
        responses = await asyncio.gather(*tasks.values(), return_exceptions=True)

        summary: dict[str, str] = {}
        for aid, response in zip(tasks.keys(), responses):
            if isinstance(response, Exception):
                logger.error("Interrupt rerun of %s failed: %s", aid, response)
                summary[aid] = f"ERROR: {response}"
            elif isinstance(response, BaseException):
                raise response
            else:
                summary[aid] = str(response)[:200]

        return summary

    async def _run_interrupt_agent(self, agent: WarAgent, tick: int) -> str:
        """
        Rerun a single agent with urgent same-tick intel injected into its briefing.

        Builds an interrupt briefing by prepending the urgent banner and fetched
        urgent block to the normal plan context, then runs the agent the same way
        _run_agent_safe does. Persists reasoning (overwrites this tick's record —
        acceptable per ADR 0003; full audit trail remains in tick_log).
        """
        # Fetch urgent messages for this agent at this tick
        urgent_block = await _fetch_urgent_same_tick_messages(
            self._session_factory,
            agent_id=agent.agent_id,
            clearance=agent.clearance_level,
            tick=tick,
        )

        normal_context = self._build_plan_context(agent, tick)
        briefing = (
            "[URGENT INTERRUPT] New priority intelligence arrived after you acted this tick.\n"
            "Reconsider your current-tick decision in light of it. You may revise or reaffirm\n"
            "your orders; any new orders you issue now still resolve this tick.\n"
            f"{urgent_block}\n"
            "--- (your original briefing follows) ---\n"
            f"{normal_context}"
        )

        try:
            full_briefing = await self._inject_memories(agent, briefing)
            response = await agent.run(full_briefing)
            await self._persist_reasoning(
                tick, agent.agent_id, agent.last_prompt or full_briefing, response,
                getattr(agent, "last_tool_calls", None) or [],
            )
            await self._log_tick(tick, "interrupt", agent.agent_id, "agent_reran", {
                "role": agent.role,
                "response": response[:200],
            })
            intent = _extract_intent(response)
            if intent:
                await agent.memory.store_plan(intent)
            return response
        except Exception as e:
            logger.exception("Interrupt rerun of agent %s failed", agent.agent_id)
            await self._log_tick(tick, "interrupt", agent.agent_id, "agent_error", {
                "error": str(e),
            })
            raise

    # ------------------------------------------------------------------
    # End of interrupt sub-phase
    # ------------------------------------------------------------------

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
        results = {"movements": [], "combats": [], "sector_changes": [], "morale_updates": []}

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

            # --- Head-on swap detection (meeting engagements) -----------------
            # Two opposing units crossing the SAME edge in opposite directions
            # (A: s1->s2 while B: s2->s1) would otherwise teleport past each
            # other: after both moves each sector holds a single faction, so the
            # co-located combat check never fires and both sectors flip owners
            # with no battle. Detect these crossings up front, halt the units in
            # their origin sectors, and resolve a mobile meeting engagement so
            # the collision is fought instead of ignored.
            movers = [
                o for o in orders
                if o["action_type"] in ("move", "retreat", "attack")
                and o["target_sector_id"]
                and o["target_sector_id"] != o["current_sector_id"]
            ]
            by_dir: dict[tuple, list] = {}
            for o in movers:
                by_dir.setdefault((o["current_sector_id"], o["target_sector_id"]), []).append(o)

            swap_unit_ids: set = set()
            meeting_engagements: list[dict] = []
            seen_edges: set = set()
            for (src, dst), group in by_dir.items():
                edge = frozenset((src, dst))
                if edge in seen_edges:
                    continue
                reverse = by_dir.get((dst, src))
                if not reverse:
                    continue
                seen_edges.add(edge)
                combined = group + reverse
                # Only opposing factions collide; a same-faction column may pass.
                if len({o["faction_id"] for o in combined}) < 2:
                    continue
                for o in combined:
                    swap_unit_ids.add(o["unit_id"])
                meeting_engagements.append({"src": src, "dst": dst, "orders": combined})

            # Process movements first (non-attack)
            move_params = []
            defend_params = []
            resolved_params = []
            moved_units = []
            for order in orders:
                resolved_params.append({"oid": order["order_id"]})
                # A unit caught in a head-on swap is halted in its origin sector;
                # its advance is cancelled and resolved as a meeting engagement.
                if order["unit_id"] in swap_unit_ids:
                    continue
                if order["action_type"] in ("move", "retreat"):
                    move_params.append({"target": order["target_sector_id"], "uid": order["unit_id"]})
                    results["movements"].append({
                        "unit": order["unit_name"],
                        "from": order["current_sector_id"],
                        "to": order["target_sector_id"],
                        "action": order["action_type"],
                    })
                    moved_units.append({
                        "unit_id": order["unit_id"],
                        "unit": order["unit_name"],
                        "faction_id": order["faction_id"],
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

            # Broadcast each resolved movement as its own Event so the map can
            # animate units sliding between sectors within the unfolding tick.
            for m in moved_units:
                await self._log_tick(tick, "resolve", None, "unit_moved", m)

            # Process attacks — check for combat in target sectors. Swapping
            # attackers are excluded: they were halted and are fought as a
            # meeting engagement instead of advancing into a vacated sector.
            attack_orders = [
                o for o in orders
                if o["action_type"] == "attack" and o["unit_id"] not in swap_unit_ids
            ]
            if attack_orders:
                await session.execute(
                    sql_text("""
                        UPDATE units SET current_sector_id = :target, status = 'in_combat'
                        WHERE unit_id = :uid
                    """),
                    [{"target": o["target_sector_id"], "uid": o["unit_id"]} for o in attack_orders]
                )
                await session.commit()

            # Resolve head-on meeting engagements (units halted mid-swap).
            for engagement in meeting_engagements:
                combat = await self._resolve_meeting_engagement(
                    session, engagement["orders"], engagement["src"], engagement["dst"], tick
                )
                if combat:
                    results["combats"].append(combat)
                    await self._log_tick(tick, "resolve", None, "combat_result", combat)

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
        results["morale_updates"] = await self._apply_public_mood_feedback(tick)

        return results

    async def _apply_public_mood_feedback(self, tick: int) -> list[dict]:
        """
        Apply same-tick public mood signals to faction morale.

        The mood signal is published by each common-people agent during plan and
        mapped to a bounded morale delta in resolve:
          delta = round(mood_score / 20), clamped to [-5, +5]
          new_morale = clamp(old + delta, 0..100)
        """
        async with self._session_factory() as session:
            result = await session.execute(
                sql_text("""
                    SELECT sender_agent_id, faction_id, content
                    FROM intelligence_reports
                    WHERE topic = 'public_mood'
                      AND tick_published = :tick
                    ORDER BY report_id ASC
                """),
                {"tick": tick},
            )
            reports = result.mappings().all()

            latest_by_faction: OrderedDict[str, dict] = OrderedDict()
            for report in reports:
                faction = report.get("faction_id")
                if faction:
                    latest_by_faction[faction] = report

            updates: list[dict] = []
            for faction, report in latest_by_faction.items():
                content = report.get("content")
                mood_score = 0
                if isinstance(content, str):
                    try:
                        payload = json.loads(content)
                    except json.JSONDecodeError:
                        payload = {}
                elif isinstance(content, dict):
                    payload = content
                else:
                    payload = {}

                raw_score = payload.get("mood_score")
                if isinstance(raw_score, int | float):
                    mood_score = int(raw_score)
                mood_score = max(-100, min(100, mood_score))
                delta = max(-5, min(5, round(mood_score / 20)))

                before_result = await session.execute(
                    sql_text("SELECT national_morale FROM factions WHERE faction_id = :faction"),
                    {"faction": faction},
                )
                before = before_result.scalar_one_or_none()
                if before is None:
                    continue
                new_morale = max(0, min(100, int(before) + int(delta)))
                await session.execute(
                    sql_text("""
                        UPDATE factions
                        SET national_morale = :new_morale
                        WHERE faction_id = :faction
                    """),
                    {
                        "faction": faction,
                        "before": int(before),
                        "new_morale": int(new_morale),
                    },
                )
                updates.append(
                    {
                        "sender_agent_id": report.get("sender_agent_id"),
                        "faction_id": faction,
                        "mood_score": mood_score,
                        "delta": int(delta),
                        "morale_before": int(before),
                        "morale_after": int(new_morale),
                    }
                )

            await session.commit()

        for update in updates:
            await self._log_tick(
                tick,
                "resolve",
                update["sender_agent_id"],
                "public_mood_morale_applied",
                update,
            )
        return updates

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

        return await self._battle(
            session,
            factions_in_combat=factions_in_combat,
            terrain_bonus=terrain_bonus,
            controlling_faction=controlling_faction,
            sector_name=sector["sector_name"],
            sector_id=sector_id,
            tick=tick,
        )

    async def _battle(
        self,
        session: AsyncSession,
        *,
        factions_in_combat: dict[str, list],
        terrain_bonus: float,
        controlling_faction: str | None,
        sector_name: str,
        sector_id: str | None,
        tick: int,
        meeting_engagement: bool = False,
    ) -> dict:
        """
        Resolve a two-sided engagement given units already grouped by faction.

        Shared by sector combat (``_resolve_combat``) and head-on meeting
        engagements (``_resolve_meeting_engagement``). ``controlling_faction`` is
        the defender that earns the terrain bonus; pass ``None`` (with
        ``terrain_bonus=1.0``) for a mobile meeting engagement where neither side
        is dug in.
        """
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
            return {"sector": sector_name, "result": "stalemate", "summary": "Both sides too weak."}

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

        # Update morale (losing side loses more morale).
        # NOTE: the CASE branches must be explicitly cast to INTEGER. Under asyncpg,
        # bind parameters inside a CASE THEN/ELSE have no inferable type and default
        # to `text`, making `national_morale - CASE ...` fail with
        # "operator does not exist: integer - text" — which aborts the whole combat
        # resolution. See regression test_combat_morale_update_types.
        await session.execute(
            sql_text("""
                UPDATE factions
                SET national_morale = GREATEST(0, national_morale - CASE 
                    WHEN faction_id = :fa THEN CAST(:la AS INTEGER) ELSE CAST(:lb AS INTEGER) END)
                WHERE faction_id IN (:fa, :fb)
            """),
            {"fa": faction_a, "la": int(damage_to_a / 5), "fb": faction_b, "lb": int(damage_to_b / 5)},
        )

        winner = faction_a if strength_a > strength_b else faction_b
        where = f"on the approach to {sector_name}" if meeting_engagement else f"at {sector_name}"
        summary = (
            f"{'Meeting engagement' if meeting_engagement else 'Combat'} {where}: "
            f"{faction_a} (str={strength_a:.0f}) vs {faction_b} (str={strength_b:.0f}). "
            f"Advantage: {winner}. "
            f"Damage: {faction_a} takes {damage_to_a:.0f}, {faction_b} takes {damage_to_b:.0f}."
        )
        logger.info(summary)

        return {
            "sector": sector_name,
            "sector_id": sector_id,
            "faction_a": faction_a,
            "faction_b": faction_b,
            "strength_a": round(strength_a, 1),
            "strength_b": round(strength_b, 1),
            "damage_to_a": round(damage_to_a, 1),
            "damage_to_b": round(damage_to_b, 1),
            "result": "combat",
            "meeting_engagement": meeting_engagement,
            "summary": summary,
        }

    async def _resolve_meeting_engagement(
        self, session: AsyncSession, orders: list, src: str, dst: str, tick: int
    ) -> dict | None:
        """
        Resolve a head-on collision between opposing units mid-swap.

        The units were halted in their origin sectors (their advance cancelled),
        so they are not co-located and the sector combat check cannot see them.
        We read their live effectiveness, group by faction and fight a mobile
        engagement on open ground: no defender, no terrain bonus. Neither side
        advances this tick; survivors remain in their origin sectors and may try
        again next tick.
        """
        unit_ids = [o["unit_id"] for o in orders]
        result = await session.execute(
            sql_text("""
                SELECT unit_id, name, unit_type, combat_effectiveness, faction_id
                FROM units
                WHERE unit_id = ANY(:ids) AND combat_effectiveness > 0
            """),
            {"ids": unit_ids},
        )
        units = result.mappings().all()

        factions_in_combat: dict[str, list] = {}
        for u in units:
            factions_in_combat.setdefault(u["faction_id"], []).append(dict(u))

        if len(factions_in_combat) < 2:
            return None

        # Build a readable label for the border where the columns met.
        src_name = self._sector_graph.nodes.get(src, {}).get("name", src) if self._sector_graph else src
        dst_name = self._sector_graph.nodes.get(dst, {}).get("name", dst) if self._sector_graph else dst
        return await self._battle(
            session,
            factions_in_combat=factions_in_combat,
            terrain_bonus=1.0,
            controlling_faction=None,
            sector_name=f"the {src_name}–{dst_name} crossing",
            sector_id=None,
            tick=tick,
            meeting_engagement=True,
        )

    async def _update_sector_control(self, tick: int) -> list[dict]:
        """Update sector control based on which faction has units present."""
        changes = []
        async with self._session_factory() as session:
            # Build a map of sectors to their sole occupier
            # We need to check sectors that have ONLY one faction
            result = await session.execute(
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
            sole_occupations = result.mappings().all()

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
        await self._broadcast({"type": "status_changed", "status": "running"})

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
        await self._broadcast({"type": "status_changed", "status": "paused"})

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
    # Broadcast
    # ------------------------------------------------------------------

    async def _broadcast(self, message: dict) -> None:
        """Notify the injected broadcast callback that state has changed."""
        if self._on_broadcast is None:
            return
        try:
            await self._on_broadcast(message)
        except Exception:
            logger.exception("Broadcast callback failed for %s", message)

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
            # An Event only exists once it is written to tick_log (CONTEXT.md).
            # If the write failed, it must not enter the event stream.
            return

        # Broadcast the Event the moment it is written so the live view unfolds
        # phase-by-phase. This is the canonical event stream (per ADR 0001).
        await self._broadcast({
            "type": "event",
            "tick": tick,
            "phase": phase,
            "agent_id": agent_id,
            "event_type": event_type,
            "detail": detail,
        })

    # ------------------------------------------------------------------
    # Agent reasoning (per-agent per-tick prompt + raw response)
    # ------------------------------------------------------------------

    async def _persist_reasoning(
        self, tick: int, agent_id: str, prompt: str, response: str,
        tool_calls: list[dict] | None = None,
    ) -> None:
        """
        Persist the exact prompt sent to an agent, the raw LLM response, and the
        list of tool calls it invoked for a tick (issue #6), moved out of
        debug.log into the DB so god-mode can audit the literal reasoning behind
        every decision. Re-running a tick overwrites that tick's reasoning
        (idempotent per agent+tick).
        """
        try:
            async with self._session_factory() as session:
                await session.execute(
                    sql_text("""
                        INSERT INTO agent_reasoning (agent_id, tick, prompt, response, tool_calls, created_at)
                        VALUES (:agent_id, :tick, :prompt, :response, :tool_calls, :now)
                        ON CONFLICT (agent_id, tick) DO UPDATE
                            SET prompt = EXCLUDED.prompt,
                                response = EXCLUDED.response,
                                tool_calls = EXCLUDED.tool_calls,
                                created_at = EXCLUDED.created_at
                    """),
                    {
                        "agent_id": agent_id,
                        "tick": tick,
                        "prompt": prompt or "",
                        "response": response or "",
                        "tool_calls": json.dumps(tool_calls or []),
                        "now": datetime.now(timezone.utc).replace(tzinfo=None),
                    },
                )
                await session.commit()
        except Exception:
            logger.exception(
                "Failed to persist reasoning for agent %s at tick %d", agent_id, tick
            )

    async def get_reasoning(self, agent_id: str, tick: int) -> dict | None:
        """Return the persisted {prompt, response, tool_calls} for an agent+tick, or None."""
        async with self._session_factory() as session:
            result = await session.execute(
                sql_text("""
                    SELECT prompt, response, tool_calls
                    FROM agent_reasoning
                    WHERE agent_id = :agent_id AND tick = :tick
                """),
                {"agent_id": agent_id, "tick": tick},
            )
            row = result.mappings().first()
        if not row:
            return None
        data = dict(row)
        raw = data.get("tool_calls")
        if isinstance(raw, str):
            try:
                data["tool_calls"] = json.loads(raw) if raw else []
            except (ValueError, TypeError):
                data["tool_calls"] = []
        elif raw is None:
            data["tool_calls"] = []
        return data

    # ------------------------------------------------------------------
    # World snapshots (per-tick history)
    # ------------------------------------------------------------------

    async def _build_world_snapshot(self, tick: int) -> dict:
        """
        Capture the full world as of ``tick``: every unit (position,
        effectiveness, status), sector control, faction stats and the active
        orders queue. This is the deep, reconstruction-grade payload the
        timeline hydrates a past tick from (per ADR 0001).
        """
        async with self._session_factory() as session:
            units = (await session.execute(sql_text("""
                SELECT unit_id, name, faction_id, current_sector_id,
                       commander_agent_id, unit_type, combat_effectiveness, status
                FROM units
                ORDER BY unit_id
            """))).mappings().all()

            sectors = (await session.execute(sql_text("""
                SELECT sector_id, name, terrain_type, strategic_value,
                       controlling_faction_id, pos_x, pos_y, is_capital
                FROM sectors
                ORDER BY sector_id
            """))).mappings().all()

            factions = (await session.execute(sql_text("""
                SELECT faction_id, name, ideology, national_morale, resource_points
                FROM factions
                ORDER BY faction_id
            """))).mappings().all()

            orders = (await session.execute(sql_text("""
                SELECT order_id, tick_issued, agent_id, unit_id, action_type,
                       target_sector_id, ticks_remaining, status
                FROM active_orders
                WHERE status = 'pending'
                ORDER BY order_id
            """))).mappings().all()

        return {
            "tick": tick,
            "units": [dict(u) for u in units],
            "sectors": [dict(s) for s in sectors],
            "factions": [dict(f) for f in factions],
            "orders": [dict(o) for o in orders],
        }

    async def _write_snapshot(self, tick: int) -> None:
        """
        Persist the per-tick world snapshot into ``tick_snapshots`` and broadcast
        it live so panels reading the snapshot stay correct as a tick completes.
        Re-advancing a tick overwrites its snapshot (idempotent per tick).
        """
        try:
            world = await self._build_world_snapshot(tick)
            async with self._session_factory() as session:
                await session.execute(
                    sql_text("""
                        INSERT INTO tick_snapshots (tick, world, created_at)
                        VALUES (:tick, :world, :now)
                        ON CONFLICT (tick) DO UPDATE
                            SET world = EXCLUDED.world, created_at = EXCLUDED.created_at
                    """),
                    {
                        "tick": tick,
                        "world": json.dumps(world),
                        "now": datetime.now(timezone.utc).replace(tzinfo=None),
                    },
                )
                await session.commit()
        except Exception:
            logger.exception("Failed to write world snapshot for tick %d", tick)
            # A snapshot only exists once persisted; a failed write must not be
            # broadcast as an authoritative snapshot.
            return

        await self._broadcast({"type": "snapshot", "tick": tick, "world": world})

    # ------------------------------------------------------------------
    # Research tooling — controlled interview probe (read-only)
    # ------------------------------------------------------------------

    async def run_interview(
        self,
        questions: list[dict],
        agent_ids: list[str] | None = None,
        label: str | None = None,
    ) -> dict:
        """
        Ask every target agent a fixed battery of questions and persist the answers.

        Read-only w.r.t. the simulation: each answer comes from
        ``WarAgent.interview`` (tool-less, ``update_access=False``), so no world or
        memory state is mutated. Concurrency is bounded to keep the model happy.
        Returns the grouped payload (see ``get_interview_batch``).
        """
        batch_id = f"{self._current_tick}-{uuid.uuid4().hex[:8]}"
        tick = self._current_tick
        targets = agent_ids or sorted(self._agents)
        targets = [aid for aid in targets if aid in self._agents]

        semaphore = asyncio.Semaphore(4)

        async def _ask(agent_id: str, q: dict) -> dict:
            async with semaphore:
                answer = await self._agents[agent_id].interview(q["text"])
            return {
                "agent_id": agent_id,
                "category": q.get("category", "custom"),
                "question_id": q["id"],
                "question": q["text"],
                "answer": answer,
            }

        tasks = [_ask(aid, q) for aid in targets for q in questions]
        rows = await asyncio.gather(*tasks)

        async with self._session_factory() as session:
            for r in rows:
                await session.execute(
                    sql_text("""
                        INSERT INTO agent_interviews
                            (batch_id, label, tick, agent_id, category,
                             question_id, question, answer)
                        VALUES
                            (:batch_id, :label, :tick, :agent_id, :category,
                             :question_id, :question, :answer)
                    """),
                    {
                        "batch_id": batch_id,
                        "label": label,
                        "tick": tick,
                        "agent_id": r["agent_id"],
                        "category": r["category"],
                        "question_id": r["question_id"],
                        "question": r["question"],
                        "answer": r["answer"],
                    },
                )
            await session.commit()

        return await self.get_interview_batch(batch_id)

    async def get_interview_batches(self) -> list[dict]:
        """Summary of every stored interview batch, newest first."""
        async with self._session_factory() as session:
            result = await session.execute(
                sql_text("""
                    SELECT batch_id, label,
                           MIN(tick) AS tick,
                           MIN(created_at) AS created_at,
                           COUNT(DISTINCT agent_id) AS agent_count,
                           COUNT(DISTINCT question_id) AS question_count
                    FROM agent_interviews
                    GROUP BY batch_id, label
                    ORDER BY MIN(created_at) DESC
                """)
            )
            rows = result.mappings().all()
        return [
            {
                "batch_id": r["batch_id"],
                "label": r["label"],
                "tick": r["tick"],
                "created_at": r["created_at"].isoformat() if r["created_at"] else None,
                "agent_count": r["agent_count"],
                "question_count": r["question_count"],
            }
            for r in rows
        ]

    async def get_interview_batch(self, batch_id: str) -> dict | None:
        """Full grouped payload (agents -> answers) for a single batch."""
        async with self._session_factory() as session:
            result = await session.execute(
                sql_text("""
                    SELECT i.batch_id, i.label, i.tick, i.agent_id,
                           a.role, a.faction_id,
                           i.category, i.question_id, i.question, i.answer
                    FROM agent_interviews i
                    LEFT JOIN agents a ON a.agent_id = i.agent_id
                    WHERE i.batch_id = :batch_id
                    ORDER BY i.agent_id, i.interview_id
                """),
                {"batch_id": batch_id},
            )
            rows = result.mappings().all()

        if not rows:
            return None

        label = rows[0]["label"]
        tick = rows[0]["tick"]
        by_agent: "OrderedDict[str, dict]" = OrderedDict()
        for r in rows:
            aid = r["agent_id"]
            if aid not in by_agent:
                by_agent[aid] = {
                    "agent_id": aid,
                    "role": r["role"],
                    "faction_id": r["faction_id"],
                    "answers": [],
                }
            by_agent[aid]["answers"].append(
                {
                    "question_id": r["question_id"],
                    "category": r["category"],
                    "question": r["question"],
                    "answer": r["answer"],
                }
            )

        return {
            "batch_id": batch_id,
            "label": label,
            "tick": tick,
            "results": list(by_agent.values()),
        }
