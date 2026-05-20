import asyncio
from db import db

class WorldEngine:
    """
    The Orchestrator that resolves actions and advances the global tick.
    """
    def __init__(self):
        pass

    async def get_current_tick(self) -> int:
        row = await db.fetchrow("SELECT current_tick FROM global_state WHERE id = 1")
        return row['current_tick'] if row else 1

    async def advance_tick(self):
        tick = await self.get_current_tick()
        new_tick = tick + 1
        await db.execute("UPDATE global_state SET current_tick = $1 WHERE id = 1", new_tick)
        print(f"--- Advanced to Tick {new_tick} ---")
        return new_tick

    async def resolve_orders(self, tick: int):
        """
        Decrements ticks_remaining for active_orders.
        Resolves them if ticks_remaining reaches 0.
        """
        # Decrease remaining time
        await db.execute("""
            UPDATE active_orders 
            SET ticks_remaining = ticks_remaining - 1 
            WHERE status = 'pending' AND ticks_remaining > 0
        """)

        # Fetch orders ready to resolve
        ready_orders = await db.fetch("""
            SELECT * FROM active_orders 
            WHERE status = 'pending' AND ticks_remaining <= 0
        """)

        for order in ready_orders:
            # Handle specific action_types (move, attack, etc.)
            if order['action_type'] == 'move':
                await db.execute("""
                    UPDATE units SET current_sector_id = $1, status = 'idle'
                    WHERE unit_id = $2
                """, order['target_sector_id'], order['unit_id'])
                
                # Publish an intelligence report about the movement
                await db.execute("""
                    INSERT INTO intelligence_reports (tick_published, classification_level, topic, content)
                    VALUES ($1, 1, 'movement', $2)
                """, tick, f"Unit {order['unit_id']} moved to sector {order['target_sector_id']}")
                
            await db.execute("""
                UPDATE active_orders SET status = 'resolved' WHERE order_id = $1
            """, order['order_id'])
            print(f"Resolved order {order['order_id']} for unit {order['unit_id']}")

    async def run_night_phase(self):
        """
        The night phase where the engine resolves pending physical actions.
        """
        tick = await self.get_current_tick()
        print(f"Running Night Phase for Tick {tick}")
        await self.resolve_orders(tick)
        await self.advance_tick()
