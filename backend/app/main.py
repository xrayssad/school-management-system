from pathlib import Path
from fastapi import FastAPI
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware

from app.core.config import settings
from app.core.uploads import UPLOADS_ROOT
from app.db.base import Base
from app.db.session import engine


def _ensure_student_profile_columns():
    """promotion_* required by /student/my-grades and /student/my-profile."""
    try:
        from sqlalchemy import text
        with engine.connect() as conn:
            conn = conn.execution_options(isolation_level="AUTOCOMMIT")
            for col, typ in [
                ("promotion_status", "VARCHAR(30)"),
                ("promotion_term", "VARCHAR(50)"),
                ("promotion_note", "TEXT"),
                ("guardian_name", "VARCHAR(255)"),
                ("guardian_phone", "VARCHAR(50)"),
                ("enrollment_date", "DATE"),
            ]:
                try:
                    conn.execute(text(
                        f"ALTER TABLE student_profiles ADD COLUMN IF NOT EXISTS {col} {typ}"
                    ))
                    print("student_profiles col ok:", col)
                except Exception as e:
                    print("student_profiles col skip:", col, e)
    except Exception as e:
        print("ensure_student_profile_columns:", e)


def _ensure_library_table():
    try:
        from sqlalchemy import text
        with engine.connect() as conn:
            conn = conn.execution_options(isolation_level="AUTOCOMMIT")
            conn.execute(text("""
                CREATE TABLE IF NOT EXISTS library_items (
                    id VARCHAR(36) PRIMARY KEY,
                    title VARCHAR(255),
                    description TEXT,
                    item_type VARCHAR(50),
                    class_name VARCHAR(100),
                    subject_name VARCHAR(120),
                    term VARCHAR(50),
                    file_url VARCHAR(500),
                    file_name VARCHAR(255),
                    uploaded_by_id VARCHAR(36),
                    created_at TIMESTAMP
                )
            """))
            print("library_items ok")
    except Exception as e:
        print("ensure_library:", e)


def _ensure_fee_columns():
    """Add student_fees columns if missing (production schema drift)."""
    try:
        from sqlalchemy import text
        with engine.connect() as conn:
            conn = conn.execution_options(isolation_level="AUTOCOMMIT")
            conn.execute(text("CREATE TABLE IF NOT EXISTS student_fees (id VARCHAR(36) PRIMARY KEY)"))
            for col, typ in [
                ("student_id", "VARCHAR(36)"),
                ("student_user_id", "VARCHAR(36)"),
                ("year", "VARCHAR(10)"),
                ("month", "VARCHAR(10)"),
                ("amount", "NUMERIC(12,2) DEFAULT 0"),
                ("amount_paid", "NUMERIC(12,2) DEFAULT 0"),
                ("status", "VARCHAR(20) DEFAULT 'unpaid'"),
                ("paid_at", "TIMESTAMP NULL"),
                ("note", "TEXT"),
                ("updated_by", "VARCHAR(36)"),
                ("created_at", "TIMESTAMP"),
            ]:
                try:
                    conn.execute(text(f"ALTER TABLE student_fees ADD COLUMN IF NOT EXISTS {col} {typ}"))
                    print("fee column ok:", col)
                except Exception as e:
                    print("fee column skip:", col, e)
    except Exception as e:
        print("ensure_fee_columns:", e)


def _ensure_grade_columns():
    """Add grades.status / published_at if missing (older DBs)."""
    try:
        from sqlalchemy import text
        with engine.begin() as conn:
            conn.execute(text(
                "ALTER TABLE grades ADD COLUMN IF NOT EXISTS status VARCHAR(20) DEFAULT 'submitted'"
            ))
            conn.execute(text(
                "ALTER TABLE grades ADD COLUMN IF NOT EXISTS published_at TIMESTAMPTZ NULL"
            ))
    except Exception as e:
        print("ensure_grade_columns:", e)






from app import models  # noqa: F401  -- ensures all models are registered on Base.metadata

from app.api.routes import committee_announcements_files
from app.api.routes import exam_reports
from app.api.routes import auth_password, committee_password
from app.api.routes import auth, users, students, teachers, subjects, timetable, exams, attendance, assignments, announcements, events, messages, dashboard, committee, committee_registrations, fees

app = FastAPI(title=settings.PROJECT_NAME)

