import json
import os
from fastapi import FastAPI, WebSocket, WebSocketDisconnect, Depends
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.orm import Session
from sqlalchemy import text

from backend.db import get_db, SessionLocal
from backend.models import Faction, Sector, SectorConnection, Unit, Agent

app = FastAPI()

# Allow the Vite dev server to connect
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://localhost:3000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def init_db():
    """
    Checks if the database is initialized and seeded.
    If factions table doesn't exist, runs schema.sql first.
    If factions table is empty, runs seed.sql to populate the game state.
    """
    from backend.db import engine
    db = SessionLocal()
    try:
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


@app.on_event("startup")
def startup_event():
    init_db()


def _get_game_state(db: Session) -> dict:
    """
    Returns the full game state as a dict loaded dynamically from the database.
    """
    factions = db.query(Faction).all()
    sectors = db.query(Sector).all()
    connections = db.query(SectorConnection).all()
    units = db.query(Unit).all()
    agents = db.query(Agent).all()

    return {
        "tick": 0,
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
                "faction_id": a.faction_id
            } for a in agents
        ]
    }


@app.get("/")
def read_root():
    return {"Hello": "World"}


@app.get("/api/game-state")
def get_game_state(db: Session = Depends(get_db)):
    """REST fallback for the game state."""
    return _get_game_state(db)


@app.websocket("/ws/game-state")
async def websocket_game_state(websocket: WebSocket):
    """
    WebSocket endpoint for real-time game state updates.
    On connect: sends the full game state.
    """
    await websocket.accept()
    try:
        # Send initial full state on connect
        db = SessionLocal()
        try:
            state = _get_game_state(db)
        finally:
            db.close()
            
        await websocket.send_json({"type": "full_state", "data": state})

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


@app.post("/wake-up")
async def wake_up():
    # agent = Agent()
    # await agent.wake_up()
    return {"message": "Agent is awake"}
