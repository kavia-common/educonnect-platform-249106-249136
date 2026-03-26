from __future__ import annotations

import uuid

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from src.api.core.auth import AuthContext
from src.api.models.entities import Course


# PUBLIC_INTERFACE
def require_teacher_or_admin(ctx: AuthContext) -> None:
    """Require the authenticated user to be a teacher or admin.

    Args:
        ctx: Auth context resolved from the Authorization header.

    Raises:
        HTTPException: 403 if user is not teacher/admin.
    """
    if ctx.user.role not in ("teacher", "admin"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Teacher/admin role required",
        )


# PUBLIC_INTERFACE
def assert_can_manage_course(db: Session, ctx: AuthContext, course_id: uuid.UUID) -> Course:
    """Assert that ctx.user can manage the given course and return the course.

    Rules:
    - Admin can manage any course.
    - Teacher can manage only courses where course.teacher_user_id == ctx.user.id.

    Args:
        db: SQLAlchemy session.
        ctx: Auth context.
        course_id: Target course id.

    Returns:
        The loaded Course row.

    Raises:
        HTTPException: 404 if course doesn't exist, 403 if not allowed.
    """
    course = db.execute(select(Course).where(Course.id == course_id)).scalar_one_or_none()
    if not course:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Course not found")

    if ctx.user.role == "admin":
        return course

    if ctx.user.role == "teacher":
        if course.teacher_user_id != ctx.user.id:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not allowed to manage this course")
        return course

    raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Teacher/admin role required")
