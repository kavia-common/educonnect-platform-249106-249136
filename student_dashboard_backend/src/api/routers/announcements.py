from __future__ import annotations

import uuid
from datetime import datetime
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from src.api.core.auth import AuthContext, get_auth_context
from src.api.core.db import get_db
from src.api.core.rbac import assert_can_manage_course, require_teacher_or_admin
from src.api.models.entities import Announcement, Enrollment, User

router = APIRouter(prefix="/api/announcements", tags=["announcements"])


class AnnouncementListItem(BaseModel):
    id: str = Field(..., description="Announcement ID.")
    courseId: Optional[str] = Field(None, description="Course ID.")
    title: str = Field(..., description="Title.")
    body: str = Field(..., description="Body.")
    publishedAt: str = Field(..., description="Published timestamp (ISO).")
    authorName: str = Field(..., description="Author display name.")


class AnnouncementDetail(BaseModel):
    id: str = Field(..., description="Announcement ID.")
    courseId: Optional[str] = Field(None, description="Course ID (nullable).")
    title: str = Field(..., description="Title.")
    body: str = Field(..., description="Body.")
    publishedAt: str = Field(..., description="Published timestamp (ISO).")
    createdByUserId: Optional[str] = Field(None, description="Creator user id (nullable).")
    authorName: str = Field(..., description="Author display name.")


class AnnouncementCreateRequest(BaseModel):
    courseId: Optional[str] = Field(
        None,
        description="Course ID. Teachers must provide a course they manage; admins may omit for global announcements (nullable).",
    )
    title: str = Field(..., min_length=1, max_length=200, description="Announcement title.")
    body: str = Field(..., min_length=1, description="Announcement body.")
    publishedAt: Optional[str] = Field(None, description="Publish timestamp (ISO). If omitted, uses now.")


class AnnouncementUpdateRequest(BaseModel):
    title: Optional[str] = Field(None, min_length=1, max_length=200, description="Announcement title.")
    body: Optional[str] = Field(None, min_length=1, description="Announcement body.")
    publishedAt: Optional[str] = Field(None, description="Publish timestamp (ISO).")


def _parse_iso_datetime(value: Optional[str]) -> Optional[datetime]:
    if value is None or value == "":
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except Exception as e:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=f"Invalid datetime: {value}") from e


def _resolve_author_name(db: Session, created_by_user_id: Optional[uuid.UUID]) -> str:
    if not created_by_user_id:
        return "Staff"
    u = db.execute(select(User).where(User.id == created_by_user_id)).scalar_one_or_none()
    return u.full_name if u else "Staff"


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


