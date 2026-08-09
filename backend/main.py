import json
import logging
import os
from contextlib import asynccontextmanager

from fastapi import FastAPI, WebSocket, WebSocketDisconnect, Depends, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from sqlalchemy.orm import Session
from sqlalchemy import text

from core.db import get_db, SessionLocal, AsyncSessionLocal
from core.models import Faction, Sector, SectorConnection, Unit, Agent
from core.orchestrator import Orchestrator, FeatureFlags
from core.cost_tracker import cost_tracker
from core.table_explorer import read_table_rows, is_readable_table, READABLE_TABLES
from core.diffusion import compute_diffusion
from agent.interview_questions import DEFAULT_QUESTIONS

# --- Logging configuration ---
# Set LOG_LEVEL=DEBUG to see all LLM prompts and responses.
_log_level = os.getenv("LOG_LEVEL", "INFO").upper()
_log_format = "%(asctime)s %(levelname)-8s [%(name)s] %(message)s"
_log_datefmt = "%H:%M:%S"

logging.basicConfig(
    level=_log_level,
    format=_log_format,
    datefmt=_log_datefmt,
)

# Also write logs to a file
_file_handler = logging.FileHandler(
    os.path.join(os.path.dirname(__file__), "debug.log"),
    mode="w",  # overwrite each run; change to "a" to append
    encoding="utf-8",
)
_file_handler.setLevel(_log_level)
_file_handler.setFormatter(logging.Formatter(_log_format, datefmt=_log_datefmt))
logging.getLogger().addHandler(_file_handler)

# When debugging, also enable ADK/GenAI internal logs
if _log_level == "DEBUG":
    logging.getLogger("google.adk").setLevel(logging.DEBUG)
    logging.getLogger("google.genai").setLevel(logging.DEBUG)

logger = logging.getLogger(__name__)

# Global orchestrator instance
orchestrator: Orchestrator | None = None

# Track connected WebSocket clients for broadcasting
ws_clients: list[WebSocket] = []


