import asyncio
from db import db
from engine import WorldEngine
from agent_loop import AgentCognitiveLoop

async def main():
    print("Initializing War Simulation...")
    await db.connect()
    
    engine = WorldEngine()
    agent_loop = AgentCognitiveLoop()
    
    # Run a small simulation loop for 3 ticks
    for _ in range(3):
        tick = await engine.get_current_tick()
        print(f"\n==============================")
        print(f"=== STARTING TICK {tick} ===")
        print(f"==============================\n")
        
        # 1. Morning Phase: Agents read intel, reflect, plan
        await agent_loop.run_morning_phase(tick)
        
        # 2. Night Phase: Engine resolves physical orders
        await engine.run_night_phase()
        
        await asyncio.sleep(1) # Pause for readability

    await db.close()

if __name__ == "__main__":
    asyncio.run(main())