@router.get(
    "/{announcement_id}",
    summary="Get announcement detail",
    description="Teachers/admins can view any announcement. Students can view only for enrolled courses.",
    operation_id="announcements_get",
    response_model=AnnouncementDetail,
)
def get_announcement(
    announcement_id: str,
    ctx: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> AnnouncementDetail:
    """Get an announcement."""
    try:
        ann_id = uuid.UUID(announcement_id)
    except Exception as e:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Invalid announcement_id") from e

    a = db.execute(select(Announcement).where(Announcement.id == ann_id)).scalar_one_or_none()
    if not a:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Announcement not found")

    if ctx.user.role == "student" and ctx.student:
        if a.course_id is None:
            # Currently treat global announcements as visible to all students; keep consistent with future.
            pass
        else:
            is_enrolled = (
                db.execute(
                    select(Enrollment)
                    .where(Enrollment.course_id == a.course_id)
                    .where(Enrollment.student_id == ctx.student.id)
                    .where(Enrollment.status == "active")
                ).scalar_one_or_none()
                is not None
            )
            if not is_enrolled:
                raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not enrolled in this course")

    author = _resolve_author_name(db, a.created_by_user_id)
    return AnnouncementDetail(
        id=str(a.id),
        courseId=str(a.course_id) if a.course_id else None,
        title=a.title,
        body=a.body,
        publishedAt=a.published_at.isoformat(),
        createdByUserId=str(a.created_by_user_id) if a.created_by_user_id else None,
        authorName=author,
    )


@router.post(
    "",
    summary="Create announcement (teacher/admin)",
    description="Teacher/admin only. Teachers must post to a course they manage. Admins may also post global announcements.",
    operation_id="announcements_create",
    response_model=AnnouncementDetail,
    status_code=status.HTTP_201_CREATED,
)
def create_announcement(
    payload: AnnouncementCreateRequest,
    ctx: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> AnnouncementDetail:
    """Create announcement."""
    require_teacher_or_admin(ctx)

    course_id: Optional[uuid.UUID] = None
    if payload.courseId:
        try:
            course_id = uuid.UUID(payload.courseId)
        except Exception as e:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Invalid courseId") from e

    if ctx.user.role == "teacher":
        if not course_id:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Teachers must provide courseId")
        assert_can_manage_course(db, ctx, course_id)
    else:
        # admin
        if course_id:
            assert_can_manage_course(db, ctx, course_id)

    published_at = _parse_iso_datetime(payload.publishedAt) or datetime.utcnow()

    ann = Announcement(
        id=uuid.uuid4(),
        course_id=course_id,
        title=payload.title.strip(),
        body=payload.body,
        published_at=published_at,
        created_by_user_id=ctx.user.id,
    )
    db.add(ann)
    db.commit()
    db.refresh(ann)

    author = _resolve_author_name(db, ann.created_by_user_id)
    return AnnouncementDetail(
        id=str(ann.id),
        courseId=str(ann.course_id) if ann.course_id else None,
        title=ann.title,
        body=ann.body,
        publishedAt=ann.published_at.isoformat(),
        createdByUserId=str(ann.created_by_user_id) if ann.created_by_user_id else None,
        authorName=author,
    )


@router.patch(
    "/{announcement_id}",
    summary="Update announcement (teacher/admin)",
    description="Teacher/admin only. Teachers can update announcements only for courses they manage; admins can update any.",
    operation_id="announcements_update",
    response_model=AnnouncementDetail,
)
def update_announcement(
    announcement_id: str,
    payload: AnnouncementUpdateRequest,
    ctx: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> AnnouncementDetail:
    """Update announcement."""
    require_teacher_or_admin(ctx)
    try:
        ann_id = uuid.UUID(announcement_id)
    except Exception as e:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Invalid announcement_id") from e

    ann = db.execute(select(Announcement).where(Announcement.id == ann_id)).scalar_one_or_none()
    if not ann:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Announcement not found")

    # If announcement is tied to a course, enforce course management permission for teachers.
    if ann.course_id is not None:
        assert_can_manage_course(db, ctx, ann.course_id)
    else:
        # Global announcement: teachers cannot modify.
        if ctx.user.role != "admin":
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Only admin can modify global announcements")

    if payload.title is not None:
        ann.title = payload.title.strip()
    if payload.body is not None:
        ann.body = payload.body
    if payload.publishedAt is not None:
        ann.published_at = _parse_iso_datetime(payload.publishedAt) or ann.published_at

    db.add(ann)
    db.commit()
    db.refresh(ann)

    author = _resolve_author_name(db, ann.created_by_user_id)
    return AnnouncementDetail(
        id=str(ann.id),
        courseId=str(ann.course_id) if ann.course_id else None,
        title=ann.title,
        body=ann.body,
        publishedAt=ann.published_at.isoformat(),
        createdByUserId=str(ann.created_by_user_id) if ann.created_by_user_id else None,
        authorName=author,
    )


@router.delete(
    "/{announcement_id}",
    summary="Delete announcement (teacher/admin)",
    description="Teacher/admin only. Teachers can delete announcements only for courses they manage; admins can delete any.",
    operation_id="announcements_delete",
    status_code=status.HTTP_204_NO_CONTENT,
)
def delete_announcement(
    announcement_id: str,
    ctx: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> None:
    """Delete announcement."""
    require_teacher_or_admin(ctx)
    try:
        ann_id = uuid.UUID(announcement_id)
    except Exception as e:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Invalid announcement_id") from e

    ann = db.execute(select(Announcement).where(Announcement.id == ann_id)).scalar_one_or_none()
    if not ann:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Announcement not found")

    if ann.course_id is not None:
        assert_can_manage_course(db, ctx, ann.course_id)
    else:
        if ctx.user.role != "admin":
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Only admin can delete global announcements")

    db.delete(ann)
    db.commit()
    return None
