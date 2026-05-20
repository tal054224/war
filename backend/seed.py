import asyncio
from db import db

async def seed():
    await db.connect()
    
    print("Clearing tables...")
    await db.execute("TRUNCATE TABLE active_orders CASCADE")
    await db.execute("TRUNCATE TABLE intelligence_reports CASCADE")
    await db.execute("TRUNCATE TABLE agent_memories CASCADE")
    await db.execute("TRUNCATE TABLE units CASCADE")
    await db.execute("TRUNCATE TABLE agents CASCADE")
    await db.execute("TRUNCATE TABLE sector_connections CASCADE")
    await db.execute("TRUNCATE TABLE sectors CASCADE")
    await db.execute("TRUNCATE TABLE factions CASCADE")
    
    print("Inserting mock data...")
    # Factions
    await db.execute("INSERT INTO factions (faction_id, name, ideology) VALUES ('F1', 'Blue Team', 'Democracy')")
    await db.execute("INSERT INTO factions (faction_id, name, ideology) VALUES ('F2', 'Red Team', 'Autocracy')")
    
    # Sectors
    await db.execute("INSERT INTO sectors (sector_id, name, terrain_type, controlling_faction_id) VALUES ('S1', 'Alpha Base', 'plains', 'F1')")
    await db.execute("INSERT INTO sectors (sector_id, name, terrain_type, controlling_faction_id) VALUES ('S2', 'Bravo Base', 'urban', 'F2')")
    await db.execute("INSERT INTO sector_connections (sector_a_id, sector_b_id, travel_time_ticks) VALUES ('S1', 'S2', 2)")
    
    # Agents
    await db.execute("""
        INSERT INTO agents (agent_id, name, role, faction_id, system_prompt, clearance_level)
        VALUES ('A1', 'General Smith', 'general', 'F1', 'You are a cautious general trying to protect Alpha Base.', 5)
    """)
    
    # Units
    await db.execute("""
        INSERT INTO units (unit_id, name, faction_id, current_sector_id, commander_agent_id, unit_type)
        VALUES ('U1', '1st Infantry', 'F1', 'S1', 'A1', 'infantry')
    """)
    
    # Initial intel
    await db.execute("""
        INSERT INTO intelligence_reports (tick_published, classification_level, faction_id, topic, content)
        VALUES (0, 1, 'F1', 'scout_report', 'Enemy forces spotted amassing near Bravo Base.')
    """)
    
    # Set tick to 1
    await db.execute("UPDATE global_state SET current_tick = 1 WHERE id = 1")
    
    print("Seed complete!")
    await db.close()

if __name__ == "__main__":
    asyncio.run(seed())
