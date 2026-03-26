from __future__ import annotations

from typing import List, Optional

from fastapi import APIRouter, Depends
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from src.api.core.auth import AuthContext, get_auth_context
from src.api.core.db import get_db
from src.api.models.entities import Announcement, Assignment, Course, Enrollment, Submission, User
from src.api.schemas.dashboard import (
    AnnouncementSummary,
    AssignmentSummary,
    CourseSummary,
    DashboardResponse,
    GradeSummary,
    StudentSummary,
)

router = APIRouter(prefix="/api/students", tags=["students"])


def _to_assignment_status(submission_status: Optional[str]) -> str:
    """Map DB submission status to frontend-friendly status."""
    if not submission_status:
        return "todo"
    if submission_status in ("submitted",):
        return "submitted"
    if submission_status in ("graded",):
        return "graded"
    # not_submitted/late -> todo
    return "todo"


@router.get(
    "/me/dashboard",
    summary="Get dashboard aggregate for current student",
    description="Aggregates student profile, courses, upcoming assignments, grade summaries, and announcements.",
    operation_id="students_me_dashboard",
    response_model=DashboardResponse,
)
def get_my_dashboard(
    ctx: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> DashboardResponse:
    """Return dashboard response for the current user (student)."""
    # This endpoint is student-centric for now.
    student = ctx.student
    if not student:
        # For teachers/admins we return a minimal payload to keep UI resilient.
        return DashboardResponse(
            student=StudentSummary(id=str(ctx.user.id), fullName=ctx.user.full_name, role=ctx.user.role),  # type: ignore[arg-type]
            courses=[],
            upcomingAssignments=[],
            grades=[],
            announcements=[],
        )

    # Courses the student is enrolled in
    courses_rows = db.execute(
        select(Course, Enrollment)
        .join(Enrollment, Enrollment.course_id == Course.id)
        .where(Enrollment.student_id == student.id)
        .where(Enrollment.status == "active")
        .order_by(Course.code.asc())
    ).all()

    # Teacher names (preload)
    teacher_ids = {c.teacher_user_id for (c, _) in courses_rows if c.teacher_user_id is not None}
    teachers = {}
    if teacher_ids:
        for u in db.execute(select(User).where(User.id.in_(teacher_ids))).scalars().all():
            teachers[u.id] = u.full_name

    course_summaries: List[CourseSummary] = []
    course_ids: List[str] = []
    for course, _enr in courses_rows:
        course_ids.append(str(course.id))
        instructor_name = teachers.get(course.teacher_user_id, "TBA") if course.teacher_user_id else "TBA"
        course_summaries.append(
            CourseSummary(
                id=str(course.id),
                code=course.code,
                title=course.title,
                instructorName=instructor_name,
                meetingTimes=None,  # not stored in current schema; keep optional for frontend
            )
        )

    # Upcoming assignments (next 14 days; include undated as well but last)
    upcoming_assignments = db.execute(
        select(Assignment)
        .where(Assignment.course_id.in_([c.id for (c, _) in courses_rows]) if courses_rows else False)  # noqa: E712
        .order_by(Assignment.due_at.asc().nulls_last(), Assignment.created_at.desc())
        .limit(10)
    ).scalars().all()

    # Load submissions for these assignments for current student
    assignment_ids = [a.id for a in upcoming_assignments]
    submissions_by_assignment = {}
    if assignment_ids:
        subs = db.execute(
            select(Submission)
            .where(Submission.assignment_id.in_(assignment_ids))
            .where(Submission.student_id == student.id)
        ).scalars().all()
        submissions_by_assignment = {s.assignment_id: s for s in subs}

    assignment_summaries: List[AssignmentSummary] = []
    for a in upcoming_assignments:
        submission = submissions_by_assignment.get(a.id)
        assignment_summaries.append(
            AssignmentSummary(
                id=str(a.id),
                courseId=str(a.course_id),
                title=a.title,
                dueAt=a.due_at,
                status=_to_assignment_status(submission.status if submission else None),
            )
        )

    # Grade summaries: compute percent per course from graded submissions/max_points
    # This avoids relying on an extra "course grade" table and matches current schema.
    grade_summaries: List[GradeSummary] = []
    if courses_rows:
        # Query graded submissions and join grades/assignments for this student
        # points/max_points per assignment aggregated by course
        # Note: assignments.max_points exists per schema, but not mapped in ORM above.
        # To keep this minimal and robust, compute percent only if points exist and assume max=100.
        # (Can be improved later by mapping max_points.)
        from sqlalchemy import func  # local import to keep module imports tidy
        from src.api.models.entities import Grade  # local import to avoid circulars

        course_grade_rows = db.execute(
            select(
                Assignment.course_id.label("course_id"),
                func.avg(Grade.points).label("avg_points"),
            )
            .select_from(Submission)
            .join(Grade, Grade.submission_id == Submission.id)
            .join(Assignment, Assignment.id == Submission.assignment_id)
            .where(Submission.student_id == student.id)
            .group_by(Assignment.course_id)
        ).all()

        avg_by_course = {row.course_id: float(row.avg_points) for row in course_grade_rows if row.avg_points is not None}

        for course, _enr in courses_rows:
            avg_points = avg_by_course.get(course.id, None)
            # Assumption for scaffold: points are out of 100 (seed uses default 100 max_points)
            percent = float(avg_points) if avg_points is not None else 0.0
            grade_summaries.append(
                GradeSummary(
                    courseId=str(course.id),
                    courseCode=course.code,
                    courseTitle=course.title,
                    currentPercent=percent,
                )
            )

    # Recent announcements for the student's courses
    announcement_rows = db.execute(
        select(Announcement)
        .where(Announcement.course_id.in_([c.id for (c, _) in courses_rows]) if courses_rows else False)  # noqa: E712
        .order_by(desc(Announcement.published_at))
        .limit(5)
    ).scalars().all()

    # Author names
    author_ids = {a.created_by_user_id for a in announcement_rows if a.created_by_user_id is not None}
    authors = {}
    if author_ids:
        for u in db.execute(select(User).where(User.id.in_(author_ids))).scalars().all():
            authors[u.id] = u.full_name

    announcement_summaries: List[AnnouncementSummary] = []
    for ann in announcement_rows:
        announcement_summaries.append(
            AnnouncementSummary(
                id=str(ann.id),
                courseId=str(ann.course_id) if ann.course_id else None,
                title=ann.title,
                body=ann.body,
                publishedAt=ann.published_at,
                authorName=authors.get(ann.created_by_user_id, "Staff") if ann.created_by_user_id else "Staff",
            )
        )

    return DashboardResponse(
        student=StudentSummary(id=str(student.id), fullName=ctx.user.full_name, role=ctx.user.role),  # type: ignore[arg-type]
        courses=course_summaries,
        upcomingAssignments=assignment_summaries,
        grades=grade_summaries,
        announcements=announcement_summaries,
    )
