from __future__ import annotations

from typing import List, Literal, Optional

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from src.api.core.auth import AuthContext, get_auth_context
from src.api.core.db import get_db
from src.api.models.entities import Assignment, Enrollment

router = APIRouter(prefix="/api/assignments", tags=["assignments"])


class AssignmentListItem(BaseModel):
    id: str = Field(..., description="Assignment ID.")
    courseId: str = Field(..., description="Course ID.")
    title: str = Field(..., description="Title.")
    dueAt: Optional[str] = Field(None, description="Due date/time (ISO).")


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
    status: Optional[Literal["upcoming", "all"]] = Query(default="upcoming", description="Filter mode (scaffold)."),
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

    if status == "upcoming":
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
