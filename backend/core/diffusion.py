"""
Information-diffusion tracer — a Smallville-style aggregate evaluation tool.

Answers: "How does a piece of information spread through the agent population
over ticks?" instead of forcing a researcher to read 14 separate chains of
thought.

Two awareness signals are supported, both feeding the *same* pure timeline
builder so the payload shape is identical:

  - ``keyword``   — deterministic, case-insensitive substring match over the
                    inbox (``intelligence_reports``) *and* each agent's memory
                    stream (``agent_memories``). No LLM/embedding cost.
  - ``embedding`` — semantic cosine similarity over ``agent_memories``
                    embeddings (reuses Vertex ``text-embedding-004``). Costs one
                    embedding call per trace.

Everything except ``_exposure_by_embedding`` and ``compute_diffusion`` is pure
(no DB / no network) and fully unit-tested.
"""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import text as sql_text

from agent import embedding

# Longest evidence snippet surfaced back to the UI.
_EVIDENCE_TRUNCATE = 240


@dataclass(frozen=True)
class AgentInfo:
    """Minimal population record used as the diffusion denominator."""

    agent_id: str
    role: str
    faction_id: str


def build_diffusion_timeline(
    first_exposure: dict[str, int | None],
    agents: list[AgentInfo],
    from_tick: int,
    to_tick: int,
) -> list[dict]:
    """
    Cumulative awareness curve over ``[from_tick, to_tick]`` (inclusive).

    An agent is 'aware at tick t' iff ``first_exposure[agent_id]`` is not None
    and ``<= t``. Returns, per tick::

        {"tick": t, "aware": n, "aware_fraction": n/total,
         "by_faction": {"blue": x, "red": y},
         "by_faction_fraction": {"blue": x/blue_total, "red": y/red_total}}

    Empty factions yield a 0.0 fraction (no divide-by-zero). Pure.
    """
    total = len(agents)
    faction_totals: dict[str, int] = {}
    for a in agents:
        faction_totals[a.faction_id] = faction_totals.get(a.faction_id, 0) + 1

    # Snapshot each agent's exposure tick once (None => never aware).
    exposures: list[tuple[str, int | None]] = [
        (a.faction_id, first_exposure.get(a.agent_id)) for a in agents
    ]

    timeline: list[dict] = []
    for t in range(from_tick, to_tick + 1):
        aware = 0
        by_faction: dict[str, int] = {f: 0 for f in faction_totals}
        for faction_id, exp in exposures:
            if exp is not None and exp <= t:
                aware += 1
                by_faction[faction_id] += 1

        by_faction_fraction = {
            f: (by_faction[f] / faction_totals[f]) if faction_totals[f] else 0.0
            for f in faction_totals
        }
        timeline.append(
            {
                "tick": t,
                "aware": aware,
                "aware_fraction": (aware / total) if total else 0.0,
                "by_faction": by_faction,
                "by_faction_fraction": by_faction_fraction,
            }
        )
    return timeline


def parse_terms(query_text: str) -> list[str]:
    """
    Split a keyword query into lowercase match terms.

    Comma-separated when commas are present (each term matched independently),
    otherwise the whole trimmed string is treated as a single phrase. Empty
    terms are dropped.
    """
    raw = query_text.split(",") if "," in query_text else [query_text]
    return [t.strip().lower() for t in raw if t.strip()]


def _matched_term(text: str, terms: list[str]) -> str | None:
    """Return the first term that appears (case-insensitively) in ``text``."""
    if not text:
        return None
    lowered = text.lower()
    for term in terms:
        if term in lowered:
            return term
    return None


