from typing import Generator

from app.core.database import SessionLocal


def get_db() -> Generator:
    """
    Dependency function to yield a database session.
    Ensures that the database session is closed after the request is finished.
    """
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
