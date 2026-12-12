"""Dashboard, wanafunzi na ratiba ya mwalimu — kulingana na mgawo wa Kamati."""
from fastapi import APIRouter, Depends
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.api.deps import require_role
from app.core.classes import FRIDAY_DAY_OF_WEEK
from app.db.session import get_db
from app.models.user import User, UserRole
from app.services.teacher_scope import (
    class_subject_pairs,
    teacher_classes,
    teacher_ids,
    teacher_subjects,
)

router = APIRouter(prefix="/teacher", tags=["teacher-scope"])
require_teacher = require_role(UserRole.teacher, UserRole.admin)

DAY_NAMES = {
    0: "Jumatatu", 1: "Jumanne", 2: "Jumatano", 3: "Alhamisi", 4: "Ijumaa",
    5: "Jumamosi", 6: "Jumapili",
}

_STUDENTS_SQL = """
    FROM student_profiles sp
    JOIN users u ON u.id = sp.user_id
    WHERE u.role = 'student' AND COALESCE(u.is_active, true) = true
      AND sp.class_name = ANY(:classes)
"""


def _scope(db: Session, user: User):
    uid, tid = teacher_ids(db, user)
    pairs = class_subject_pairs(db, uid, tid)
    return uid, tid, teacher_classes(pairs), teacher_subjects(pairs)


@router.get("/dashboard-stats")
def dashboard_stats(db: Session = Depends(get_db), user: User = Depends(require_teacher)):
    _, _, classes, subjects = _scope(db, user)
    student_count = 0
    if classes:
        student_count = db.execute(
            text("SELECT COUNT(*) " + _STUDENTS_SQL), {"classes": classes}
        ).scalar() or 0
    return {
        "student_count": int(student_count),
        "class_count": len(classes),
        "subject_count": len(subjects),
        "classes": classes,
        "subjects": [s["name"] for s in subjects],
    }


@router.get("/my-students")
def my_students(db: Session = Depends(get_db), user: User = Depends(require_teacher)):
    _, _, classes, subjects = _scope(db, user)
    if not classes:
        return {
            "classes": [],
            "students": [],
            "subjects": subjects,
            "count": 0,
            "note": "Kamati bado haijakupangia darasa.",
        }
    students = db.execute(
        text(
            """
            SELECT u.id AS user_id, u.full_name, u.email, u.phone,
                   sp.id AS profile_id, sp.student_code, sp.class_name
            """
            + _STUDENTS_SQL
            + " ORDER BY sp.class_name, u.full_name"
        ),
        {"classes": classes},
    ).mappings().all()
    return {
        "classes": classes,
        "students": [dict(s) for s in students],
        "subjects": subjects,
        "count": len(students),
    }


@router.get("/my-schedule")
def my_schedule(db: Session = Depends(get_db), user: User = Depends(require_teacher)):
    """Vipindi vyote vya mwalimu kwenye ratiba ya Kamati (bila Ijumaa)."""
    uid, tid, classes, _ = _scope(db, user)
    rows = db.execute(
        text(
            """
            SELECT c.id, c.day_of_week, c.start_time, c.end_time, c.class_name,
                   c.status::text AS status, s.name AS subject_name
            FROM committee_timetable_entries c
            LEFT JOIN subjects s ON s.id = c.subject_id
            WHERE c.teacher_id = :uid OR c.teacher_id = :tid
            ORDER BY c.day_of_week, c.start_time, c.class_name
            """
        ),
        {"uid": uid, "tid": tid or ""},
    ).mappings().all()
    entries = []
    for r in rows:
        d = dict(r)
        try:
            dw = int(d.get("day_of_week"))
        except (TypeError, ValueError):
            dw = None
        if dw == FRIDAY_DAY_OF_WEEK:
            continue  # Ijumaa — hakuna masomo
        d["day_label"] = DAY_NAMES.get(dw, str(d.get("day_of_week") or ""))
        entries.append(d)
    by_class: dict[str, list] = {}
    for e in entries:
        if e.get("class_name"):
            by_class.setdefault(e["class_name"], []).append(e)
    return {"entries": entries, "classes": classes, "by_class": by_class}
