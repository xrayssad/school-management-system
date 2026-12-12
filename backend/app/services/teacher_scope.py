"""Upeo wa mwalimu (madarasa + masomo) — chanzo kimoja kwa kurasa zote za mwalimu.

Kamati humpangia mwalimu kwa njia mbili:
  1. committee_timetable_entries  (ratiba)
  2. teacher_assignments          (Walimu → Assign somo + darasa)
teacher_id kwenye jedwali hizi linaweza kuwa users.id au teacher_profiles.id
(data ya zamani), kwa hiyo tunalinganisha zote mbili.
"""
from __future__ import annotations

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.models.user import User


def teacher_ids(db: Session, user: User) -> tuple[str, str | None]:
    """(users.id, teacher_profiles.id au None)."""
    tp = getattr(user, "teacher_profile", None)
    if tp is not None:
        return user.id, tp.id
    row = db.execute(
        text("SELECT id FROM teacher_profiles WHERE user_id = :u"), {"u": user.id}
    ).first()
    return user.id, (row[0] if row else None)


def class_subject_pairs(db: Session, uid: str, tid: str | None) -> list[dict]:
    """[{class_name, subject_id, subject_name}] kutoka ratiba + mgawo, bila marudio."""
    rows = db.execute(
        text(
            """
            SELECT c.class_name, s.id AS subject_id, s.name AS subject_name
            FROM committee_timetable_entries c
            JOIN subjects s ON s.id = c.subject_id
            WHERE (c.teacher_id = :uid OR c.teacher_id = :tid) AND c.class_name IS NOT NULL
            UNION
            SELECT ta.class_name, s.id AS subject_id, s.name AS subject_name
            FROM teacher_assignments ta
            JOIN subjects s ON s.id = ta.subject_id
            WHERE (ta.teacher_id = :uid OR ta.teacher_id = :tid) AND ta.class_name IS NOT NULL
            """
        ),
        {"uid": uid, "tid": tid or ""},
    ).mappings().all()
    seen: set[tuple[str, str]] = set()
    out: list[dict] = []
    for r in rows:
        cn = (r["class_name"] or "").strip()
        if not cn or (cn, r["subject_id"]) in seen:
            continue
        seen.add((cn, r["subject_id"]))
        out.append({"class_name": cn, "subject_id": r["subject_id"], "subject_name": r["subject_name"]})
    out.sort(key=lambda x: (x["class_name"], x["subject_name"] or ""))
    return out


def teacher_classes(pairs: list[dict]) -> list[str]:
    return sorted({p["class_name"] for p in pairs})


def teacher_subjects(pairs: list[dict]) -> list[dict]:
    found: dict[str, str] = {}
    for p in pairs:
        found[p["subject_id"]] = p["subject_name"]
    return sorted(
        ({"id": k, "name": v} for k, v in found.items()), key=lambda s: s["name"] or ""
    )


def by_class(pairs: list[dict]) -> list[dict]:
    groups: dict[str, list] = {}
    for p in pairs:
        groups.setdefault(p["class_name"], []).append(
            {"subject_id": p["subject_id"], "subject_name": p["subject_name"]}
        )
    return [{"class_name": cn, "subjects": groups[cn]} for cn in sorted(groups)]


def can_grade_exam(db: Session, user: User, exam: dict) -> bool:
    """Mwalimu anaweza kuweka alama ikiwa mtihani ni wake, au darasa+somo liko kwenye upeo wake."""
    uid, tid = teacher_ids(db, user)
    if exam.get("teacher_id") and exam["teacher_id"] in (uid, tid):
        return True
    cn, sid = exam.get("class_name"), exam.get("subject_id")
    if not cn or not sid:
        return False
    return any(
        p["class_name"] == cn and p["subject_id"] == sid
        for p in class_subject_pairs(db, uid, tid)
    )
