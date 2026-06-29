import os
from typing import Generator
from dotenv import load_dotenv
from sqlalchemy import create_engine
from sqlalchemy.orm import declarative_base, sessionmaker, Session
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker, AsyncSession

# Load environment variables from .env file
load_dotenv()

# Load database URL from environment variable, default to a local SQLite database
DATABASE_URL: str = os.getenv("DATABASE_URL", "sqlite:///./sql_app.db")

# --- Sync Engine (used for init scripts: schema.sql, seed.sql) ---
sync_connect_args = {}
if DATABASE_URL.startswith("sqlite"):
    sync_connect_args = {"check_same_thread": False}

engine = create_engine(DATABASE_URL, connect_args=sync_connect_args)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

# --- Async Engine (used by orchestrator, memory service, runtime) ---
# Convert postgresql:// to postgresql+asyncpg://
ASYNC_DATABASE_URL = DATABASE_URL
if DATABASE_URL.startswith("postgresql://"):
    ASYNC_DATABASE_URL = DATABASE_URL.replace("postgresql://", "postgresql+asyncpg://", 1)
elif DATABASE_URL.startswith("postgres://"):
    ASYNC_DATABASE_URL = DATABASE_URL.replace("postgres://", "postgresql+asyncpg://", 1)

async_engine = create_async_engine(ASYNC_DATABASE_URL)
AsyncSessionLocal = async_sessionmaker(
    async_engine, class_=AsyncSession, expire_on_commit=False
)

# Declarative base for mapping tables to classes
Base = declarative_base()


# Sync dependency for FastAPI path operations (backwards compat)
def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


# Async dependency for FastAPI path operations
async def get_async_db():
    async with AsyncSessionLocal() as session:
        yield session
