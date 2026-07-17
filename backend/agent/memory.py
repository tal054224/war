"""
WarAgentMemory — Generative Agents memory service (Park et al., 2023).

Overrides ADK's BaseMemoryService to implement:
  - Memory stream: observations, reflections, directives, plans stored in Postgres
  - 3-signal retrieval: recency (exponential decay) × importance (LLM-scored) × relevance (cosine similarity via pgvector)
  - Threshold-triggered reflections: when accumulated importance exceeds a threshold,
    the agent synthesizes higher-level insights from its memories
  - Embeddings via Vertex AI text-embedding-004 (768-dim)
"""

import json
import logging
import os
from collections.abc import Mapping, Sequence

from google.adk.events import Event
from google.adk.memory.memory_entry import MemoryEntry
from google.adk.memory.base_memory_service import BaseMemoryService, SearchMemoryResponse
from google.adk.sessions import Session
from sqlalchemy import text as sql_text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from typing_extensions import override

from agent import embedding

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Configuration from environment
# ---------------------------------------------------------------------------

WEIGHT_RECENCY = float(os.getenv("WEIGHT_RECENCY", "1.0"))
WEIGHT_IMPORTANCE = float(os.getenv("WEIGHT_IMPORTANCE", "1.0"))
WEIGHT_RELEVANCE = float(os.getenv("WEIGHT_RELEVANCE", "1.0"))
REFLECTION_THRESHOLD = int(os.getenv("REFLECTION_THRESHOLD", "150"))
RETRIEVAL_TOP_K = int(os.getenv("RETRIEVAL_TOP_K", "10"))
REFLECTION_CANDIDATE_K = int(os.getenv("REFLECTION_CANDIDATE_K", "100"))
WAR_AGENT_MODEL = os.getenv("WAR_AGENT_MODEL", "gemini-2.5-flash-lite")

# Character budget for the "relevant memories" block injected into an agent's
# planning briefing. This bounds context SIZE (what actually causes overflow),
# unlike top_k which only bounds COUNT. Resolution order per agent:
#   agents.memory_budget_chars -> MEMORY_CONTEXT_BUDGET_CHARS env -> this default.
MEMORY_CONTEXT_BUDGET_CHARS = int(os.getenv("MEMORY_CONTEXT_BUDGET_CHARS", "4000"))

# The budget-bounded context retrieval fetches a bounded number of candidate
# memories, then packs as many as the char budget holds. The candidate count is
# DERIVED from the budget (below) rather than a fixed magic number, so the char
# budget is always what binds — even for an agent with a large custom budget.
#   - MIN_MEMORY_CHARS: conservative floor on a rendered memory line's length.
#     budget // this = the most memories a full budget could possibly hold.
#   - MAX_CANDIDATES: hard safety cap on rows fetched (protects DB/embedding cost
#     as the memory stream grows over a long game).
MEMORY_CONTEXT_MIN_MEMORY_CHARS = int(os.getenv("MEMORY_CONTEXT_MIN_MEMORY_CHARS", "40"))
MEMORY_CONTEXT_MAX_CANDIDATES = int(os.getenv("MEMORY_CONTEXT_MAX_CANDIDATES", "200"))

# When an agent stores its commander's-intent as a 'plan' memory, skip it if it is
# nearly identical to its most recent plan (cosine similarity >= this). This keeps
# the memory stream a log of decisions and pivots rather than a per-tick heartbeat
# of the same standing intent ("hold the line" repeated every tick).
PLAN_DEDUP_MIN_SIMILARITY = float(os.getenv("PLAN_DEDUP_MIN_SIMILARITY", "0.93"))


def resolve_memory_budget(per_agent_value: int | None) -> int:
    """
    Resolve the char budget for an agent's injected memories.

    Resolution chain: per-agent column value -> env default -> hardcoded default.
    The budget is system policy; agents cannot raise it via prompt or tool calls.
    """
    if per_agent_value is not None and per_agent_value > 0:
        return per_agent_value
    return MEMORY_CONTEXT_BUDGET_CHARS


