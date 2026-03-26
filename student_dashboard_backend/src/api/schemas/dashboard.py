from __future__ import annotations

from datetime import datetime
from typing import List, Literal, Optional

from pydantic import BaseModel, Field


class StudentSummary(BaseModel):
    """Student summary used by the dashboard."""
    id: str = Field(..., description="Student ID (UUID as string).")
    fullName: str = Field(..., description="Full name of the student.")
    role: Literal["student", "teacher", "admin"] = Field(..., description="Role of the current user.")


class CourseSummary(BaseModel):
    """Course summary shown on dashboard."""
    id: str = Field(..., description="Course ID.")
    code: str = Field(..., description="Course code (e.g., MATH101).")
    title: str = Field(..., description="Course title.")
    instructorName: str = Field(..., description="Teacher display name.")
    meetingTimes: Optional[str] = Field(None, description="Meeting times string (optional).")


class AssignmentSummary(BaseModel):
    """Assignment summary shown on dashboard."""
    id: str = Field(..., description="Assignment ID.")
    courseId: str = Field(..., description="Course ID this assignment belongs to.")
    title: str = Field(..., description="Assignment title.")
    dueAt: Optional[datetime] = Field(None, description="Due date/time.")
    status: Literal["todo", "submitted", "graded"] = Field(..., description="High-level status.")


class GradeSummary(BaseModel):
    """Grade summary per course shown on dashboard."""
    courseId: str = Field(..., description="Course ID.")
    courseCode: str = Field(..., description="Course code.")
    courseTitle: str = Field(..., description="Course title.")
    currentPercent: float = Field(..., ge=0, le=100, description="Current grade percent 0..100.")


class AnnouncementSummary(BaseModel):
    """Announcement summary shown on dashboard."""
    id: str = Field(..., description="Announcement ID.")
    courseId: Optional[str] = Field(None, description="Course ID (nullable).")
    title: str = Field(..., description="Announcement title.")
    body: str = Field(..., description="Announcement content.")
    publishedAt: datetime = Field(..., description="Published timestamp.")
    authorName: str = Field(..., description="Author display name.")


class DashboardResponse(BaseModel):
    """Aggregated dashboard response."""
    student: StudentSummary = Field(..., description="Current student summary.")
    courses: List[CourseSummary] = Field(default_factory=list, description="Enrolled courses.")
    upcomingAssignments: List[AssignmentSummary] = Field(default_factory=list, description="Upcoming assignments.")
    grades: List[GradeSummary] = Field(default_factory=list, description="Grade summaries per course.")
    announcements: List[AnnouncementSummary] = Field(default_factory=list, description="Recent announcements.")
