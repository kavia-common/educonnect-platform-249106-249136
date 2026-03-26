from __future__ import annotations

from typing import Generator, Optional

from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from src.api.core.config import get_settings

_ENGINE: Optional[Engine] = None
_SessionLocal: Optional[sessionmaker] = None


def _build_database_url() -> str:
    """Build a SQLAlchemy DB URL from environment variables.

    Precedence:
    1) DATABASE_URL (recommended)
    2) POSTGRES_URL style variables (host/url + user/pass/db/port)
    """
    settings = get_settings()

    if settings.database_url:
        return settings.database_url

    # POSTGRES_URL can be either:
    # - "localhost" / "127.0.0.1"
    # - "postgresql://user:pass@host:port/db"
    # If it's already a full URL, use it directly.
    if settings.postgres_url and settings.postgres_url.startswith("postgresql://"):
        return settings.postgres_url

    host = settings.postgres_url or "localhost"
    user = settings.postgres_user or "postgres"
    password = settings.postgres_password or ""
    db = settings.postgres_db or "postgres"
    port = settings.postgres_port or "5432"

    # SQLAlchemy/psycopg driver syntax
    return f"postgresql+psycopg://{user}:{password}@{host}:{port}/{db}"


def get_engine() -> Engine:
    """Return a singleton SQLAlchemy engine."""
    global _ENGINE, _SessionLocal

    if _ENGINE is None:
        db_url = _build_database_url()
        _ENGINE = create_engine(
            db_url,
            pool_pre_ping=True,
        )
        _SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=_ENGINE)

    return _ENGINE


# PUBLIC_INTERFACE
def get_db() -> Generator[Session, None, None]:
    """FastAPI dependency that yields a SQLAlchemy session."""
    if _SessionLocal is None:
        get_engine()
    assert _SessionLocal is not None
    db = _SessionLocal()
    try:
        yield db
    finally:
        db.close()
