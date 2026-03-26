from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from src.api.core.auth import AuthContext, get_auth_context
from src.api.core.db import get_db
from src.api.models.entities import User

router = APIRouter(prefix="/api/auth", tags=["auth"])


class LoginRequest(BaseModel):
    email: EmailStr = Field(..., description="User email.")
    password: str = Field(..., description="User password (ignored in DEV scaffolding).")


class LoginResponse(BaseModel):
    token: str = Field(..., description="DEV bearer token. Use as: Authorization: Bearer <token>")
    userEmail: str = Field(..., description="Logged-in user email.")
    role: str = Field(..., description="Logged-in user role.")


class MeResponse(BaseModel):
    email: str = Field(..., description="Current user email.")
    fullName: str = Field(..., description="Current user full name.")
    role: str = Field(..., description="Current user role.")


@router.post(
    "/login",
    summary="Login (DEV scaffolding)",
    description="DEV-only login. Validates email exists and returns a dev token 'dev:<email>'.",
    operation_id="auth_login",
    response_model=LoginResponse,
)
def login(payload: LoginRequest, db: Session = Depends(get_db)) -> LoginResponse:
    """Login endpoint (DEV scaffolding).

    In production this should validate password, issue JWT/cookie, etc.
    """
    user: Optional[User] = db.execute(select(User).where(User.email == str(payload.email))).scalar_one_or_none()
    if not user:
        # Intentionally non-specific for future parity with real auth
        return LoginResponse(token="dev:unknown", userEmail=str(payload.email), role="unknown")

    return LoginResponse(token=f"dev:{user.email}", userEmail=user.email, role=user.role)


@router.post(
    "/logout",
    summary="Logout (no-op scaffolding)",
    description="No-op logout for DEV token mode.",
    operation_id="auth_logout",
)
def logout() -> dict:
    """Logout endpoint (no-op for dev tokens)."""
    return {"ok": True}


@router.get(
    "/me",
    summary="Get current user",
    description="Returns the currently authenticated user (DEV bearer token).",
    operation_id="auth_me",
    response_model=MeResponse,
)
def me(ctx: AuthContext = Depends(get_auth_context)) -> MeResponse:
    """Return current user."""
    return MeResponse(email=ctx.user.email, fullName=ctx.user.full_name, role=ctx.user.role)
