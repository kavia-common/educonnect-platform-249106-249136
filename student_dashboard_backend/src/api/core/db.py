from __future__ import annotations

from typing import Generator, Optional
from urllib.parse import quote, urlparse

from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from src.api.core.config import get_settings

_ENGINE: Optional[Engine] = None
_SessionLocal: Optional[sessionmaker] = None


def _sanitize_host(value: str) -> str:
    """Normalize host strings that may include http(s):// prefixes."""
    parsed = urlparse(value)
    if parsed.scheme in ("http", "https"):
        # e.g. POSTGRES_URL="http://postgres" -> host is "postgres"
        return parsed.hostname or value
    return value


def _build_database_url() -> str:
    """Build a SQLAlchemy DB URL from environment variables.

    Precedence:
    1) DATABASE_URL (recommended). Supports:
       - postgresql://...
       - postgresql+psycopg://...
    2) POSTGRES_* variables (POSTGRES_URL/USER/PASSWORD/DB/PORT)

    Note:
    - The Postgres container may provide POSTGRES_URL as either:
        * a hostname/IP (e.g. "postgres", "127.0.0.1")
        * a full DSN (e.g. "postgresql://user:pass@host:5432/db")
        * a URL-ish value with http(s) prefix (normalize to hostname)
    """
    settings = get_settings()

    if settings.database_url:
        return settings.database_url

    if settings.postgres_url and (
        settings.postgres_url.startswith("postgresql://") or settings.postgres_url.startswith("postgresql+psycopg://")
    ):
        return settings.postgres_url

    host = _sanitize_host(settings.postgres_url or "localhost")
    user = settings.postgres_user or "postgres"
    password = settings.postgres_password or ""
    db = settings.postgres_db or "postgres"
    port = settings.postgres_port or "5432"

    # URL-encode credentials to avoid breaking URLs for special characters.
    user_enc = quote(user, safe="")
    password_enc = quote(password, safe="")

    # SQLAlchemy/psycopg driver syntax
    return f"postgresql+psycopg://{user_enc}:{password_enc}@{host}:{port}/{db}"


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
