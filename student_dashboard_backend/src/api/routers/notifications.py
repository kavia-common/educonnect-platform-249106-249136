from __future__ import annotations

from typing import List, Optional

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from src.api.core.auth import AuthContext, get_auth_context
from src.api.core.db import get_db
from src.api.models.entities import Notification

router = APIRouter(prefix="/api/notifications", tags=["notifications"])


class NotificationItem(BaseModel):
    id: str = Field(..., description="Notification ID.")
    type: str = Field(..., description="Notification type.")
    title: str = Field(..., description="Title.")
    body: Optional[str] = Field(None, description="Body.")
    isRead: bool = Field(..., description="Whether the notification is read.")
    createdAt: str = Field(..., description="Created timestamp (ISO).")


@router.get(
    "",
    summary="List notifications for current user",
    description="Returns notifications for the current user (DEV bearer token).",
    operation_id="notifications_list",
    response_model=List[NotificationItem],
)
def list_notifications(
    ctx: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    limit: int = Query(default=20, ge=1, le=100),
) -> List[NotificationItem]:
    """List current user's notifications."""
    rows = db.execute(
        select(Notification)
        .where(Notification.user_id == ctx.user.id)
        .order_by(desc(Notification.created_at))
        .limit(limit)
    ).scalars().all()

    return [
        NotificationItem(
            id=str(n.id),
            type=n.type,
            title=n.title,
            body=n.body,
            isRead=bool(n.is_read),
            createdAt=n.created_at.isoformat(),
        )
        for n in rows
    ]
