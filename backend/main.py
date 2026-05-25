import json
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware

app = FastAPI()

# Allow the Vite dev server to connect
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://localhost:3000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def _get_game_state() -> dict:
    """
    Returns the full game state as a dict.
    TODO: Replace with actual DB queries once the backend is wired up.
    For now this is hardcoded from seed.sql so the frontend can render immediately.
    """
    return {
        "tick": 0,
        "factions": [
            {"faction_id": "blue_team", "name": "Blue Team", "ideology": "Democracy", "national_morale": 100, "resource_points": 1000},
            {"faction_id": "red_team", "name": "Red Team", "ideology": "Autocracy", "national_morale": 100, "resource_points": 1000},
        ],
        "sectors": [
            # Blue Territory
            {"sector_id": "blue_capital", "name": "Blue Capital", "terrain_type": "urban", "strategic_value": 5, "controlling_faction_id": "blue_team", "pos_x": 0, "pos_y": 350, "is_capital": True},
            {"sector_id": "blue_capital_outskirts", "name": "Blue Capital Outskirts", "terrain_type": "urban", "strategic_value": 3, "controlling_faction_id": "blue_team", "pos_x": 280, "pos_y": 350, "is_capital": False},
            {"sector_id": "blue_north_hq", "name": "Blue North Command HQ", "terrain_type": "plains", "strategic_value": 3, "controlling_faction_id": "blue_team", "pos_x": 280, "pos_y": 100, "is_capital": False},
            {"sector_id": "blue_north_border", "name": "Blue North Border Outpost", "terrain_type": "hills", "strategic_value": 2, "controlling_faction_id": "blue_team", "pos_x": 530, "pos_y": 30, "is_capital": False},
            {"sector_id": "blue_north_valley", "name": "Blue North Pass Valley", "terrain_type": "plains", "strategic_value": 2, "controlling_faction_id": "blue_team", "pos_x": 530, "pos_y": 180, "is_capital": False},
            {"sector_id": "blue_south_hq", "name": "Blue South Command HQ", "terrain_type": "mountains", "strategic_value": 3, "controlling_faction_id": "blue_team", "pos_x": 280, "pos_y": 600, "is_capital": False},
            {"sector_id": "blue_south_border", "name": "Blue South Border Outpost", "terrain_type": "forest", "strategic_value": 2, "controlling_faction_id": "blue_team", "pos_x": 530, "pos_y": 530, "is_capital": False},
            {"sector_id": "blue_south_coast", "name": "Blue South Coast Road", "terrain_type": "plains", "strategic_value": 2, "controlling_faction_id": "blue_team", "pos_x": 530, "pos_y": 680, "is_capital": False},
            # Red Territory
            {"sector_id": "red_capital", "name": "Red Capital", "terrain_type": "urban", "strategic_value": 5, "controlling_faction_id": "red_team", "pos_x": 1520, "pos_y": 350, "is_capital": True},
            {"sector_id": "red_capital_outskirts", "name": "Red Capital Outskirts", "terrain_type": "urban", "strategic_value": 3, "controlling_faction_id": "red_team", "pos_x": 1240, "pos_y": 350, "is_capital": False},
            {"sector_id": "red_north_hq", "name": "Red North Command HQ", "terrain_type": "plains", "strategic_value": 3, "controlling_faction_id": "red_team", "pos_x": 1240, "pos_y": 100, "is_capital": False},
            {"sector_id": "red_north_border", "name": "Red North Border Outpost", "terrain_type": "hills", "strategic_value": 2, "controlling_faction_id": "red_team", "pos_x": 990, "pos_y": 30, "is_capital": False},
            {"sector_id": "red_north_valley", "name": "Red North Pass Valley", "terrain_type": "plains", "strategic_value": 2, "controlling_faction_id": "red_team", "pos_x": 990, "pos_y": 180, "is_capital": False},
            {"sector_id": "red_south_hq", "name": "Red South Command HQ", "terrain_type": "mountains", "strategic_value": 3, "controlling_faction_id": "red_team", "pos_x": 1240, "pos_y": 600, "is_capital": False},
            {"sector_id": "red_south_border", "name": "Red South Border Outpost", "terrain_type": "forest", "strategic_value": 2, "controlling_faction_id": "red_team", "pos_x": 990, "pos_y": 530, "is_capital": False},
            {"sector_id": "red_south_coast", "name": "Red South Coast Road", "terrain_type": "plains", "strategic_value": 2, "controlling_faction_id": "red_team", "pos_x": 990, "pos_y": 680, "is_capital": False},
            # Contested
            {"sector_id": "contested_center", "name": "Heartland Ruins", "terrain_type": "urban", "strategic_value": 4, "controlling_faction_id": None, "pos_x": 760, "pos_y": 350, "is_capital": False},
            {"sector_id": "no_mans_land_north", "name": "No Man's Land North", "terrain_type": "desert", "strategic_value": 3, "controlling_faction_id": None, "pos_x": 760, "pos_y": 30, "is_capital": False},
            {"sector_id": "contested_north_valley", "name": "North Valley Canyon", "terrain_type": "mountains", "strategic_value": 2, "controlling_faction_id": None, "pos_x": 760, "pos_y": 180, "is_capital": False},
            {"sector_id": "no_mans_land_south", "name": "No Man's Land South", "terrain_type": "swamp", "strategic_value": 3, "controlling_faction_id": None, "pos_x": 760, "pos_y": 530, "is_capital": False},
            {"sector_id": "contested_south_coast", "name": "South Coast Archipelago", "terrain_type": "plains", "strategic_value": 2, "controlling_faction_id": None, "pos_x": 760, "pos_y": 680, "is_capital": False},
        ],
        "connections": [
            # Blue Internal
            {"sector_a_id": "blue_capital", "sector_b_id": "blue_capital_outskirts", "travel_time_ticks": 2},
            {"sector_a_id": "blue_capital_outskirts", "sector_b_id": "blue_north_hq", "travel_time_ticks": 2},
            {"sector_a_id": "blue_capital_outskirts", "sector_b_id": "blue_south_hq", "travel_time_ticks": 2},
            {"sector_a_id": "blue_north_border", "sector_b_id": "blue_north_hq", "travel_time_ticks": 2},
            {"sector_a_id": "blue_north_hq", "sector_b_id": "blue_north_valley", "travel_time_ticks": 2},
            {"sector_a_id": "blue_south_border", "sector_b_id": "blue_south_hq", "travel_time_ticks": 2},
            {"sector_a_id": "blue_south_coast", "sector_b_id": "blue_south_hq", "travel_time_ticks": 2},
            # Red Internal
            {"sector_a_id": "red_capital", "sector_b_id": "red_capital_outskirts", "travel_time_ticks": 2},
            {"sector_a_id": "red_capital_outskirts", "sector_b_id": "red_north_hq", "travel_time_ticks": 2},
            {"sector_a_id": "red_capital_outskirts", "sector_b_id": "red_south_hq", "travel_time_ticks": 2},
            {"sector_a_id": "red_north_border", "sector_b_id": "red_north_hq", "travel_time_ticks": 2},
            {"sector_a_id": "red_north_hq", "sector_b_id": "red_north_valley", "travel_time_ticks": 2},
            {"sector_a_id": "red_south_border", "sector_b_id": "red_south_hq", "travel_time_ticks": 2},
            {"sector_a_id": "red_south_coast", "sector_b_id": "red_south_hq", "travel_time_ticks": 2},
            # Central Corridor
            {"sector_a_id": "blue_capital_outskirts", "sector_b_id": "contested_center", "travel_time_ticks": 3},
            {"sector_a_id": "contested_center", "sector_b_id": "red_capital_outskirts", "travel_time_ticks": 3},
            # North Front
            {"sector_a_id": "blue_north_border", "sector_b_id": "no_mans_land_north", "travel_time_ticks": 3},
            {"sector_a_id": "no_mans_land_north", "sector_b_id": "red_north_border", "travel_time_ticks": 3},
            {"sector_a_id": "blue_north_valley", "sector_b_id": "contested_north_valley", "travel_time_ticks": 3},
            {"sector_a_id": "contested_north_valley", "sector_b_id": "red_north_valley", "travel_time_ticks": 3},
            # South Front
            {"sector_a_id": "blue_south_border", "sector_b_id": "no_mans_land_south", "travel_time_ticks": 3},
            {"sector_a_id": "no_mans_land_south", "sector_b_id": "red_south_border", "travel_time_ticks": 3},
            {"sector_a_id": "blue_south_coast", "sector_b_id": "contested_south_coast", "travel_time_ticks": 3},
            {"sector_a_id": "contested_south_coast", "sector_b_id": "red_south_coast", "travel_time_ticks": 3},
        ],
        "units": [
            # Blue North
            {"unit_id": "blue_infantry_1", "name": "Blue 1st Infantry Division", "faction_id": "blue_team", "current_sector_id": "blue_north_hq", "unit_type": "infantry", "combat_effectiveness": 100, "status": "idle"},
            {"unit_id": "blue_armor_1", "name": "Blue 1st Armored Division", "faction_id": "blue_team", "current_sector_id": "blue_north_border", "unit_type": "armor", "combat_effectiveness": 100, "status": "idle"},
            {"unit_id": "blue_infantry_3", "name": "Blue 3rd Infantry Division", "faction_id": "blue_team", "current_sector_id": "blue_north_valley", "unit_type": "infantry", "combat_effectiveness": 100, "status": "idle"},
            # Blue South
            {"unit_id": "blue_infantry_2", "name": "Blue 2nd Infantry Division", "faction_id": "blue_team", "current_sector_id": "blue_south_hq", "unit_type": "infantry", "combat_effectiveness": 100, "status": "idle"},
            {"unit_id": "blue_artillery_1", "name": "Blue 1st Artillery Brigade", "faction_id": "blue_team", "current_sector_id": "blue_south_border", "unit_type": "artillery", "combat_effectiveness": 100, "status": "idle"},
            {"unit_id": "blue_armor_2", "name": "Blue 2nd Armored Division", "faction_id": "blue_team", "current_sector_id": "blue_south_coast", "unit_type": "armor", "combat_effectiveness": 100, "status": "idle"},
            # Red North
            {"unit_id": "red_infantry_1", "name": "Red 1st Infantry Division", "faction_id": "red_team", "current_sector_id": "red_north_hq", "unit_type": "infantry", "combat_effectiveness": 100, "status": "idle"},
            {"unit_id": "red_armor_1", "name": "Red 1st Armored Division", "faction_id": "red_team", "current_sector_id": "red_north_border", "unit_type": "armor", "combat_effectiveness": 100, "status": "idle"},
            {"unit_id": "red_infantry_3", "name": "Red 3rd Infantry Division", "faction_id": "red_team", "current_sector_id": "red_north_valley", "unit_type": "infantry", "combat_effectiveness": 100, "status": "idle"},
            # Red South
            {"unit_id": "red_infantry_2", "name": "Red 2nd Infantry Division", "faction_id": "red_team", "current_sector_id": "red_south_hq", "unit_type": "infantry", "combat_effectiveness": 100, "status": "idle"},
            {"unit_id": "red_artillery_1", "name": "Red 1st Artillery Brigade", "faction_id": "red_team", "current_sector_id": "red_south_border", "unit_type": "artillery", "combat_effectiveness": 100, "status": "idle"},
            {"unit_id": "red_armor_2", "name": "Red 2nd Armored Division", "faction_id": "red_team", "current_sector_id": "red_south_coast", "unit_type": "armor", "combat_effectiveness": 100, "status": "idle"},
        ],
        "agents": [
            {"agent_id": "blue_pm", "name": "Prime Minister Winston", "role": "pm", "faction_id": "blue_team"},
            {"agent_id": "blue_intel_officer", "name": "Chief Intel Officer Turing", "role": "intel_officer", "faction_id": "blue_team"},
            {"agent_id": "blue_general_north", "name": "General Patton (North)", "role": "general", "faction_id": "blue_team"},
            {"agent_id": "blue_general_south", "name": "General Montgomery (South)", "role": "general", "faction_id": "blue_team"},
            {"agent_id": "red_pm", "name": "Chancellor Sophia", "role": "pm", "faction_id": "red_team"},
            {"agent_id": "red_intel_officer", "name": "Chief Intel Officer Sorge", "role": "intel_officer", "faction_id": "red_team"},
            {"agent_id": "red_general_north", "name": "General Zhukov (North)", "role": "general", "faction_id": "red_team"},
            {"agent_id": "red_general_south", "name": "General Rommel (South)", "role": "general", "faction_id": "red_team"},
        ],
    }


@app.get("/")
def read_root():
    return {"Hello": "World"}


@app.get("/api/game-state")
def get_game_state():
    """REST fallback for the game state."""
    return _get_game_state()


@app.websocket("/ws/game-state")
async def websocket_game_state(websocket: WebSocket):
    """
    WebSocket endpoint for real-time game state updates.
    On connect: sends the full game state.
    TODO: Push incremental updates as the simulation runs.
    """
    await websocket.accept()
    try:
        # Send initial full state on connect
        await websocket.send_json({"type": "full_state", "data": _get_game_state()})

        # Keep connection alive — wait for messages (e.g. client pings)
        while True:
            data = await websocket.receive_text()
            # Stub: echo back current state on any message
            if data == "ping":
                await websocket.send_json({"type": "pong"})
            elif data == "get_state":
                await websocket.send_json({"type": "full_state", "data": _get_game_state()})
    except WebSocketDisconnect:
        pass


@app.post("/wake-up")
async def wake_up():
    # agent = Agent()
    # await agent.wake_up()
    return {"message": "Agent is awake"}