class WarAgentMemory(BaseMemoryService):
    """
    Per-agent memory service backed by Postgres + pgvector.

    Each agent instance gets its own WarAgentMemory with a bound agent_id,
    so all read/write operations are scoped to that agent.
    """

    def __init__(
        self,
        agent_id: str,
        agent_role: str,
        current_tick: int,
        session_factory: async_sessionmaker[AsyncSession],
    ) -> None:
        self._agent_id = agent_id
        self._agent_role = agent_role
        self._tick = current_tick
        self._session_factory = session_factory

    def set_tick(self, tick: int) -> None:
        """Update the current tick (called by orchestrator each tick)."""
        self._tick = tick

    # ------------------------------------------------------------------
    # ADK BaseMemoryService overrides
    # ------------------------------------------------------------------

    @override
    async def add_session_to_memory(self, session: Session) -> None:
        """Extract the last assistant message from an ADK session and store it."""
        if session.events:
            last_event = session.events[-1]
            if last_event.content and last_event.content.parts:
                text_parts = [
                    p.text for p in last_event.content.parts if hasattr(p, "text") and p.text
                ]
                if text_parts:
                    combined = " ".join(text_parts)
                    await self.create_memory(combined, memory_type="observation")

    @override
    async def search_memory(
        self, *, app_name: str, user_id: str, query: str
    ) -> SearchMemoryResponse:
        """
        Retrieve top-K memories ranked by the 3-signal composite score.

        score = α·recency + β·importance_norm + γ·relevance

        Where:
          - recency = 0.99^(current_tick - last_accessed_tick)
          - importance_norm = importance_score / 10.0
          - relevance = 1 - cosine_distance(query_embedding, memory_embedding)
        """
        results = await self.retrieve(query, top_k=RETRIEVAL_TOP_K)
        entries = []
        for row in results:
            entry = MemoryEntry(
                content=row["description"],
                metadata={
                    "memory_id": row["memory_id"],
                    "type": row["type"],
                    "tick_created": row["tick_created"],
                    "importance_score": row["importance_score"],
                    "composite_score": row["composite_score"],
                },
            )
            entries.append(entry)
        return SearchMemoryResponse(memories=entries)

    @override
    async def add_events_to_memory(
        self,
        *,
        app_name: str,
        user_id: str,
        events: Sequence[Event],
        session_id: str | None = None,
        custom_metadata: Mapping[str, object] | None = None,
    ) -> None:
        """Store each event's text content as an observation memory."""
        for event in events:
            if event.content and event.content.parts:
                text_parts = [
                    p.text for p in event.content.parts if hasattr(p, "text") and p.text
                ]
                if text_parts:
                    combined = " ".join(text_parts)
                    mem_type = "observation"
                    if custom_metadata and "type" in custom_metadata:
                        mem_type = str(custom_metadata["type"])
                    await self.create_memory(combined, memory_type=mem_type)

    @override
    async def add_memory(
        self,
        *,
        app_name: str,
        user_id: str,
        memories: Sequence[MemoryEntry],
        custom_metadata: Mapping[str, object] | None = None,
    ) -> None:
        """Store explicit MemoryEntry objects."""
        for mem in memories:
            mem_type = "observation"
            if mem.metadata and "type" in mem.metadata:
                mem_type = str(mem.metadata["type"])
            if mem.content:
                await self.create_memory(mem.content, memory_type=mem_type)

    # ------------------------------------------------------------------
    # Core memory operations (used by overrides and orchestrator)
    # ------------------------------------------------------------------

    async def create_memory(
        self,
        description: str,
        memory_type: str = "observation",
        importance: int | None = None,
        embedding_vector: list[float] | None = None,
    ) -> dict:
        """
        Create a new memory entry:
        1. Embed the text via Vertex AI (unless a precomputed vector is supplied)
        2. Score importance via LLM (if not provided)
        3. INSERT into agent_memories
        """
        # 1. Generate embedding (reuse a precomputed one when the caller already
        #    embedded the text, e.g. store_plan's dedup check, to avoid re-embedding)
        vector = embedding_vector if embedding_vector is not None else await embedding.embed(description)

        # 2. Score importance
        if importance is None:
            importance = await self._score_importance(description)

        # 3. Insert into DB
        async with self._session_factory() as session:
            result = await session.execute(
                sql_text("""
                    INSERT INTO agent_memories
                        (agent_id, tick_created, type, description, embedding,
                         importance_score, last_accessed_tick)
                    VALUES
                        (:agent_id, :tick, :type, :description, :embedding,
                         :importance, :tick)
                    RETURNING memory_id
                """),
                {
                    "agent_id": self._agent_id,
                    "tick": self._tick,
                    "type": memory_type,
                    "description": description,
                    "embedding": str(vector),
                    "importance": importance,
                },
            )
            await session.commit()
            memory_id = result.scalar_one()

        logger.info(
            "Memory created: agent=%s type=%s importance=%d id=%d | %s",
            self._agent_id, memory_type, importance, memory_id,
            description[:80],
        )
        return {
            "memory_id": memory_id,
            "agent_id": self._agent_id,
            "type": memory_type,
            "description": description,
            "importance_score": importance,
            "tick_created": self._tick,
        }

    async def store_plan(self, intent: str) -> dict | None:
        """
        Store an agent's commander's-intent as a 'plan' memory, unless it is a
        near-duplicate of its most recent plan.

        Plans capture WHY the agent acted (the durable rationale), so on later
        ticks it can recall its own strategic reasoning instead of re-deriving
        intent from the board. Because agents plan every tick, standing intent
        that hasn't changed ("keep holding the north line") would otherwise pile
        up as dozens of near-identical memories, drowning genuine pivots and
        inflating retrieval/reflection noise. We embed once, compare to the most
        recent plan, and skip if cosine similarity >= PLAN_DEDUP_MIN_SIMILARITY.

        Returns the created memory dict, or None if skipped as a duplicate.
        """
        intent = (intent or "").strip()
        if not intent:
            return None

        # Embed once; reuse for both the dedup check and (if kept) the insert.
        vector = await embedding.embed(intent)

        async with self._session_factory() as session:
            result = await session.execute(
                sql_text("""
                    SELECT 1.0 - (embedding <=> CAST(:emb AS vector)) AS similarity
                    FROM agent_memories
                    WHERE agent_id = :agent_id
                      AND type = 'plan'
                      AND embedding IS NOT NULL
                    ORDER BY tick_created DESC, memory_id DESC
                    LIMIT 1
                """),
                {"emb": str(vector), "agent_id": self._agent_id},
            )
            last = result.mappings().first()

        if last is not None and last["similarity"] >= PLAN_DEDUP_MIN_SIMILARITY:
            logger.info(
                "Plan memory skipped (duplicate, sim=%.3f) for %s: %s",
                last["similarity"], self._agent_id, intent[:80],
            )
            return None

        return await self.create_memory(
            intent, memory_type="plan", embedding_vector=vector
        )

    async def retrieve(self, query: str, top_k: int = 10, update_access: bool = True) -> list[dict]:
        """
        Retrieve top-K memories using the 3-signal composite score.

        Executes a single SQL query that:
        1. Computes cosine similarity via pgvector (<=> operator)
        2. Computes exponential decay recency
        3. Normalizes importance to [0, 1]
        4. Combines all three with configurable weights
        5. Updates last_accessed_tick for retrieved memories (unless update_access
           is False — used by budget-bounded retrieval, which marks only the
           memories that actually fit the budget as accessed).
        """
        query_embedding = await embedding.embed_query(query)

        async with self._session_factory() as session:
            result = await session.execute(
                sql_text("""
                    WITH scored AS (
                        SELECT
                            memory_id,
                            agent_id,
                            tick_created,
                            type,
                            description,
                            importance_score,
                            last_accessed_tick,
                            -- Recency: exponential decay (0.99^ticks_since_last_access)
                            :w_recency * POW(0.99, GREATEST(:current_tick - COALESCE(last_accessed_tick, tick_created), 0))
                                AS recency_score,
                            -- Importance: normalized to [0, 1]
                            :w_importance * (COALESCE(importance_score, 5) / 10.0)
                                AS importance_norm,
                            -- Relevance: 1 - cosine_distance
                            :w_relevance * (1.0 - (embedding <=> CAST(:query_emb AS vector)))
                                AS relevance_score
                        FROM agent_memories
                        WHERE agent_id = :agent_id
                          AND embedding IS NOT NULL
                    )
                    SELECT *,
                        (recency_score + importance_norm + relevance_score) AS composite_score
                    FROM scored
                    ORDER BY composite_score DESC
                    LIMIT :top_k
                """),
                {
                    "w_recency": WEIGHT_RECENCY,
                    "w_importance": WEIGHT_IMPORTANCE,
                    "w_relevance": WEIGHT_RELEVANCE,
                    "current_tick": self._tick,
                    "query_emb": str(query_embedding),
                    "agent_id": self._agent_id,
                    "top_k": top_k,
                },
            )
            rows = result.mappings().all()

            if rows and update_access:
                memory_ids = [r["memory_id"] for r in rows]
                await session.execute(
                    sql_text("""
                        UPDATE agent_memories
                        SET last_accessed_tick = :tick
                        WHERE memory_id = ANY(:ids)
                    """),
                    {"tick": self._tick, "ids": memory_ids},
                )
                await session.commit()

        return [dict(r) for r in rows]

    async def _mark_accessed(self, memory_ids: Sequence[int]) -> None:
        """Bump last_accessed_tick for a specific set of memories (recency signal)."""
        if not memory_ids:
            return
        async with self._session_factory() as session:
            await session.execute(
                sql_text("""
                    UPDATE agent_memories
                    SET last_accessed_tick = :tick
                    WHERE memory_id = ANY(:ids)
                """),
                {"tick": self._tick, "ids": list(memory_ids)},
            )
            await session.commit()

    async def retrieve_for_context(
        self, query: str, budget_chars: int, top_k: int | None = None
    ) -> str:
        """
        Retrieve ranked memories and format them into a budget-bounded block for
        injection into an agent's planning briefing.

        - Ranks by the existing 3-signal composite score (recency × importance ×
          relevance). All memory types are eligible (paper-faithful).
        - Walks the ranked list and includes memories until the next one would push
          the block past `budget_chars`, then stops (hard cap). The number of
          memories included is therefore DYNAMIC: many small memories or few large
          ones, whatever the budget holds.
        - `top_k` caps how many candidates are fetched from the DB. When not given,
          it is DERIVED from the budget (budget // MIN_MEMORY_CHARS, capped at
          MAX_CANDIDATES) so the char budget — not an arbitrary fixed count — is
          always what actually binds, even for agents with large custom budgets.
        - Only the memories that actually fit are marked as accessed, so dropped
          candidates don't get their recency inflated.

        Returns an empty string when there are no memories.
        """
        if top_k is not None:
            ceiling = top_k
        else:
            ceiling = min(
                max(budget_chars // MEMORY_CONTEXT_MIN_MEMORY_CHARS, 1),
                MEMORY_CONTEXT_MAX_CANDIDATES,
            )
        candidates = await self.retrieve(query, top_k=ceiling, update_access=False)
        if not candidates:
            return ""

        header = "=== RELEVANT MEMORIES (your prior observations, plans, and reflections) ===\n"
        lines: list[str] = []
        used_ids: list[int] = []
        used_chars = len(header)
        dropped = 0

        for m in candidates:
            line = f"- [{m['type']}] (tick {m['tick_created']}): {m['description']}"
            # +1 accounts for the newline joining this line to the block.
            if used_chars + len(line) + 1 > budget_chars and used_ids:
                dropped = len(candidates) - len(used_ids)
                break
            lines.append(line)
            used_ids.append(m["memory_id"])
            used_chars += len(line) + 1

        await self._mark_accessed(used_ids)

        logger.info(
            "Memory context for %s: retrieved=%d used=%d dropped=%d chars=%d budget=%d",
            self._agent_id, len(candidates), len(used_ids), dropped, used_chars, budget_chars,
        )

        return header + "\n".join(lines)

    # ------------------------------------------------------------------
    # Reflection system
    # ------------------------------------------------------------------

    async def check_and_generate_reflections(self) -> list[dict]:
        """
        Check if accumulated importance since the last reflection exceeds
        the threshold. If so, generate higher-level reflections.

        Returns list of generated reflection memories (empty if threshold not met).
        """
        async with self._session_factory() as session:
            # Find the tick of the last reflection
            result = await session.execute(
                sql_text("""
                    SELECT COALESCE(MAX(tick_created), 0) AS last_reflection_tick
                    FROM agent_memories
                    WHERE agent_id = :agent_id AND type = 'reflection'
                """),
                {"agent_id": self._agent_id},
            )
            last_reflection_tick = result.scalar_one()

            # Sum importance since then
            result = await session.execute(
                sql_text("""
                    SELECT COALESCE(SUM(importance_score), 0) AS total_importance
                    FROM agent_memories
                    WHERE agent_id = :agent_id
                      AND tick_created > :since_tick
                      AND type != 'reflection'
                """),
                {"agent_id": self._agent_id, "since_tick": last_reflection_tick},
            )
            total_importance = result.scalar_one()

        if total_importance < REFLECTION_THRESHOLD:
            logger.debug(
                "Reflection check for %s: importance=%d < threshold=%d, skipping",
                self._agent_id, total_importance, REFLECTION_THRESHOLD,
            )
            return []

        logger.info(
            "Reflection triggered for %s: importance=%d >= threshold=%d",
            self._agent_id, total_importance, REFLECTION_THRESHOLD,
        )
        return await self._generate_reflections()

    async def _generate_reflections(self) -> list[dict]:
        """
        Generate reflections following the paper's algorithm:
        1. Retrieve the most recent N memories
        2. Ask LLM for the 3 most salient high-level questions
        3. For each question, retrieve relevant memories and synthesize an insight
        4. Store each insight as a 'reflection' memory
        """
        import google.genai as genai

        # Step 1: Get recent memories as candidates
        async with self._session_factory() as session:
            result = await session.execute(
                sql_text("""
                    SELECT description, type, importance_score, tick_created
                    FROM agent_memories
                    WHERE agent_id = :agent_id
                    ORDER BY tick_created DESC, memory_id DESC
                    LIMIT :limit
                """),
                {"agent_id": self._agent_id, "limit": REFLECTION_CANDIDATE_K},
            )
            recent_memories = result.mappings().all()

        if not recent_memories:
            return []

        # Format memories as numbered list
        memory_statements = "\n".join(
            f"{i+1}. [{m['type']}] (tick {m['tick_created']}, importance {m['importance_score']}): {m['description']}"
            for i, m in enumerate(recent_memories)
        )

        # Step 2: Ask LLM for salient questions
        client = genai.Client()
        questions_response = await client.aio.models.generate_content(
            model=WAR_AGENT_MODEL,
            contents=f"""You are a wartime {self._agent_role} reflecting on recent events.
Given only the statements below, what are the 3 most salient high-level questions
that can be answered by these statements?

Statements:
{memory_statements}

Output exactly 3 questions, one per line. No numbering, no extra text.""",
        )
        questions_text = questions_response.text.strip()
        questions = [q.strip() for q in questions_text.split("\n") if q.strip()][:3]

        # Step 3 & 4: For each question, retrieve and synthesize
        reflections = []
        for question in questions:
            # Retrieve memories relevant to this question
            relevant = await self.retrieve(question, top_k=15)
            if not relevant:
                continue

            evidence = "\n".join(
                f"- [{m['type']}] (tick {m['tick_created']}): {m['description']}"
                for m in relevant
            )

            synthesis_response = await client.aio.models.generate_content(
                model=WAR_AGENT_MODEL,
                contents=f"""You are a wartime {self._agent_role} synthesizing insights.

Question: {question}

Relevant evidence from your memory:
{evidence}

Based on the evidence above, write a single concise high-level insight or conclusion
(1-2 sentences). This should be a strategic or operational inference, not a restatement
of facts. Be specific and actionable.""",
            )
            insight = synthesis_response.text.strip()

            reflection = await self.create_memory(
                insight, memory_type="reflection", importance=8
            )
            reflections.append(reflection)
            logger.info(
                "Reflection for %s: Q='%s' -> '%s'",
                self._agent_id, question[:60], insight[:80],
            )

        return reflections

    # ------------------------------------------------------------------
    # Importance scoring
    # ------------------------------------------------------------------

    async def _score_importance(self, description: str) -> int:
        """
        Ask the LLM to rate the importance of a memory on a 1-10 scale.

        Uses a lightweight prompt following the paper's approach.
        """
        import google.genai as genai

        prompt = f"""On a scale of 1 to 10, where 1 is purely mundane
(e.g., routine patrol, weather report) and 10 is extremely important
(e.g., enemy breakthrough, capital under attack, major defeat),
rate the importance of the following event to a wartime {self._agent_role}.

Event: "{description}"

Reply with ONLY a single integer from 1 to 10."""

        try:
            client = genai.Client()
            response = await client.aio.models.generate_content(
                model=WAR_AGENT_MODEL,
                contents=prompt,
            )
            score = int(response.text.strip())
            return max(1, min(10, score))
        except (ValueError, TypeError):
            logger.warning(
                "Failed to parse importance score for agent=%s, defaulting to 5",
                self._agent_id,
            )
            return 5
