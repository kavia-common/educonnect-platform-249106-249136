from __future__ import annotations

import uuid
from datetime import datetime
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from src.api.core.auth import AuthContext, get_auth_context
from src.api.core.db import get_db
from src.api.core.rbac import assert_can_manage_course, require_teacher_or_admin
from src.api.models.entities import Course, Enrollment, User

router = APIRouter(prefix="/api/courses", tags=["courses"])


class CourseListItem(BaseModel):
    id: str = Field(..., description="Course ID.")
    code: str = Field(..., description="Course code.")
    title: str = Field(..., description="Course title.")
    instructorName: str = Field(..., description="Instructor display name.")


class CourseDetail(BaseModel):
    id: str = Field(..., description="Course ID.")
    code: str = Field(..., description="Course code (unique).")
    title: str = Field(..., description="Course title.")
    description: Optional[str] = Field(None, description="Course description.")
    teacherUserId: Optional[str] = Field(None, description="Teacher user id who owns the course (nullable).")
    instructorName: str = Field(..., description="Instructor display name.")
    startDate: Optional[str] = Field(None, description="Start date/time (ISO).")
    endDate: Optional[str] = Field(None, description="End date/time (ISO).")


class CourseCreateRequest(BaseModel):
    code: str = Field(..., min_length=1, max_length=32, description="Course code (unique).")
    title: str = Field(..., min_length=1, max_length=200, description="Course title.")
    description: Optional[str] = Field(None, description="Course description.")
    teacherUserId: Optional[str] = Field(
        None,
        description="Teacher user id. Admin can set any teacher. Teachers cannot set this and will be auto-assigned.",
    )
    startDate: Optional[str] = Field(None, description="Start date/time (ISO).")
    endDate: Optional[str] = Field(None, description="End date/time (ISO).")


class CourseUpdateRequest(BaseModel):
    code: Optional[str] = Field(None, min_length=1, max_length=32, description="Course code (unique).")
    title: Optional[str] = Field(None, min_length=1, max_length=200, description="Course title.")
    description: Optional[str] = Field(None, description="Course description.")
    teacherUserId: Optional[str] = Field(
        None,
        description="Teacher user id. Admin can change ownership; teachers cannot change ownership.",
    )
    startDate: Optional[str] = Field(None, description="Start date/time (ISO).")
    endDate: Optional[str] = Field(None, description="End date/time (ISO).")


def _parse_iso_datetime(value: Optional[str]) -> Optional[datetime]:
    if not value:
        return None
    try:
        # Accept both date-time and date strings; datetime.fromisoformat handles many ISO forms.
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except Exception as e:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=f"Invalid datetime: {value}") from e


def _resolve_teacher_name(db: Session, teacher_user_id: Optional[uuid.UUID]) -> str:
    if not teacher_user_id:
        return "TBA"
    u = db.execute(select(User).where(User.id == teacher_user_id)).scalar_one_or_none()
    return u.full_name if u else "TBA"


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


