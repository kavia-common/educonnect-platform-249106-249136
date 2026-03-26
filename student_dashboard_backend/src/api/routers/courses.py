from __future__ import annotations

from typing import List

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from src.api.core.auth import AuthContext, get_auth_context
from src.api.core.db import get_db
from src.api.models.entities import Course, Enrollment, User

router = APIRouter(prefix="/api/courses", tags=["courses"])


class CourseListItem(BaseModel):
    id: str = Field(..., description="Course ID.")
    code: str = Field(..., description="Course code.")
    title: str = Field(..., description="Course title.")
    instructorName: str = Field(..., description="Instructor display name.")


@router.get(
    "",
    summary="List courses for current user",
    description="Students: returns enrolled courses. Teachers/admins: returns all courses.",
    operation_id="courses_list",
    response_model=List[CourseListItem],
)
def list_courses(ctx: AuthContext = Depends(get_auth_context), db: Session = Depends(get_db)) -> List[CourseListItem]:
    """List courses depending on role."""
    if ctx.user.role == "student" and ctx.student:
        rows = db.execute(
            select(Course)
            .join(Enrollment, Enrollment.course_id == Course.id)
            .where(Enrollment.student_id == ctx.student.id)
            .where(Enrollment.status == "active")
            .order_by(Course.code.asc())
        ).scalars().all()
    else:
        rows = db.execute(select(Course).order_by(Course.code.asc())).scalars().all()

    teacher_ids = {c.teacher_user_id for c in rows if c.teacher_user_id is not None}
    teachers = {}
    if teacher_ids:
        for u in db.execute(select(User).where(User.id.in_(teacher_ids))).scalars().all():
            teachers[u.id] = u.full_name

    return [
        CourseListItem(
            id=str(c.id),
            code=c.code,
            title=c.title,
            instructorName=teachers.get(c.teacher_user_id, "TBA") if c.teacher_user_id else "TBA",
        )
        for c in rows
    ]
