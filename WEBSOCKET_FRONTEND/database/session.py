"""
SQLAlchemy session factory and engine configuration.

Manages the PostgreSQL connection pool and provides a dependency-injectable
session generator for FastAPI endpoints and standalone scripts.

Environment Variables:
    DATABASE_URL: PostgreSQL connection string
        Default: postgresql://postgres:postgres@localhost:5432/lecture_extractor
"""

import os
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, Session

DATABASE_URL = os.environ.get(
    "DATABASE_URL",
    "postgresql://postgres:postgres@localhost:5432/lecture_extractor",
)

engine = create_engine(
    DATABASE_URL,
    pool_size=10,
    max_overflow=20,
    pool_pre_ping=True,          # Test connections before checkout (auto-reconnect)
    pool_recycle=1800,           # Recycle connections every 30 minutes
    echo=False,                  # Set True for SQL debug logging
)

SessionLocal = sessionmaker(
    autocommit=False,
    autoflush=False,
    bind=engine,
)


def get_db() -> Session:
    """
    FastAPI dependency that yields a database session.

    Usage in endpoints:
        @router.get("/example")
        def example(db: Session = Depends(get_db)):
            ...
    """
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