def keyword_first_exposure(
    memory_rows: list[dict],
    inbox_rows: list[dict],
    agents: list[AgentInfo],
    terms: list[str],
    to_tick: int,
) -> tuple[dict[str, int], list[dict]]:
    """
    Deterministic awareness via case-insensitive term matching.

    An agent becomes exposed at the earliest tick (``<= to_tick``) where EITHER:
      - a memory ``description`` contains any term, OR
      - it *received* an inbox message containing any term, where 'received'
        expands broadcasts:
          * ``target_agent_id`` set        -> that agent only
          * ``faction_id`` set, target NULL -> every agent in that faction
          * ``faction_id`` NULL (global)    -> every agent

    ``memory_rows``: {agent_id, tick_created, description}
    ``inbox_rows`` : {faction_id, target_agent_id, tick_published, content, topic}

    Returns ``(first_exposure {agent_id: tick}, evidence)`` where each evidence
    row is ``{agent_id, first_tick, source, text, matched_term}``. Pure.
    """
    by_faction: dict[str, list[str]] = {}
    all_agent_ids: list[str] = []
    for a in agents:
        all_agent_ids.append(a.agent_id)
        by_faction.setdefault(a.faction_id, []).append(a.agent_id)

    first: dict[str, int] = {}
    best_evidence: dict[str, dict] = {}

    def _consider(agent_id: str, tick: int, source: str, text: str, term: str) -> None:
        prev = first.get(agent_id)
        if prev is None or tick < prev:
            first[agent_id] = tick
            best_evidence[agent_id] = {
                "agent_id": agent_id,
                "first_tick": tick,
                "source": source,
                "text": (text or "")[:_EVIDENCE_TRUNCATE],
                "matched_term": term,
            }

    # Memory-stream exposure.
    for row in memory_rows:
        tick = row.get("tick_created")
        if tick is None or tick > to_tick:
            continue
        term = _matched_term(row.get("description", ""), terms)
        if term is None:
            continue
        _consider(row["agent_id"], tick, "memory", row.get("description", ""), term)

    # Inbox-channel exposure (with broadcast expansion).
    for row in inbox_rows:
        tick = row.get("tick_published")
        if tick is None or tick > to_tick:
            continue
        term = _matched_term(row.get("content", ""), terms)
        if term is None:
            continue

        target = row.get("target_agent_id")
        faction = row.get("faction_id")
        if target:
            recipients = [target]
        elif faction:
            recipients = by_faction.get(faction, [])
        else:
            recipients = all_agent_ids

        for agent_id in recipients:
            _consider(agent_id, tick, "inbox", row.get("content", ""), term)

    evidence = sorted(best_evidence.values(), key=lambda e: (e["first_tick"], e["agent_id"]))
    return first, evidence


async def _exposure_by_embedding(
    session_factory,
    query_emb: list[float],
    threshold: float,
    to_tick: int,
) -> tuple[dict[str, int], dict[str, dict]]:
    """
    Semantic awareness via one pgvector query over ``agent_memories``.

    similarity = 1 - (embedding <=> query). Per agent, the earliest tick with a
    memory whose similarity ``>= threshold`` (ties broken by highest similarity).
    Read-only — ``last_accessed_tick`` is never mutated. Returns
    ``(first_exposure, evidence_by_agent)``.
    """
    async with session_factory() as session:
        result = await session.execute(
            sql_text(
                """
                WITH sims AS (
                    SELECT agent_id, memory_id, tick_created, description,
                           1 - (embedding <=> CAST(:q AS vector)) AS similarity
                    FROM agent_memories
                    WHERE embedding IS NOT NULL AND tick_created <= :to_tick
                ),
                hits AS (
                    SELECT * FROM sims WHERE similarity >= :threshold
                )
                SELECT DISTINCT ON (agent_id)
                       agent_id, tick_created AS first_tick,
                       memory_id, description, similarity
                FROM hits
                ORDER BY agent_id, tick_created ASC, similarity DESC
                """
            ),
            {"q": str(query_emb), "to_tick": to_tick, "threshold": threshold},
        )
        rows = result.mappings().all()

    first: dict[str, int] = {}
    evidence: dict[str, dict] = {}
    for row in rows:
        agent_id = row["agent_id"]
        first[agent_id] = row["first_tick"]
        evidence[agent_id] = {
            "agent_id": agent_id,
            "first_tick": row["first_tick"],
            "source": "memory",
            "text": (row.get("description") or "")[:_EVIDENCE_TRUNCATE],
            "similarity": float(row["similarity"]) if row.get("similarity") is not None else None,
            "matched_term": None,
        }
    return first, evidence


