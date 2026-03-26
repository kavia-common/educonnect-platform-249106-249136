from __future__ import annotations

from typing import List, Optional

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from src.api.core.auth import AuthContext, get_auth_context
from src.api.core.db import get_db
from src.api.models.entities import Announcement, Enrollment, User

router = APIRouter(prefix="/api/announcements", tags=["announcements"])


class AnnouncementListItem(BaseModel):
    id: str = Field(..., description="Announcement ID.")
    courseId: Optional[str] = Field(None, description="Course ID.")
    title: str = Field(..., description="Title.")
    body: str = Field(..., description="Body.")
    publishedAt: str = Field(..., description="Published timestamp (ISO).")
    authorName: str = Field(..., description="Author display name.")


@router.get(
    "",
    summary="List announcements",
    description="Students: announcements for enrolled courses. Teachers/admins: all announcements.",
    operation_id="announcements_list",
    response_model=List[AnnouncementListItem],
)
def list_announcements(
    ctx: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    limit: int = Query(default=20, ge=1, le=100),
) -> List[AnnouncementListItem]:
    """List announcements."""
    q = select(Announcement)

    if ctx.user.role == "student" and ctx.student:
        enrolled_course_ids = db.execute(
            select(Enrollment.course_id)
            .where(Enrollment.student_id == ctx.student.id)
            .where(Enrollment.status == "active")
        ).scalars().all()
        if not enrolled_course_ids:
            return []
        q = q.where(Announcement.course_id.in_(enrolled_course_ids))

    rows = db.execute(q.order_by(desc(Announcement.published_at)).limit(limit)).scalars().all()

    author_ids = {a.created_by_user_id for a in rows if a.created_by_user_id is not None}
    authors = {}
    if author_ids:
        for u in db.execute(select(User).where(User.id.in_(author_ids))).scalars().all():
            authors[u.id] = u.full_name

    return [
        AnnouncementListItem(
            id=str(a.id),
            courseId=str(a.course_id) if a.course_id else None,
            title=a.title,
            body=a.body,
            publishedAt=a.published_at.isoformat(),
            authorName=authors.get(a.created_by_user_id, "Staff") if a.created_by_user_id else "Staff",
        )
        for a in rows
    ]
