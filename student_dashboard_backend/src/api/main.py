from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from src.api.core.config import get_settings
from src.api.routers.announcements import router as announcements_router
from src.api.routers.assignments import router as assignments_router
from src.api.routers.auth import router as auth_router
from src.api.routers.courses import router as courses_router
from src.api.routers.notifications import router as notifications_router
from src.api.routers.students import router as students_router

openapi_tags = [
    {"name": "health", "description": "Health and diagnostics."},
    {"name": "auth", "description": "Authentication endpoints (DEV scaffolding for now)."},
    {"name": "students", "description": "Student-specific endpoints, including the dashboard aggregate."},
    {"name": "courses", "description": "Course list and related operations."},
    {"name": "assignments", "description": "Assignments list and related operations."},
    {"name": "announcements", "description": "Announcements feed."},
    {"name": "notifications", "description": "User notifications."},
]

app = FastAPI(
    title="EduConnect Student Dashboard API",
    description=(
        "Backend API for the EduConnect dashboard.\n\n"
        "Auth (DEV scaffolding): send `Authorization: Bearer dev:<email>`.\n"
        "Seed emails include: `student1@educonnect.test`, `teacher1@educonnect.test`.\n\n"
        "Teacher/Admin management:\n"
        "- Courses: POST/PATCH/DELETE /api/courses\n"
        "- Assignments: POST/PATCH/DELETE /api/assignments\n"
        "- Announcements: POST/PATCH/DELETE /api/announcements\n"
    ),
    version="0.3.0",
    openapi_tags=openapi_tags,
)

settings = get_settings()

app.add_middleware(
    CORSMiddleware,
    # IMPORTANT: For credentials=true, allow_origins cannot be '*'
    allow_origins=settings.cors_allow_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get(
    "/",
    tags=["health"],
    summary="Health check",
    description="Basic health check endpoint.",
    operation_id="health_check",
)
def health_check():
    """Health check endpoint.

    Returns:
        A simple JSON payload indicating service is alive.
    """
    return {"message": "Healthy"}


# Routers
app.include_router(auth_router)
app.include_router(students_router)
app.include_router(courses_router)
app.include_router(assignments_router)
app.include_router(announcements_router)
app.include_router(notifications_router)
