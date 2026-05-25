import os
from typing import Generator
from dotenv import load_dotenv
from sqlalchemy import create_engine
from sqlalchemy.orm import declarative_base, sessionmaker, Session

# Load environment variables from .env file
load_dotenv()

# Load database URL from environment variable, default to a local SQLite database
DATABASE_URL: str = os.getenv("DATABASE_URL", "sqlite:///./sql_app.db")

# For SQLite, allow access from multiple threads (common in FastAPI concurrency model)
connect_args = {}
if DATABASE_URL.startswith("sqlite"):
    connect_args = {"check_same_thread": False}

# Create SQLAlchemy engine
engine = create_engine(DATABASE_URL, connect_args=connect_args)

# Create configured Session class
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

# Declarative base for mapping tables to classes
Base = declarative_base()

# Dependency to retrieve the database session in FastAPI path operations
def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