# Serve uploads from the canonical uploads root (anchored to the backend
# directory, not the process CWD) so /uploads/... always resolves.
uploads_root = UPLOADS_ROOT
uploads_root.mkdir(parents=True, exist_ok=True)
app.mount("/uploads", StaticFiles(directory=str(uploads_root)), name="uploads")

app.add_middleware(GZipMiddleware, minimum_size=500)

# --- CORS: always allow production frontend (even on 500) ---
_CORS_ORIGINS = list(getattr(settings, "cors_origins", None) or [])
for _o in (
    "http://localhost:3000",
    "https://madrasatulhabibielmustwafa-2.vercel.app",
):
    if _o not in _CORS_ORIGINS:
        _CORS_ORIGINS.append(_o)

app.add_middleware(
    CORSMiddleware,
    allow_origins=_CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["*"],
)

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response

class ForceCorsMiddleware(BaseHTTPMiddleware):
    """If an unhandled error skips CORSMiddleware headers, still allow browser."""
    async def dispatch(self, request: Request, call_next):
        origin = request.headers.get("origin") or ""
        try:
            response = await call_next(request)
        except Exception as exc:
            import json as _json
            response = Response(
                content=_json.dumps({"detail": f"{type(exc).__name__}: {exc}"}),
                status_code=500,
                media_type="application/json",
            )
        if origin and origin in _CORS_ORIGINS:
            response.headers["Access-Control-Allow-Origin"] = origin
            response.headers["Access-Control-Allow-Credentials"] = "true"
            response.headers["Access-Control-Allow-Methods"] = "GET,POST,PUT,PATCH,DELETE,OPTIONS"
            response.headers["Access-Control-Allow-Headers"] = "Authorization,Content-Type,Accept,Origin"
            response.headers["Vary"] = "Origin"
        if request.method == "OPTIONS":
            return Response(status_code=204, headers=dict(response.headers))
        return response

app.add_middleware(ForceCorsMiddleware)

# CORS must be outermost (add last among middlewares) so 401/500 still get headers
_cors = list(settings.cors_origins)
for _o in (
    "http://localhost:3000",
    "https://madrasatulhabibielmustwafa-2.vercel.app",
):
    if _o not in _cors:
        _cors.append(_o)

from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from app.core.rate_limit import limiter

app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)



def _init_schema():
    try:
        Base.metadata.create_all(bind=engine)
        _ensure_grade_columns()
        _ensure_library_table()
        _ensure_fee_columns()
        _ensure_student_profile_columns()
        print("schema ok")
    except Exception as e:  # DB haipatikani — seva iendelee kuwaka, health itaonyesha
        print("init_schema failed:", e)


@app.on_event("startup")
def on_startup():
    # Kwenye thread: seva hufungua port mara moja (cold start ya Render ni fupi zaidi)
    # na seva haifi ikiwa DB haipatikani kwa muda.
    import threading
    threading.Thread(target=_init_schema, daemon=True).start()



@app.get("/api/storage-status")
def storage_status():
    from app.core.config import settings
    from app.core.supabase_storage import storage_configured
    return {
        "configured": storage_configured(),
        "supabase_url_set": bool((settings.SUPABASE_URL or "").strip()),
        "service_key_set": bool((settings.SUPABASE_SERVICE_ROLE_KEY or "").strip()),
        "bucket": settings.SUPABASE_STORAGE_BUCKET or "madrasa-uploads",
    }


@app.get("/api/health")
def health_check(db: int = 0):
    """?db=1 hugusa database pia (keep-alive: Render isilale, Supabase isisimamishwe)."""
    out = {"status": "ok", "service": settings.PROJECT_NAME}
    if db:
        from fastapi.responses import JSONResponse
        from sqlalchemy import text as _t
        try:
            with engine.connect() as conn:
                conn.execute(_t("SELECT 1"))
            out["db"] = "ok"
        except Exception as e:
            return JSONResponse(status_code=503, content={**out, "status": "degraded", "db": f"error: {type(e).__name__}"})
    return out


