import os
from functools import lru_cache


class Settings:
    """Application settings loaded from environment variables.

    Note: do not hardcode secrets. Configure via the container .env.
    """

    def __init__(self) -> None:
        # CORS
        self.cors_allow_origins = [
            origin.strip()
            for origin in os.getenv("CORS_ALLOW_ORIGINS", "http://localhost:3000").split(",")
            if origin.strip()
        ]

        # Database
        # Preferred single variable
        self.database_url = os.getenv("DATABASE_URL")

        # Fallback to per-container Postgres variables (provided by the DB container).
        # The orchestrator will map these in .env when wiring containers.
        self.postgres_url = os.getenv("POSTGRES_URL")
        self.postgres_user = os.getenv("POSTGRES_USER")
        self.postgres_password = os.getenv("POSTGRES_PASSWORD")
        self.postgres_db = os.getenv("POSTGRES_DB")
        self.postgres_port = os.getenv("POSTGRES_PORT")

        # Auth scaffolding (DEV ONLY)
        # The frontend can send: Authorization: Bearer dev:student1@educonnect.test
        self.dev_auth_enabled = os.getenv("DEV_AUTH_ENABLED", "true").lower() in ("1", "true", "yes")
        self.dev_auth_prefix = os.getenv("DEV_AUTH_PREFIX", "dev:")


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached settings instance."""
    return Settings()