@router.get(
    "/{course_id}",
    summary="Get course detail",
    description="Teachers/admins can view any course. Students can view only enrolled courses.",
    operation_id="courses_get",
    response_model=CourseDetail,
)
def get_course(
    course_id: str,
    ctx: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> CourseDetail:
    """Get a course detail view."""
    try:
        cid = uuid.UUID(course_id)
    except Exception as e:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Invalid course_id") from e

    course = db.execute(select(Course).where(Course.id == cid)).scalar_one_or_none()
    if not course:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Course not found")

    if ctx.user.role == "student" and ctx.student:
        is_enrolled = (
            db.execute(
                select(Enrollment)
                .where(Enrollment.course_id == cid)
                .where(Enrollment.student_id == ctx.student.id)
                .where(Enrollment.status == "active")
            ).scalar_one_or_none()
            is not None
        )
        if not is_enrolled:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not enrolled in this course")

    instructor = _resolve_teacher_name(db, course.teacher_user_id)
    return CourseDetail(
        id=str(course.id),
        code=course.code,
        title=course.title,
        description=course.description,
        teacherUserId=str(course.teacher_user_id) if course.teacher_user_id else None,
        instructorName=instructor,
        startDate=course.start_date.isoformat() if course.start_date else None,
        endDate=course.end_date.isoformat() if course.end_date else None,
    )


@router.post(
    "",
    summary="Create course (teacher/admin)",
    description="Teacher/admin only. Teachers create courses owned by themselves; admins may assign any teacherUserId.",
    operation_id="courses_create",
    response_model=CourseDetail,
    status_code=status.HTTP_201_CREATED,
)
def create_course(
    payload: CourseCreateRequest,
    ctx: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> CourseDetail:
    """Create a course."""
    require_teacher_or_admin(ctx)

    teacher_user_id: Optional[uuid.UUID] = None
    if ctx.user.role == "admin":
        teacher_user_id = uuid.UUID(payload.teacherUserId) if payload.teacherUserId else None
    else:
        # teacher
        teacher_user_id = ctx.user.id

    # Ensure code unique
    existing = db.execute(select(Course).where(Course.code == payload.code)).scalar_one_or_none()
    if existing:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Course code already exists")

    course = Course(
        id=uuid.uuid4(),
        code=payload.code.strip(),
        title=payload.title.strip(),
        description=payload.description,
        teacher_user_id=teacher_user_id,
        start_date=_parse_iso_datetime(payload.startDate),
        end_date=_parse_iso_datetime(payload.endDate),
        created_at=datetime.utcnow(),
    )
    db.add(course)
    db.commit()
    db.refresh(course)

    instructor = _resolve_teacher_name(db, course.teacher_user_id)
    return CourseDetail(
        id=str(course.id),
        code=course.code,
        title=course.title,
        description=course.description,
        teacherUserId=str(course.teacher_user_id) if course.teacher_user_id else None,
        instructorName=instructor,
        startDate=course.start_date.isoformat() if course.start_date else None,
        endDate=course.end_date.isoformat() if course.end_date else None,
    )


@router.patch(
    "/{course_id}",
    summary="Update course (teacher/admin)",
    description="Teacher/admin only. Teachers can update only their own courses. Admins can update any course.",
    operation_id="courses_update",
    response_model=CourseDetail,
)
def update_course(
    course_id: str,
    payload: CourseUpdateRequest,
    ctx: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> CourseDetail:
    """Update a course."""
    require_teacher_or_admin(ctx)
    try:
        cid = uuid.UUID(course_id)
    except Exception as e:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Invalid course_id") from e

    course = assert_can_manage_course(db, ctx, cid)

    if payload.code is not None:
        new_code = payload.code.strip()
        if new_code != course.code:
            existing = db.execute(select(Course).where(Course.code == new_code)).scalar_one_or_none()
            if existing:
                raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Course code already exists")
            course.code = new_code

    if payload.title is not None:
        course.title = payload.title.strip()

    if payload.description is not None:
        course.description = payload.description

    if payload.teacherUserId is not None:
        if ctx.user.role != "admin":
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Only admin can change course owner")
        course.teacher_user_id = uuid.UUID(payload.teacherUserId) if payload.teacherUserId else None

    if payload.startDate is not None:
        course.start_date = _parse_iso_datetime(payload.startDate)

    if payload.endDate is not None:
        course.end_date = _parse_iso_datetime(payload.endDate)

    db.add(course)
    db.commit()
    db.refresh(course)

    instructor = _resolve_teacher_name(db, course.teacher_user_id)
    return CourseDetail(
        id=str(course.id),
        code=course.code,
        title=course.title,
        description=course.description,
        teacherUserId=str(course.teacher_user_id) if course.teacher_user_id else None,
        instructorName=instructor,
        startDate=course.start_date.isoformat() if course.start_date else None,
        endDate=course.end_date.isoformat() if course.end_date else None,
    )


@router.delete(
    "/{course_id}",
    summary="Delete course (teacher/admin)",
    description="Teacher/admin only. Teachers can delete only their own courses. Admins can delete any course.",
    operation_id="courses_delete",
    status_code=status.HTTP_204_NO_CONTENT,
)
def delete_course(
    course_id: str,
    ctx: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> None:
    """Delete a course.

    Note: This performs a hard delete. In production, consider soft deletes and cascading rules.
    """
    require_teacher_or_admin(ctx)
    try:
        cid = uuid.UUID(course_id)
    except Exception as e:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Invalid course_id") from e

    course = assert_can_manage_course(db, ctx, cid)
    db.delete(course)
    db.commit()
    return None