api_prefix = settings.API_V1_PREFIX
app.include_router(auth.router, prefix=api_prefix)
app.include_router(auth_password.router, prefix=api_prefix)
app.include_router(committee_password.router, prefix=api_prefix)
app.include_router(users.router, prefix=api_prefix)
app.include_router(students.router, prefix=api_prefix)
app.include_router(teachers.router, prefix=api_prefix)
app.include_router(subjects.router, prefix=api_prefix)
app.include_router(timetable.router, prefix=api_prefix)
app.include_router(exams.router, prefix=api_prefix)
app.include_router(exams.grades_router, prefix=api_prefix)
app.include_router(attendance.router, prefix=api_prefix)
app.include_router(assignments.router, prefix=api_prefix)
app.include_router(announcements.router, prefix=api_prefix)
app.include_router(events.router, prefix=api_prefix)
app.include_router(messages.router, prefix=api_prefix)
app.include_router(dashboard.router, prefix=api_prefix)
app.include_router(committee.router, prefix=api_prefix)
app.include_router(committee_registrations.router, prefix=api_prefix)
app.include_router(fees.router, prefix=api_prefix)
app.include_router(exam_reports.router, prefix=api_prefix)

app.include_router(committee_announcements_files.router, prefix=api_prefix)

from app.api.routes import teacher_grades
app.include_router(teacher_grades.router, prefix=api_prefix)

from app.api.routes import committee_grades
app.include_router(committee_grades.router, prefix=api_prefix)

from app.api.routes import student_grades
app.include_router(student_grades.router, prefix=api_prefix)






from app.api.routes.teacher_scope import router as teacher_scope_router
app.include_router(teacher_scope_router, prefix=api_prefix)

from app.api.routes.student_timetable import router as student_timetable_router
app.include_router(student_timetable_router, prefix=api_prefix)

from app.api.routes.committee_promotion import router as committee_promotion_router
app.include_router(committee_promotion_router, prefix=api_prefix)


from app.api.routes.committee_csv_students import router as committee_csv_students_router
app.include_router(committee_csv_students_router, prefix=api_prefix)

from app.api.routes.teacher_grades_csv import router as teacher_grades_csv_router
app.include_router(teacher_grades_csv_router, prefix=api_prefix)

from app.api.routes.committee_users import router as committee_users_router
app.include_router(committee_users_router, prefix=api_prefix)

from app.api.routes.committee_classes import router as committee_classes_router
app.include_router(committee_classes_router, prefix=api_prefix)

from app.api.routes.library import router as library_router
app.include_router(library_router, prefix=api_prefix)

from app.api.routes.exam_schedule_views import router as exam_schedule_views_router
app.include_router(exam_schedule_views_router, prefix=api_prefix)

from app.api.routes.my_subjects import router as my_subjects_router
app.include_router(my_subjects_router, prefix=api_prefix)

from app.api.routes.student_teachers import router as student_teachers_router
app.include_router(student_teachers_router, prefix=api_prefix)

from app.api.routes.student_fees_view import router as student_fees_view_router
app.include_router(student_fees_view_router, prefix=api_prefix)

from app.api.routes.committee_fees import router as committee_fees_router
app.include_router(committee_fees_router, prefix=api_prefix)

from app.api.routes.committee_students_manual import router as committee_students_manual_router
app.include_router(committee_students_manual_router, prefix=api_prefix)

from app.api.routes.teacher_manual_grade import router as teacher_manual_grade_router
app.include_router(teacher_manual_grade_router, prefix=api_prefix)

from app.api.routes.committee_grades_board import router as committee_grades_board_router
app.include_router(committee_grades_board_router, prefix=api_prefix)

from app.api.routes.teacher_exams_scope import router as teacher_exams_scope_router
app.include_router(teacher_exams_scope_router, prefix=api_prefix)

from app.api.routes.timetable_views import router as timetable_views_router
app.include_router(timetable_views_router, prefix=api_prefix)

from app.api.routes.student_teachers_fix import router as student_teachers_fix_router
app.include_router(student_teachers_fix_router, prefix=api_prefix)

from app.api.routes.student_results import router as student_results_router
app.include_router(student_results_router, prefix=api_prefix)

from app.api.routes.committee_subjects import router as committee_subjects_router
app.include_router(committee_subjects_router, prefix=api_prefix)

from app.api.routes.subjects_catalog import router as subjects_catalog_router
app.include_router(subjects_catalog_router, prefix=api_prefix)

from app.api.routes.student_profile import router as student_profile_router
app.include_router(student_profile_router, prefix=api_prefix)

from app.api.routes.committee_exam_reports_pdf import router as committee_exam_reports_pdf_router
app.include_router(committee_exam_reports_pdf_router, prefix=api_prefix)

from app.api.routes.exam_reports_public import router as exam_reports_public_router
app.include_router(exam_reports_public_router, prefix=api_prefix)
