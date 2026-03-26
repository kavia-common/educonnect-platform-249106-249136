from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from fastapi import Depends, Header, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from src.api.core.config import get_settings
from src.api.core.db import get_db
from src.api.models.entities import Student, User


@dataclass(frozen=True)
class AuthContext:
    """Resolved authenticated context."""
    user: User
    student: Optional[Student]


def _parse_dev_bearer_token(authorization: str) -> Optional[str]:
    """Parse DEV token format: 'Bearer dev:<email>' and return email."""
    settings = get_settings()
    if not settings.dev_auth_enabled:
        return None

    if not authorization:
        return None

    parts = authorization.split(" ", 1)
    if len(parts) != 2 or parts[0].lower() != "bearer":
        return None

    token = parts[1].strip()
    if not token.startswith(settings.dev_auth_prefix):
        return None

    email = token[len(settings.dev_auth_prefix):].strip()
    return email or None


# PUBLIC_INTERFACE
def get_auth_context(
    db: Session = Depends(get_db),
    authorization: Optional[str] = Header(default=None, description="Authorization header. DEV format: Bearer dev:<email>"),
) -> AuthContext:
    """Resolve the authenticated user.

    This is *scaffolding* intended for development and integration testing:
    - If DEV_AUTH_ENABLED=true, the backend accepts:
        Authorization: Bearer dev:student1@educonnect.test

    Production-ready auth (JWT/cookies) can replace this later without changing endpoint shapes.
    """
    email = _parse_dev_bearer_token(authorization or "")
    if not email:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Not authenticated. Provide Authorization: Bearer dev:<email> (DEV) or implement real auth.",
        )

    user = db.execute(select(User).where(User.email == email)).scalar_one_or_none()
    if not user:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Unknown user")

    student = None
    if user.role == "student":
        student = db.execute(select(Student).where(Student.user_id == user.id)).scalar_one_or_none()

    return AuthContext(user=user, student=student)