async def compute_diffusion(
    session_factory,
    *,
    query_text: str,
    method: str,
    threshold: float,
    from_tick: int,
    to_tick: int,
) -> dict:
    """
    Trace how a signal spread across the whole agent population up to ``to_tick``.

    ``method`` selects the awareness signal (``"keyword"`` | ``"embedding"``);
    both share ``build_diffusion_timeline`` so the payload shape is identical.
    """
    async with session_factory() as session:
        result = await session.execute(
            sql_text("SELECT agent_id, role, faction_id FROM agents")
        )
        agents = [
            AgentInfo(agent_id=r["agent_id"], role=r["role"], faction_id=r["faction_id"])
            for r in result.mappings().all()
        ]

    role_by_id = {a.agent_id: a.role for a in agents}
    faction_by_id = {a.agent_id: a.faction_id for a in agents}

    if method == "embedding":
        query_emb = await embedding.embed_query(query_text)
        first_exposure, evidence_by_agent = await _exposure_by_embedding(
            session_factory, query_emb, threshold, to_tick
        )
    else:  # keyword
        terms = parse_terms(query_text)
        async with session_factory() as session:
            mem_result = await session.execute(
                sql_text(
                    """
                    SELECT agent_id, tick_created, description
                    FROM agent_memories
                    WHERE tick_created <= :to_tick
                    """
                ),
                {"to_tick": to_tick},
            )
            memory_rows = mem_result.mappings().all()
            inbox_result = await session.execute(
                sql_text(
                    """
                    SELECT faction_id, target_agent_id, tick_published, content, topic
                    FROM intelligence_reports
                    WHERE tick_published <= :to_tick
                    """
                ),
                {"to_tick": to_tick},
            )
            inbox_rows = inbox_result.mappings().all()

        first_exposure, evidence_list = keyword_first_exposure(
            [dict(r) for r in memory_rows],
            [dict(r) for r in inbox_rows],
            agents,
            terms,
            to_tick,
        )
        evidence_by_agent = {e["agent_id"]: e for e in evidence_list}

    timeline = build_diffusion_timeline(first_exposure, agents, from_tick, to_tick)

    faction_totals: dict[str, int] = {}
    for a in agents:
        faction_totals[a.faction_id] = faction_totals.get(a.faction_id, 0) + 1

    aware_ids = set(first_exposure)
    first_exposure_out = []
    for agent_id, tick in first_exposure.items():
        ev = evidence_by_agent.get(agent_id, {})
        first_exposure_out.append(
            {
                "agent_id": agent_id,
                "role": role_by_id.get(agent_id),
                "faction_id": faction_by_id.get(agent_id),
                "first_tick": tick,
                "source": ev.get("source"),
                "similarity": ev.get("similarity"),
                "evidence_text": ev.get("text"),
                "matched_term": ev.get("matched_term"),
            }
        )
    first_exposure_out.sort(key=lambda r: (r["first_tick"], r["agent_id"]))

    unaware = [
        {"agent_id": a.agent_id, "role": a.role, "faction_id": a.faction_id}
        for a in agents
        if a.agent_id not in aware_ids
    ]

    return {
        "query": query_text,
        "method": method,
        "threshold": threshold,
        "from_tick": from_tick,
        "to_tick": to_tick,
        "total_agents": len(agents),
        "faction_totals": faction_totals,
        "timeline": timeline,
        "first_exposure": first_exposure_out,
        "unaware": unaware,
    }