def init_db():
    """
    Checks if the database is initialized and seeded.
    If factions table doesn't exist, runs schema.sql first.
    If factions table is empty, runs seed.sql to populate the game state.
    """
    from core.db import engine
    db = SessionLocal()
    try:
        # Lightweight, idempotent migrations for already-provisioned DBs (the
        # schema.sql path only runs on a fresh DB). Adds the tool_calls audit
        # column to agent_reasoning if an older schema predates it.
        try:
            db.execute(text(
                "ALTER TABLE agent_reasoning ADD COLUMN IF NOT EXISTS tool_calls TEXT"
            ))
            db.commit()
        except Exception:
            db.rollback()

        # Check if factions table exists and has rows
        try:
            result = db.execute(text("SELECT COUNT(*) FROM factions"))
            count = result.scalar()
            if count > 0:
                print("Database already seeded.")
                return
        except Exception:
            # Table doesn't exist, we need to run schema.sql first
            print("factions table not found. Creating schema...")
            db.rollback()
            schema_path = os.path.join(os.path.dirname(__file__), "schema.sql")
            if os.path.exists(schema_path):
                with open(schema_path, "r") as f:
                    schema_sql = f.read()
                # Split statements by semicolon
                statements = schema_sql.split(";")
                for statement in statements:
                    stmt = statement.strip()
                    if stmt:
                        # Skip or handle Vector extension line if on SQLite
                        if "vector" in stmt.lower() and engine.url.drivername.startswith("sqlite"):
                            continue
                        try:
                            db.execute(text(stmt))
                            db.commit()
                        except Exception as e:
                            print(f"Error executing schema statement: {e}")
                            db.rollback()
            else:
                print("schema.sql not found!")

        # Now, if we reached here, either factions table was created or was empty.
        # Seed the database
        print("Seeding database...")
        seed_path = os.path.join(os.path.dirname(__file__), "seed.sql")
        if os.path.exists(seed_path):
            with open(seed_path, "r") as f:
                seed_sql = f.read()
            # Split by semicolon
            statements = seed_sql.split(";")
            for statement in statements:
                # Clean up comments and strip whitespace
                lines = []
                for line in statement.split("\n"):
                    if not line.strip().startswith("--"):
                        lines.append(line)
                stmt = "\n".join(lines).strip()
                if stmt:
                    try:
                        db.execute(text(stmt))
                        db.commit()
                    except Exception as e:
                        print(f"Error executing seed statement: {e}")
                        db.rollback()
            print("Database successfully initialized and seeded.")
        else:
            print("seed.sql not found!")
    finally:
        db.close()


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Async lifespan: init DB and orchestrator on startup."""
    global orchestrator

    # Initialize database (sync — for schema/seed)
    init_db()

    # Initialize orchestrator — broadcast state to WebSocket clients whenever
    # the orchestrator reports a change (tick completed or status changed).
    orchestrator = Orchestrator(
        session_factory=AsyncSessionLocal,
        on_broadcast=_on_orchestrator_broadcast,
    )
    await orchestrator.initialize()
    logger.info("Orchestrator initialized and ready.")

    yield

    # Shutdown: stop simulation if running
    if orchestrator and orchestrator._running:
        await orchestrator.stop()


app = FastAPI(lifespan=lifespan)

# Allow the Vite dev server to connect
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://localhost:3000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def _get_game_state(db: Session) -> dict:
    """
    Returns the full game state as a dict loaded dynamically from the database.
    """
    factions = db.query(Faction).all()
    sectors = db.query(Sector).all()
    connections = db.query(SectorConnection).all()
    units = db.query(Unit).all()
    agents = db.query(Agent).all()

    # Get game state (tick, status)
    try:
        gs_result = db.execute(text("SELECT current_tick, status, winner_faction_id FROM game_state WHERE id = 1"))
        gs = gs_result.mappings().first()
        tick = gs["current_tick"] if gs else 0
        status = gs["status"] if gs else "paused"
        winner = gs["winner_faction_id"] if gs else None
    except Exception:
        tick = 0
        status = "paused"
        winner = None

    return {
        "tick": tick,
        "status": status,
        "winner": winner,
        "cost": cost_tracker.snapshot(),
        "factions": [
            {
                "faction_id": f.faction_id,
                "name": f.name,
                "ideology": f.ideology,
                "national_morale": f.national_morale,
                "resource_points": f.resource_points
            } for f in factions
        ],
        "sectors": [
            {
                "sector_id": s.sector_id,
                "name": s.name,
                "terrain_type": s.terrain_type,
                "strategic_value": s.strategic_value,
                "controlling_faction_id": s.controlling_faction_id,
                "pos_x": s.pos_x,
                "pos_y": s.pos_y,
                "is_capital": s.is_capital
            } for s in sectors
        ],
        "connections": [
            {
                "sector_a_id": c.sector_a_id,
                "sector_b_id": c.sector_b_id,
                "travel_time_ticks": c.travel_time_ticks
            } for c in connections
        ],
        "units": [
            {
                "unit_id": u.unit_id,
                "name": u.name,
                "faction_id": u.faction_id,
                "current_sector_id": u.current_sector_id,
                "commander_agent_id": u.commander_agent_id,
                "unit_type": u.unit_type,
                "combat_effectiveness": u.combat_effectiveness,
                "status": u.status
            } for u in units
        ],
        "agents": [
            {
                "agent_id": a.agent_id,
                "name": a.name,
                "role": a.role,
                "faction_id": a.faction_id,
                "clearance_level": a.clearance_level
            } for a in agents
        ]
    }


def _get_event_backlog(db: Session) -> list[dict]:
    """
    Return the canonical event stream (tick_log) ordered as written, so a newly
    connected client can hydrate the time-travel store with the full backlog.
    The whole stream is returned (no truncation) because it is the single source
    of truth for both the live view and the timeline replay (per ADR 0001).
    """
    result = db.execute(
        text("""
            SELECT log_id, tick, phase, agent_id, event_type, detail
            FROM tick_log
            ORDER BY log_id
        """)
    )
    rows = result.mappings().all()
    events = []
    for r in rows:
        detail = r["detail"]
        if isinstance(detail, str):
            try:
                detail = json.loads(detail)
            except (ValueError, TypeError):
                detail = {}
        elif detail is None:
            detail = {}
        events.append({
            "log_id": r["log_id"],
            "tick": r["tick"],
            "phase": r["phase"],
            "agent_id": r["agent_id"],
            "event_type": r["event_type"],
            "detail": detail,
        })
    return events


# ------------------------------------------------------------------
# REST Endpoints
# ------------------------------------------------------------------

@app.get("/")
def read_root():
    return {"Hello": "World"}


@app.get("/api/game-state")
def get_game_state(db: Session = Depends(get_db)):
    """REST endpoint for the full game state."""
    return _get_game_state(db)


class AdvanceTickResponse(BaseModel):
    tick: int
    phases: dict
    winner: str | None = None


@app.post("/api/advance-tick")
async def advance_tick(feature_flags: FeatureFlags | None = None):
    """Manually advance the simulation by one tick. Optionally update feature flags first."""
    if not orchestrator:
        return {"error": "Orchestrator not initialized"}
    if feature_flags is not None:
        orchestrator.set_features(feature_flags)
    result = await orchestrator.advance_tick()
    return result


class StartSimulationRequest(BaseModel):
    tick_interval_seconds: int = 30
    feature_flags: FeatureFlags | None = None


@app.post("/api/start-simulation")
async def start_simulation(req: StartSimulationRequest):
    """Start the autonomous simulation loop."""
    if not orchestrator:
        return {"error": "Orchestrator not initialized"}
    if req.feature_flags is not None:
        orchestrator.set_features(req.feature_flags)
    await orchestrator.start_auto_advance(req.tick_interval_seconds)
    return {"status": "running", "tick_interval_seconds": req.tick_interval_seconds}


@app.get("/api/feature-flags")
async def get_feature_flags():
    """Return the current active feature flags for the simulation."""
    if not orchestrator:
        return {"error": "Orchestrator not initialized"}
    flags = orchestrator.get_features()
    return {
        "enable_press": flags.enable_press,
        "enable_intel_officer": flags.enable_intel_officer,
        "enable_common_people": flags.enable_common_people,
        "enable_diplomacy": flags.enable_diplomacy,
    }


@app.post("/api/stop-simulation")
async def stop_simulation():
    """Stop the autonomous simulation loop."""
    if not orchestrator:
        return {"error": "Orchestrator not initialized"}
    await orchestrator.stop()
    return {"status": "paused"}


@app.get("/api/agent/{agent_id}/memories")
async def get_agent_memories(
    agent_id: str, limit: int = 50, offset: int = 0, up_to_tick: int | None = None
):
    """
    Get paginated memories for a specific agent. When ``up_to_tick`` is given,
    only memories created at or before that tick are returned, so the Agent
    Inspector shows the memory stream *as of* the scrubbed tick (issue #6)
    rather than the newest memories of the live game.
    """
    async with AsyncSessionLocal() as session:
        from sqlalchemy import text as sql_text
        clause = "WHERE agent_id = :agent_id"
        params = {"agent_id": agent_id, "limit": limit, "offset": offset}
        if up_to_tick is not None:
            clause += " AND tick_created <= :up_to_tick"
            params["up_to_tick"] = up_to_tick
        result = await session.execute(
            sql_text(f"""
                SELECT memory_id, tick_created, type, description,
                       importance_score, last_accessed_tick
                FROM agent_memories
                {clause}
                ORDER BY tick_created DESC, memory_id DESC
                LIMIT :limit OFFSET :offset
            """),
            params,
        )
        rows = result.mappings().all()

    return {
        "agent_id": agent_id,
        "count": len(rows),
        "memories": [dict(r) for r in rows],
    }


@app.get("/api/tick-log/{tick}")
async def get_tick_log(tick: int):
    """Get all log entries for a specific tick."""
    async with AsyncSessionLocal() as session:
        from sqlalchemy import text as sql_text
        result = await session.execute(
            sql_text("""
                SELECT log_id, tick, phase, agent_id, event_type, detail, created_at
                FROM tick_log
                WHERE tick = :tick
                ORDER BY log_id
            """),
            {"tick": tick},
        )
        rows = result.mappings().all()

    return {
        "tick": tick,
        "count": len(rows),
        "events": [
            {
                "log_id": r["log_id"],
                "phase": r["phase"],
                "agent_id": r["agent_id"],
                "event_type": r["event_type"],
                "detail": r["detail"] if isinstance(r["detail"], dict) else json.loads(r["detail"]) if r["detail"] else {},
                "created_at": str(r["created_at"]) if r["created_at"] else None,
            }
            for r in rows
        ],
    }


@app.get("/api/snapshot/{tick}")
async def get_snapshot(tick: int):
    """
    Return the persisted per-tick world snapshot (units, sector control,
    factions, active orders) for a requested tick, so the time-travel store can
    hydrate any past tick and reconstruct that tick's world (per ADR 0001).
    """
    async with AsyncSessionLocal() as session:
        from sqlalchemy import text as sql_text
        result = await session.execute(
            sql_text("SELECT tick, world FROM tick_snapshots WHERE tick = :tick"),
            {"tick": tick},
        )
        row = result.mappings().first()

    if row is None:
        raise HTTPException(status_code=404, detail=f"No snapshot for tick {tick}")

    world = row["world"]
    if isinstance(world, str):
        world = json.loads(world)
    return {"tick": row["tick"], "world": world}


@app.get("/api/events")
async def get_events(from_tick: int = 0, to_tick: int | None = None):
    """
    Return the canonical Event stream (tick_log) for a tick range [from_tick,
    to_tick], ordered as written. ``to_tick`` omitted means "up to the latest".
    The store applies these events on top of a tick's snapshot.
    """
    async with AsyncSessionLocal() as session:
        from sqlalchemy import text as sql_text
        if to_tick is None:
            clause = "WHERE tick >= :from_tick"
            params = {"from_tick": from_tick}
        else:
            clause = "WHERE tick >= :from_tick AND tick <= :to_tick"
            params = {"from_tick": from_tick, "to_tick": to_tick}
        result = await session.execute(
            sql_text(f"""
                SELECT log_id, tick, phase, agent_id, event_type, detail
                FROM tick_log
                {clause}
                ORDER BY log_id
            """),
            params,
        )
        rows = result.mappings().all()

    events = []
    for r in rows:
        detail = r["detail"]
        if isinstance(detail, str):
            try:
                detail = json.loads(detail)
            except (ValueError, TypeError):
                detail = {}
        elif detail is None:
            detail = {}
        events.append({
            "log_id": r["log_id"],
            "tick": r["tick"],
            "phase": r["phase"],
            "agent_id": r["agent_id"],
            "event_type": r["event_type"],
            "detail": detail,
        })

    return {
        "from_tick": from_tick,
        "to_tick": to_tick,
        "count": len(events),
        "events": events,
    }


@app.get("/api/agent/{agent_id}/reasoning/{tick}")
async def get_agent_reasoning(agent_id: str, tick: int):
    """
    Serve the exact prompt sent to an agent and the raw LLM response for a given
    tick (issue #6), for the god-mode Agent Inspector. 404 when no reasoning was
    persisted for that agent+tick.
    """
    assert orchestrator is not None
    row = await orchestrator.get_reasoning(agent_id, tick)

    if row is None:
        raise HTTPException(
            status_code=404,
            detail=f"No reasoning for agent {agent_id} at tick {tick}",
        )
    return {
        "agent_id": agent_id,
        "tick": tick,
        "prompt": row["prompt"],
        "response": row["response"],
        "tool_calls": row.get("tool_calls", []),
    }


@app.get("/api/agent/{agent_id}/intel")
async def get_agent_intel(agent_id: str, tick: int | None = None):
    """
    Return the intelligence reports an agent received, up to ``tick`` (inclusive)
    when given. Reports are scoped to the agent's faction / direct messages but
    returned **ungated** (including classification_level); the frontend store
    gates by clearance in spectator view and shows everything in god-mode (#6).
    """
    async with AsyncSessionLocal() as session:
        from sqlalchemy import text as sql_text
        agent_row = (await session.execute(
            sql_text("SELECT faction_id, clearance_level FROM agents WHERE agent_id = :agent_id"),
            {"agent_id": agent_id},
        )).mappings().first()
        if agent_row is None:
            raise HTTPException(status_code=404, detail=f"Unknown agent {agent_id}")

        clause = """
            WHERE (faction_id = :faction OR faction_id IS NULL)
              AND (target_agent_id = :agent OR target_agent_id IS NULL)
        """
        params = {"faction": agent_row["faction_id"], "agent": agent_id}
        if tick is not None:
            clause += " AND tick_published <= :tick"
            params["tick"] = tick

        result = await session.execute(
            sql_text(f"""
                SELECT report_id, tick_published, classification_level,
                       sender_agent_id, target_agent_id, topic, content, is_priority
                FROM intelligence_reports
                {clause}
                ORDER BY tick_published DESC, report_id DESC
            """),
            params,
        )
        rows = result.mappings().all()

    return {
        "agent_id": agent_id,
        "clearance_level": agent_row["clearance_level"],
        "count": len(rows),
        "reports": [dict(r) for r in rows],
    }


@app.get("/api/tables")
async def list_tables():
    """
    List the tables the god-mode raw explorer may browse, with the column that
    scopes each to a tick (null when the table has no tick dimension). Read-only.
    """
    return {
        "tables": [
            {"table": name, "tick_column": tick_col}
            for name, tick_col in READABLE_TABLES.items()
        ]
    }


@app.get("/api/table/{table}")
async def get_table(table: str, tick: int | None = None, limit: int = 500):
    """
    Generic read-only table read for the god-mode raw explorer (#7). Returns the
    rows of a whitelisted ``table`` scoped to ``tick`` (rows as of that tick when
    the table has a tick column). 404 for any non-whitelisted table so "browse
    any table" can never become "read anything". No writes are ever performed.
    """
    if not is_readable_table(table):
        raise HTTPException(status_code=404, detail=f"Table {table!r} is not readable")
    rows = await read_table_rows(AsyncSessionLocal, table, tick=tick, limit=limit)
    return {"table": table, "tick": tick, "count": len(rows), "rows": rows}


# ------------------------------------------------------------------
# Research tooling (Smallville-style aggregate evaluation)
# ------------------------------------------------------------------

@app.get("/api/research/diffusion")
async def research_diffusion(
    query: str | None = None,
    seed_memory_id: int | None = None,
    method: str = "keyword",
    threshold: float = 0.6,
    from_tick: int = 0,
    to_tick: int | None = None,
):
    """
    Trace how a piece of information spread across the agent population over ticks.

    ``method`` selects the awareness signal:
      - ``keyword``   (default) — deterministic term match over inbox + memory,
                       no token cost. ``query`` is comma-split into match terms.
      - ``embedding`` — semantic cosine over memory embeddings; costs one
                        embedding call and honours ``threshold``.

    Provide either ``query`` or ``seed_memory_id`` (the latter's description is
    used as the query text). ``to_tick`` defaults to the current tick.
    """
    if method not in ("keyword", "embedding"):
        raise HTTPException(status_code=400, detail="method must be 'keyword' or 'embedding'")

    query_text = query
    async with AsyncSessionLocal() as session:
        if seed_memory_id is not None:
            row = (
                await session.execute(
                    text("SELECT description FROM agent_memories WHERE memory_id = :mid"),
                    {"mid": seed_memory_id},
                )
            ).mappings().first()
            if row is None:
                raise HTTPException(status_code=404, detail=f"memory {seed_memory_id} not found")
            query_text = row["description"]

        if not query_text:
            raise HTTPException(status_code=400, detail="query or seed_memory_id is required")

        if to_tick is None:
            to_tick = (
                await session.execute(text("SELECT current_tick FROM game_state WHERE id = 1"))
            ).scalar_one_or_none() or 0

    return await compute_diffusion(
        AsyncSessionLocal,
        query_text=query_text,
        method=method,
        threshold=threshold,
        from_tick=from_tick,
        to_tick=to_tick,
    )


class InterviewRequest(BaseModel):
    questions: list[dict] | None = None
    agent_ids: list[str] | None = None
    label: str | None = None


@app.get("/api/research/interview/questions")
async def research_interview_questions():
    """The default interview battery (id/category/text)."""
    return {"questions": DEFAULT_QUESTIONS}


@app.post("/api/research/interview")
async def research_run_interview(req: InterviewRequest):
    """
    Run a controlled-interview batch (one LLM call per question per agent).

    Read-only w.r.t. the simulation. Defaults to the full default question set
    and every loaded agent. Returns the grouped answer matrix payload.
    """
    if not orchestrator:
        return {"error": "Orchestrator not initialized"}

    questions = req.questions or DEFAULT_QUESTIONS
    normalized: list[dict] = []
    for q in questions:
        if not q.get("id") or not q.get("text"):
            raise HTTPException(status_code=400, detail="each question needs 'id' and 'text'")
        normalized.append(
            {"id": q["id"], "text": q["text"], "category": q.get("category", "custom")}
        )

    return await orchestrator.run_interview(
        questions=normalized, agent_ids=req.agent_ids, label=req.label
    )


@app.get("/api/research/interviews")
async def research_interview_batches():
    """List past interview batches (summary), newest first."""
    if not orchestrator:
        return {"error": "Orchestrator not initialized"}
    return {"batches": await orchestrator.get_interview_batches()}


@app.get("/api/research/interviews/{batch_id}")
async def research_interview_batch(batch_id: str):
    """Full grouped payload for one interview batch."""
    if not orchestrator:
        return {"error": "Orchestrator not initialized"}
    payload = await orchestrator.get_interview_batch(batch_id)
    if payload is None:
        raise HTTPException(status_code=404, detail=f"interview batch {batch_id!r} not found")
    return payload


# ------------------------------------------------------------------
# WebSocket
# ------------------------------------------------------------------

@app.websocket("/ws/game-state")
async def websocket_game_state(websocket: WebSocket):
    """
    WebSocket endpoint for real-time game state updates.
    On connect: sends the full game state.
    """
    await websocket.accept()
    ws_clients.append(websocket)
    try:
        # Send initial full state on connect
        db = SessionLocal()
        try:
            state = _get_game_state(db)
        finally:
            db.close()

        await websocket.send_json({"type": "full_state", "data": state})

        # Send the event backlog so the client's time-travel store can hydrate
        # the full history (per ADR 0001: initial snapshot + backlog on connect).
        db = SessionLocal()
        try:
            backlog = _get_event_backlog(db)
        finally:
            db.close()
        await websocket.send_json({"type": "event_backlog", "events": backlog})

        # Keep connection alive — wait for messages (e.g. client pings)
        while True:
            data = await websocket.receive_text()
            if data == "ping":
                await websocket.send_json({"type": "pong"})
            elif data == "get_state":
                db = SessionLocal()
                try:
                    state = _get_game_state(db)
                finally:
                    db.close()
                await websocket.send_json({"type": "full_state", "data": state})
    except WebSocketDisconnect:
        pass
    finally:
        if websocket in ws_clients:
            ws_clients.remove(websocket)


async def _on_orchestrator_broadcast(message: dict) -> None:
    """
    Orchestrator broadcast hook.

    The orchestrator emits an incremental stream: ``tick_started`` /
    ``tick_completed`` lifecycle messages, one ``event`` per tick_log row the
    moment it is written, and ``status_changed`` transitions. We forward each
    message verbatim so the client's time-travel store sees the same ordered
    event stream the timeline replays. On tick/status boundaries we also push a
    coarse ``full_state`` snapshot so panels that read the snapshot stay correct.
    """
    await _broadcast_message(message)
    if message.get("type") in ("tick_completed", "status_changed"):
        await _broadcast_state()


async def _broadcast_message(message: dict) -> None:
    """Send a raw message dict to all connected WebSocket clients."""
    if not ws_clients:
        return
    dead_clients = []
    for ws in ws_clients:
        try:
            await ws.send_json(message)
        except Exception:
            dead_clients.append(ws)
    for ws in dead_clients:
        if ws in ws_clients:
            ws_clients.remove(ws)


async def _broadcast_state():
    """Broadcast the current game state to all connected WebSocket clients."""
    if not ws_clients:
        return
    db = SessionLocal()
    try:
        state = _get_game_state(db)
    finally:
        db.close()

    dead_clients = []
    for ws in ws_clients:
        try:
            await ws.send_json({"type": "full_state", "data": state})
        except Exception:
            dead_clients.append(ws)

    for ws in dead_clients:
        ws_clients.remove(ws)
