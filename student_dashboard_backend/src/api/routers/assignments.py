from __future__ import annotations

import uuid
from datetime import datetime
from typing import List, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from src.api.core.auth import AuthContext, get_auth_context
from src.api.core.db import get_db
from src.api.core.rbac import assert_can_manage_course, require_teacher_or_admin
from src.api.models.entities import Assignment, Enrollment

router = APIRouter(prefix="/api/assignments", tags=["assignments"])


class AssignmentListItem(BaseModel):
    id: str = Field(..., description="Assignment ID.")
    courseId: str = Field(..., description="Course ID.")
    title: str = Field(..., description="Title.")
    dueAt: Optional[str] = Field(None, description="Due date/time (ISO).")


class AssignmentDetail(BaseModel):
    id: str = Field(..., description="Assignment ID.")
    courseId: str = Field(..., description="Course ID.")
    title: str = Field(..., description="Title.")
    description: Optional[str] = Field(None, description="Description.")
    dueAt: Optional[str] = Field(None, description="Due date/time (ISO).")
    createdAt: str = Field(..., description="Created timestamp (ISO).")


class AssignmentCreateRequest(BaseModel):
    courseId: str = Field(..., description="Course ID.")
    title: str = Field(..., min_length=1, max_length=200, description="Assignment title.")
    description: Optional[str] = Field(None, description="Assignment description.")
    dueAt: Optional[str] = Field(None, description="Due date/time (ISO).")


class AssignmentUpdateRequest(BaseModel):
    title: Optional[str] = Field(None, min_length=1, max_length=200, description="Assignment title.")
    description: Optional[str] = Field(None, description="Assignment description.")
    dueAt: Optional[str] = Field(None, description="Due date/time (ISO).")


def _parse_iso_datetime(value: Optional[str]) -> Optional[datetime]:
    if value is None or value == "":
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except Exception as e:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=f"Invalid datetime: {value}") from e


@router.get(
    "",
    summary="List assignments",
    description="Students: assignments for enrolled courses. Teachers/admins: all assignments. Optional status filter is scaffolded.",
    operation_id="assignments_list",
    response_model=List[AssignmentListItem],
)
def list_assignments(
    ctx: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    status_filter: Optional[Literal["upcoming", "all"]] = Query(
        default="upcoming",
        alias="status",
        description="Filter mode (scaffold).",
    ),
) -> List[AssignmentListItem]:
    """List assignments."""
    q = select(Assignment)

    if ctx.user.role == "student" and ctx.student:
        # Limit to enrolled courses
        enrolled_course_ids = db.execute(
            select(Enrollment.course_id)
            .where(Enrollment.student_id == ctx.student.id)
            .where(Enrollment.status == "active")
        ).scalars().all()
        if not enrolled_course_ids:
            return []
        q = q.where(Assignment.course_id.in_(enrolled_course_ids))

    if status_filter == "upcoming":
        q = q.order_by(Assignment.due_at.asc().nulls_last(), desc(Assignment.created_at)).limit(50)
    else:
        q = q.order_by(desc(Assignment.created_at)).limit(200)

    rows = db.execute(q).scalars().all()
    return [
        AssignmentListItem(
            id=str(a.id),
            courseId=str(a.course_id),
            title=a.title,
            dueAt=a.due_at.isoformat() if a.due_at else None,
        )
        for a in rows
    ]


@router.get(
    "/{assignment_id}",
    summary="Get assignment detail",
    description="Teachers/admins can view any assignment. Students can view only for enrolled courses.",
    operation_id="assignments_get",
    response_model=AssignmentDetail,
)
def get_assignment(
    assignment_id: str,
    ctx: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> AssignmentDetail:
    """Get an assignment."""
    try:
        aid = uuid.UUID(assignment_id)
    except Exception as e:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Invalid assignment_id") from e

    a = db.execute(select(Assignment).where(Assignment.id == aid)).scalar_one_or_none()
    if not a:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Assignment not found")

    if ctx.user.role == "student" and ctx.student:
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

    return AssignmentDetail(
        id=str(a.id),
        courseId=str(a.course_id),
        title=a.title,
        description=a.description,
        dueAt=a.due_at.isoformat() if a.due_at else None,
        createdAt=a.created_at.isoformat(),
    )


@router.post(
    "",
    summary="Create assignment (teacher/admin)",
    description="Teacher/admin only. Can create assignments only for courses they manage (teachers: own courses; admins: any).",
    operation_id="assignments_create",
    response_model=AssignmentDetail,
    status_code=status.HTTP_201_CREATED,
)
def create_assignment(
    payload: AssignmentCreateRequest,
    ctx: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> AssignmentDetail:
    """Create assignment."""
    require_teacher_or_admin(ctx)

    try:
        course_id = uuid.UUID(payload.courseId)
    except Exception as e:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Invalid courseId") from e

    # Must be allowed to manage the course.
    assert_can_manage_course(db, ctx, course_id)

    a = Assignment(
        id=uuid.uuid4(),
        course_id=course_id,
        title=payload.title.strip(),
        description=payload.description,
        due_at=_parse_iso_datetime(payload.dueAt),
        created_at=datetime.utcnow(),
    )
    db.add(a)
    db.commit()
    db.refresh(a)

    return AssignmentDetail(
        id=str(a.id),
        courseId=str(a.course_id),
        title=a.title,
        description=a.description,
        dueAt=a.due_at.isoformat() if a.due_at else None,
        createdAt=a.created_at.isoformat(),
    )


@router.patch(
    "/{assignment_id}",
    summary="Update assignment (teacher/admin)",
    description="Teacher/admin only. Can update assignments only for courses they manage.",
    operation_id="assignments_update",
    response_model=AssignmentDetail,
)
def update_assignment(
    assignment_id: str,
    payload: AssignmentUpdateRequest,
    ctx: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> AssignmentDetail:
    """Update assignment."""
    require_teacher_or_admin(ctx)
    try:
        aid = uuid.UUID(assignment_id)
    except Exception as e:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Invalid assignment_id") from e

    a = db.execute(select(Assignment).where(Assignment.id == aid)).scalar_one_or_none()
    if not a:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Assignment not found")

    # Must be allowed to manage the course.
    assert_can_manage_course(db, ctx, a.course_id)

    if payload.title is not None:
        a.title = payload.title.strip()
    if payload.description is not None:
        a.description = payload.description
    if payload.dueAt is not None:
        a.due_at = _parse_iso_datetime(payload.dueAt)

    db.add(a)
    db.commit()
    db.refresh(a)

    return AssignmentDetail(
        id=str(a.id),
        courseId=str(a.course_id),
        title=a.title,
        description=a.description,
        dueAt=a.due_at.isoformat() if a.due_at else None,
        createdAt=a.created_at.isoformat(),
    )


@router.delete(
    "/{assignment_id}",
    summary="Delete assignment (teacher/admin)",
    description="Teacher/admin only. Can delete assignments only for courses they manage.",
    operation_id="assignments_delete",
    status_code=status.HTTP_204_NO_CONTENT,
)
def delete_assignment(
    assignment_id: str,
    ctx: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> None:
    """Delete assignment."""
    require_teacher_or_admin(ctx)
    try:
        aid = uuid.UUID(assignment_id)
    except Exception as e:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Invalid assignment_id") from e

    a = db.execute(select(Assignment).where(Assignment.id == aid)).scalar_one_or_none()
    if not a:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Assignment not found")

    assert_can_manage_course(db, ctx, a.course_id)

    db.delete(a)
    db.commit()
    return None
