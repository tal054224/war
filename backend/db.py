import os
import asyncpg
from pgvector.asyncpg import register_vector
from dotenv import load_dotenv

load_dotenv()

DATABASE_URL = os.getenv(
    "DATABASE_URL", 
    "postgres://user:password@localhost:5432/warsim"
)

class Database:
    def __init__(self):
        self.pool = None

    async def connect(self):
        # Create the connection pool
        self.pool = await asyncpg.create_pool(DATABASE_URL)
        
        # We need to register pgvector for the connections in the pool
        # First, register on one connection to ensure it's available
        async with self.pool.acquire() as conn:
            await register_vector(conn)
        
        # To make sure all new connections in the pool get pgvector, 
        # we can pass an init hook when creating the pool.
        async def init_connection(conn):
            await register_vector(conn)
            
        await self.pool.close()
        self.pool = await asyncpg.create_pool(DATABASE_URL, init=init_connection)
        print("Connected to PostgreSQL and registered pgvector.")

    async def close(self):
        if self.pool:
            await self.pool.close()
            print("Database connection closed.")

    async def execute(self, query: str, *args):
        async with self.pool.acquire() as conn:
            return await conn.execute(query, *args)

    async def fetch(self, query: str, *args):
        async with self.pool.acquire() as conn:
            return await conn.fetch(query, *args)

    async def fetchrow(self, query: str, *args):
        async with self.pool.acquire() as conn:
            return await conn.fetchrow(query, *args)

db = Database()
