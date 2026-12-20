import base64
import hmac
import random
import re
import secrets
import sqlite3
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path
from uuid import uuid4

from werkzeug.security import generate_password_hash

import config
import utils

IST = timezone(timedelta(hours=config.IST_OFFSET_HOURS, minutes=config.IST_OFFSET_MINUTES))


def now_ist(clock=None):
    """Return current datetime in fixed Asia/Kolkata offset (+05:30). See D-20."""
    raw = clock() if clock is not None else datetime.now(IST)
    if raw.tzinfo is None:
        return raw.replace(tzinfo=IST)
    return raw.astimezone(IST)


def today_ist(clock=None):
    """Return YYYY-MM-DD date string in Asia/Kolkata (+05:30)."""
    return now_ist(clock).date().isoformat()


def _to_minutes(hhmm):
    hour, minute = hhmm.split(":")
    return int(hour) * 60 + int(minute)


def compute_end_time(start_time, duration_minutes):
    """Add duration_minutes to an HH:MM 24-hour string."""
    start_dt = datetime.strptime(start_time, "%H:%M")
    return (start_dt + timedelta(minutes=duration_minutes)).strftime("%H:%M")


def _validate_time_range(start_time, duration_minutes):
    """Return (HH:MM end_time, None) if valid and end_time > start_time, else (None, error)."""
    try:
        dur = int(duration_minutes)
    except (TypeError, ValueError):
        return None, "Duration must be positive"
    if dur <= 0:
        return None, "Duration must be positive"
    s_val = (start_time or "").strip()
    try:
        start_dt = datetime.strptime(s_val, "%H:%M")
    except ValueError:
        return None, "Invalid start_time format (expected HH:MM)"
    end_dt = start_dt + timedelta(minutes=dur)
    end_str = end_dt.strftime("%H:%M")
    if end_dt.date() != start_dt.date() or end_str <= s_val:
        return None, "end_time must be after start_time on the same day"
    return end_str, None


def _normalise_gender(gender):
    """Normalise optional gender to lowercase ('male', 'female', 'other') or None."""
    val = (gender or "").strip().lower() or None
    if val is not None and val not in ("male", "female", "other"):
        return None, False
    return val, True


def _as_flag(val):
    """Convert truthy/bool/int inputs strictly into integer 1 or 0."""
    if isinstance(val, bool):
        return 1 if val else 0
    if isinstance(val, int):
        return 1 if val else 0
    return 1 if str(val or "").strip().lower() in ("1", "true", "yes", "on") else 0


def log_activity(conn, actor_id, action, details, clock=None):
    """Write an audit row inside the caller's active transaction."""
    conn.execute(
        "INSERT INTO activity_logs (actor_id, action, details, created_at) VALUES (?, ?, ?, ?)",
        (actor_id, action, details, now_ist(clock).replace(microsecond=0).isoformat()),
    )


def slots_overlap(start_a, end_a, start_b, end_b):
    """Return True when [start_a, end_a) overlaps [start_b, end_b)."""
    return start_a < end_b and end_a > start_b


VALID_VEHICLE_TYPES = ("car", "scooter_gearless", "bike_geared")
VALID_INSTRUCTOR_CATEGORIES = VALID_VEHICLE_TYPES


def _instructor_teaches_category(conn, instructor_id, vehicle_type):
    """Return True if instructor holds vehicle_type in instructor_categories."""
    row = conn.execute(
        "SELECT 1 FROM instructor_categories WHERE instructor_id = ? AND vehicle_type = ?",
        (instructor_id, vehicle_type),
    ).fetchone()
    return row is not None


def _allowed_vehicle_types_for_learner(course_name, course_vehicle_type, preferred_vehicle_type=None):
    """Return allowed vehicle_type tuple for a learner or course."""
    if course_vehicle_type is not None:
        return (course_vehicle_type,)
    if course_name == "Two-Wheeler":
        if preferred_vehicle_type in ("scooter_gearless", "bike_geared"):
            return (preferred_vehicle_type,)
        return ("scooter_gearless", "bike_geared")
    return VALID_VEHICLE_TYPES


def _learner_required_categories(conn, learner_row):
    """Return tuple of candidate vehicle categories an assigned instructor must teach."""
    course = conn.execute(
        "SELECT name, vehicle_type FROM courses WHERE id = ?",
        (learner_row["course_id"],),
    ).fetchone()
    if course is None:
        return VALID_VEHICLE_TYPES
    return _allowed_vehicle_types_for_learner(
        course["name"], course["vehicle_type"], learner_row["preferred_vehicle_type"]
    )


def _get_active_instructor(conn, instructor_id):
    """Fetch an instructor user joined with instructors metadata; return (row, error_dict)."""
    row = conn.execute(
        """
        SELECT u.id, u.name, u.phone, u.gender, u.approval_status,
               i.licence_no, i.joined_on, i.status AS instructor_status, i.hourly_rate_paise
        FROM users u
        JOIN instructors i ON i.user_id = u.id
        WHERE u.id = ? AND u.role = 'instructor'
        """,
        (instructor_id,),
    ).fetchone()
    if row is None:
        return None, {"ok": False, "status": 404, "error": "Instructor not found"}
    if row["approval_status"] != "approved" or row["instructor_status"] != "active":
        return None, {"ok": False, "status": 409, "error": "Instructor is inactive"}
    return row, None


def list_available_instructors(conn, female_only=False):
    """Return active approved instructors, optionally restricted to gender = 'female'."""
    if female_only:
        rows = conn.execute(
            """
            SELECT u.id, u.name, u.phone, u.gender, i.licence_no, i.hourly_rate_paise
            FROM users u
            JOIN instructors i ON i.user_id = u.id
            WHERE u.role = 'instructor' AND u.approval_status = 'approved'
              AND i.status = 'active' AND u.gender = 'female'
            ORDER BY u.id
            """
        ).fetchall()
    else:
        rows = conn.execute(
            """
            SELECT u.id, u.name, u.phone, u.gender, i.licence_no, i.hourly_rate_paise
            FROM users u
            JOIN instructors i ON i.user_id = u.id
            WHERE u.role = 'instructor' AND u.approval_status = 'approved'
              AND i.status = 'active'
            ORDER BY u.id
            """
        ).fetchall()
    return [dict(row) for row in rows]


def _check_operating_hours(start_time, end_time):
    op_start = _to_minutes(config.OPERATING_START)
    op_end = _to_minutes(config.OPERATING_END)
    s_min = _to_minutes(start_time)
    e_min = _to_minutes(end_time)
    if s_min < op_start or e_min > op_end or e_min <= s_min:
        return False
    return True


def _overlaps_fixed_lunch(start_time, end_time):
    return slots_overlap(start_time, end_time, config.LUNCH_START, config.LUNCH_END)


def _has_block_overlap(conn, instructor_id, block_date, start_time, end_time):
    rows = conn.execute(
        """
        SELECT id FROM instructor_blocks
        WHERE instructor_id = ? AND block_date = ?
          AND start_time < ? AND end_time > ?
        """,
        (instructor_id, block_date, end_time, start_time),
    ).fetchall()
    return len(rows) > 0


def _validate_iso_date(value, label="date"):
    """Validate YYYY-MM-DD date string; return (clean_str, error_msg)."""
    clean = (value or "").strip() if isinstance(value, str) else ""
    if not clean:
        return None, f"Invalid {label} (expected YYYY-MM-DD)"
    try:
        date.fromisoformat(clean)
    except ValueError:
        return None, f"Invalid {label} (expected YYYY-MM-DD)"
    return clean, None


def _validate_hhmm(value, label="time"):
    """Validate HH:MM 24-hour time string; return (clean_str, error_msg)."""
    clean = (value or "").strip() if isinstance(value, str) else ""
    if len(clean) != 5 or clean[2] != ":":
        return None, f"Invalid {label} (expected HH:MM)"
    try:
        datetime.strptime(clean, "%H:%M")
    except ValueError:
        return None, f"Invalid {label} (expected HH:MM)"
    return clean, None


def _has_overlap(conn, column, entity_id, lesson_date, start_time, end_time, exclude_lesson_id=None):
    # Only 'cancelled' and 'needs_reschedule' free the slot; 'cancelled_late', 'booked', 'completed', 'reassigned' block it.
    params = (entity_id, lesson_date, exclude_lesson_id, exclude_lesson_id, end_time, start_time)
    if column == "instructor_id":
        rows = conn.execute(
            """
            SELECT id FROM lessons
            WHERE instructor_id = ? AND lesson_date = ? AND status NOT IN ('cancelled', 'needs_reschedule')
              AND (? IS NULL OR id != ?) AND start_time < ? AND end_time > ?
            """,
            params,
        ).fetchall()
    elif column == "vehicle_id":
        rows = conn.execute(
            """
            SELECT id FROM lessons
            WHERE vehicle_id = ? AND lesson_date = ? AND status NOT IN ('cancelled', 'needs_reschedule')
              AND (? IS NULL OR id != ?) AND start_time < ? AND end_time > ?
            """,
            params,
        ).fetchall()
    elif column == "learner_id":
        rows = conn.execute(
            """
            SELECT id FROM lessons
            WHERE learner_id = ? AND lesson_date = ? AND status NOT IN ('cancelled', 'needs_reschedule')
              AND (? IS NULL OR id != ?) AND start_time < ? AND end_time > ?
            """,
            params,
        ).fetchall()
    else:
        raise ValueError(f"Unsupported overlap column: {column}")
    return len(rows) > 0


def book_lesson(
    conn,
    actor_id,
    learner_id,
    instructor_id,
    vehicle_id,
    lesson_date,
    start_time,
    lesson_type="driving",
    prefer_female_only=False,
    clock=None,
):
    """Book a single lesson in one transaction with hour, shift, gender, and overlap checks."""
    clean_date, date_err = _validate_iso_date(lesson_date, "lesson date")
    if date_err:
        return {"ok": False, "status": 400, "error": date_err}
    lesson_date = clean_date

    learner = conn.execute(
        """
        SELECT l.*, c.lesson_minutes, c.vehicle_type AS course_vehicle_type,
               c.total_lessons AS course_total_lessons,
               c.extra_lesson_rate_paise, c.name AS course_name
        FROM learners l
        JOIN courses c ON c.id = l.course_id
        WHERE l.id = ?
        """,
        (learner_id,),
    ).fetchone()
    if learner is None:
        return {"ok": False, "status": 404, "error": "Learner not found"}

    raw_lt = (lesson_type or "").strip().lower() if isinstance(lesson_type, str) else ""
    if not raw_lt:
        lesson_type = "refresher" if learner["course_total_lessons"] is None else "driving"
    elif raw_lt not in ("trial", "driving", "simulator", "refresher", "extra"):
        return {"ok": False, "status": 400, "error": "Invalid lesson type"}
    elif raw_lt == "trial":
        return {"ok": False, "status": 400, "error": "Trial lessons must be booked from enquiries"}
    elif learner["course_total_lessons"] is None and raw_lt not in ("refresher", "extra"):
        return {"ok": False, "status": 400, "error": "Refresher learners can book only refresher or extra lessons"}
    elif learner["course_total_lessons"] is not None and raw_lt == "refresher":
        return {"ok": False, "status": 400, "error": "Refresher lesson type is allowed only for Refresher courses"}
    else:
        lesson_type = raw_lt

    if learner["assigned_instructor_id"] is None:
        return {
            "ok": False,
            "status": 409,
            "error": "An instructor must be assigned before booking the learner's first lesson",
        }

    instructor, inst_err = _get_active_instructor(conn, instructor_id)
    if inst_err:
        return inst_err

    if (prefer_female_only or learner["prefer_female_instructor"]) and instructor["gender"] != "female":
        return {"ok": False, "status": 409, "error": "Female instructor required for this booking"}

    vehicle = conn.execute(
        "SELECT id, vehicle_type, status FROM vehicles WHERE id = ?",
        (vehicle_id,),
    ).fetchone()
    if vehicle is None or vehicle["status"] != "active":
        return {"ok": False, "status": 409, "error": "Vehicle is not available"}

    allowed_types = _allowed_vehicle_types_for_learner(
        learner["course_name"], learner["course_vehicle_type"], learner["preferred_vehicle_type"]
    )
    if vehicle["vehicle_type"] not in allowed_types:
        return {"ok": False, "status": 409, "error": "Vehicle type does not match course or chosen category"}
    if not _instructor_teaches_category(conn, instructor_id, vehicle["vehicle_type"]):
        return {"ok": False, "status": 409, "error": "Instructor does not teach this vehicle category"}

    end_time, time_err = _validate_time_range(start_time, learner["lesson_minutes"])
    if time_err:
        return {"ok": False, "status": 400, "error": time_err}
    if not _check_operating_hours(start_time, end_time):
        return {
            "ok": False,
            "status": 409,
            "error": f"Lesson must be within {config.OPERATING_START} to {config.OPERATING_END}",
        }

    if _overlaps_fixed_lunch(start_time, end_time):
        return {
            "ok": False,
            "status": 409,
            "error": f"Lesson cannot overlap lunch break ({config.LUNCH_START} to {config.LUNCH_END})",
        }

    try:
        if _is_instructor_on_approved_leave(conn, instructor_id, lesson_date):
            return {"ok": False, "status": 409, "error": "Instructor is on approved leave on this date"}
        if _has_block_overlap(conn, instructor_id, lesson_date, start_time, end_time):
            return {"ok": False, "status": 409, "error": "Instructor is blocked for lunch or unavailable in this slot"}
        if _has_overlap(conn, "instructor_id", instructor_id, lesson_date, start_time, end_time):
            return {"ok": False, "status": 409, "error": "Instructor already booked in this slot"}
        if _has_overlap(conn, "vehicle_id", vehicle_id, lesson_date, start_time, end_time):
            return {"ok": False, "status": 409, "error": "Vehicle already booked in this slot"}
        if _has_overlap(conn, "learner_id", learner_id, lesson_date, start_time, end_time):
            return {"ok": False, "status": 409, "error": "Learner already booked in this slot"}

        is_extra = 0
        extra_fee_paise = 0
        actual_type = lesson_type
        decrement_count = False
        if lesson_type == "extra":
            is_extra = 1
            extra_fee_paise = int(learner["extra_lesson_rate_paise"])
        elif lesson_type in ("driving", "simulator") and learner["remaining_lessons"] is not None:
            if learner["remaining_lessons"] <= 0:
                actual_type = "extra"
                is_extra = 1
                extra_fee_paise = int(learner["extra_lesson_rate_paise"])
            else:
                decrement_count = True

        cursor = conn.execute(
            """
            INSERT INTO lessons (
                learner_id, instructor_id, vehicle_id, lesson_type,
                lesson_date, start_time, end_time, status, is_extra
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, 'booked', ?)
            """,
            (learner_id, instructor_id, vehicle_id, actual_type, lesson_date, start_time, end_time, is_extra),
        )
        lesson_id = cursor.lastrowid
        if decrement_count:
            conn.execute(
                "UPDATE learners SET remaining_lessons = remaining_lessons - 1 WHERE id = ?",
                (learner_id,),
            )

        extra_note = f" extra_fee={extra_fee_paise // 100}" if is_extra else ""
        log_activity(
            conn,
            actor_id,
            "book_lesson",
            f"lesson_id={lesson_id} learner_id={learner_id} instructor_id={instructor_id} vehicle_id={vehicle_id} type={actual_type} {lesson_date} {start_time}-{end_time}{extra_note}",
            clock=clock,
        )
        conn.commit()
    except Exception:
        conn.rollback()
        raise

    lesson = dict(conn.execute("SELECT * FROM lessons WHERE id = ?", (lesson_id,)).fetchone())
    result = {"ok": True, "status": 200, "lesson": lesson}
    if is_extra:
        result["extra_fee_paise"] = extra_fee_paise
        result["extra_fee"] = extra_fee_paise // 100
    return result


def cancel_lesson(conn, actor_id, lesson_id, now=None, clock=None):
    """Cancel a booked lesson; >=3h ahead restores count and frees slot, <3h keeps both."""
    if now is not None:
        current_dt = now.replace(tzinfo=IST) if now.tzinfo is None else now.astimezone(IST)
    else:
        current_dt = now_ist(clock)
    lesson = conn.execute("SELECT * FROM lessons WHERE id = ?", (lesson_id,)).fetchone()
    if lesson is None:
        return {"ok": False, "status": 404, "error": "Lesson not found"}
    if lesson["status"] != "booked":
        return {"ok": False, "status": 409, "error": "Only booked lessons can be cancelled"}

    start_dt = datetime.strptime(
        f"{lesson['lesson_date']} {lesson['start_time']}", "%Y-%m-%d %H:%M"
    ).replace(tzinfo=IST)
    restore_count = False

    if (start_dt - current_dt) >= timedelta(hours=3):
        new_status = "cancelled"
        if lesson["is_extra"] == 0 and lesson["lesson_type"] in ("driving", "simulator"):
            learner = conn.execute(
                "SELECT remaining_lessons FROM learners WHERE id = ?",
                (lesson["learner_id"],),
            ).fetchone()
            if learner is not None and learner["remaining_lessons"] is not None:
                restore_count = True
    else:
        new_status = "cancelled_late"

    try:
        conn.execute(
            "UPDATE lessons SET status = ? WHERE id = ?",
            (new_status, lesson_id),
        )
        if restore_count:
            conn.execute(
                "UPDATE learners SET remaining_lessons = remaining_lessons + 1 WHERE id = ?",
                (lesson["learner_id"],),
            )
        log_activity(
            conn,
            actor_id,
            "cancel_lesson",
            f"lesson_id={lesson_id} status={new_status} restored={restore_count}",
            clock=clock,
        )
        conn.commit()
    except Exception:
        conn.rollback()
        raise

    updated = dict(conn.execute("SELECT * FROM lessons WHERE id = ?", (lesson_id,)).fetchone())
    return {"ok": True, "status": 200, "lesson": updated, "restored": restore_count}


VEHICLE_MAINTENANCE_REASONS = (
    "breakdown",
    "scheduled_service",
    "insurance_complaint",
    "accident",
    "other",
)

MAINTENANCE_REASON_LABELS = {
    "breakdown": "Breakdown",
    "scheduled_service": "Scheduled Service",
    "insurance_complaint": "Insurance Complaint",
    "accident": "Accident",
    "other": "Other",
}


def report_vehicle_breakdown(
    conn,
    actor_id,
    vehicle_id,
    incident_date,
    incident_time,
    notes="",
    reason="breakdown",
    clock=None,
):
    """Mark a vehicle maintenance and reassign its booked lessons for the day atomically."""
    clean_date, date_err = _validate_iso_date(incident_date, "incident date")
    if date_err:
        return {"ok": False, "status": 400, "error": date_err}
    clean_time, time_err = _validate_hhmm(incident_time, "incident time")
    if time_err:
        return {"ok": False, "status": 400, "error": time_err}
    incident_date = clean_date
    incident_time = clean_time

    vehicle = conn.execute("SELECT * FROM vehicles WHERE id = ?", (vehicle_id,)).fetchone()
    if vehicle is None:
        return {"ok": False, "status": 404, "error": "Vehicle not found"}

    clean_reason = (reason or "breakdown").strip().lower()
    if clean_reason not in VEHICLE_MAINTENANCE_REASONS:
        return {"ok": False, "status": 400, "error": "Invalid maintenance reason"}
    clean_notes = (notes or "").strip() or None

    try:
        conn.execute(
            """
            UPDATE vehicles
            SET status = 'maintenance', maintenance_reason = ?, maintenance_notes = ?
            WHERE id = ?
            """,
            (clean_reason, clean_notes, vehicle_id),
        )
        booked_lessons = conn.execute(
            """
            SELECT * FROM lessons
            WHERE vehicle_id = ? AND lesson_date = ? AND status = 'booked'
            ORDER BY start_time, id
            """,
            (vehicle_id, incident_date),
        ).fetchall()

        backup_vehicles = conn.execute(
            """
            SELECT id, label FROM vehicles
            WHERE vehicle_type = ? AND status = 'active' AND id != ?
            ORDER BY id
            """,
            (vehicle["vehicle_type"], vehicle_id),
        ).fetchall()

        reassignments = []
        unmatched = []
        for lesson in booked_lessons:
            chosen_id = None
            for candidate in backup_vehicles:
                if not _has_overlap(
                    conn,
                    "vehicle_id",
                    candidate["id"],
                    incident_date,
                    lesson["start_time"],
                    lesson["end_time"],
                    exclude_lesson_id=lesson["id"],
                ):
                    chosen_id = candidate["id"]
                    break
            if chosen_id is None:
                unmatched.append(
                    {
                        "lesson_id": lesson["id"],
                        "start_time": lesson["start_time"],
                        "end_time": lesson["end_time"],
                    }
                )
            else:
                # D-3: update vehicle_id and keep status 'booked'
                conn.execute(
                    "UPDATE lessons SET vehicle_id = ? WHERE id = ?",
                    (chosen_id, lesson["id"]),
                )
                reassignments.append(
                    {"lesson_id": lesson["id"], "new_vehicle_id": chosen_id}
                )

        if unmatched:
            conn.rollback()
            return {
                "ok": False,
                "status": 409,
                "error": "No free backup vehicle for all affected lessons",
                "unmatched_lessons": unmatched,
            }

        first_lesson_id = reassignments[0]["lesson_id"] if reassignments else None
        first_backup_id = reassignments[0]["new_vehicle_id"] if reassignments else None
        conn.execute(
            """
            INSERT INTO vehicle_incidents (
                vehicle_id, incident_date, incident_time,
                matched_lesson_id, reassigned_to_vehicle_id, notes
            )
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (vehicle_id, incident_date, incident_time, first_lesson_id, first_backup_id, notes),
        )
        log_activity(
            conn,
            actor_id,
            "vehicle_breakdown",
            f"vehicle_id={vehicle_id} date={incident_date} time={incident_time} reassigned={len(reassignments)}",
            clock=clock,
        )
        conn.commit()
    except Exception:
        conn.rollback()
        raise

    return {
        "ok": True,
        "status": 200,
        "vehicle_id": vehicle_id,
        "new_status": "maintenance",
        "maintenance_reason": clean_reason,
        "reassignments": reassignments,
    }


def reactivate_vehicle(conn, actor_id, vehicle_id, clock=None):
    """Return a vehicle from maintenance back to active status."""
    vehicle = conn.execute("SELECT id, label, status FROM vehicles WHERE id = ?", (vehicle_id,)).fetchone()
    if vehicle is None:
        return {"ok": False, "status": 404, "error": "Vehicle not found"}
    try:
        conn.execute(
            "UPDATE vehicles SET status = 'active', maintenance_reason = NULL, maintenance_notes = NULL WHERE id = ?",
            (vehicle_id,),
        )
        log_activity(
            conn,
            actor_id,
            "vehicle_reactivated",
            f"vehicle_id={vehicle_id} label={vehicle['label']}",
            clock=clock,
        )
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    return {"ok": True, "status": 200, "vehicle_id": vehicle_id}


ALLOWED_STAGE_TRANSITIONS = {
    "enrolled": ("docs_collected",),
    "docs_collected": ("ll_issued",),
    "ll_issued": ("ready_for_test",),
    "ready_for_test": ("passed", "failed"),
    "failed": ("ready_for_test",),
    "passed": (),
}


def advance_rto_stage(conn, actor_id, learner_id, new_stage, ll_number=None, ll_issue_date=None, test_date=None, clock=None):
    """Advance learner RTO stage following REQ-RTO-01 and D-14 in one transaction."""
    learner = conn.execute("SELECT * FROM learners WHERE id = ?", (learner_id,)).fetchone()
    if learner is None:
        return {"ok": False, "status": 404, "error": "Learner not found"}

    current_stage = learner["stage"]
    allowed = ALLOWED_STAGE_TRANSITIONS.get(current_stage, ())
    if new_stage not in allowed:
        return {
            "ok": False,
            "status": 409,
            "error": f"Invalid stage transition from {current_stage} to {new_stage}",
        }

    ll_num_clean = (ll_number.strip() or None) if isinstance(ll_number, str) else ll_number
    ll_date_clean = (ll_issue_date.strip() or None) if isinstance(ll_issue_date, str) else ll_issue_date
    test_date_clean = (test_date.strip() or None) if isinstance(test_date, str) else test_date

    if ll_date_clean is not None:
        try:
            date.fromisoformat(ll_date_clean)
        except ValueError:
            return {"ok": False, "status": 400, "error": "Invalid LL issue date (expected YYYY-MM-DD)"}

    if test_date_clean is not None:
        try:
            test_dt = date.fromisoformat(test_date_clean)
        except ValueError:
            return {"ok": False, "status": 400, "error": "Invalid test date (expected YYYY-MM-DD)"}
        effective_issue = ll_date_clean or learner["ll_issue_date"]
        if not effective_issue:
            return {"ok": False, "status": 400, "error": "LL issue date is required before setting a test date"}
        try:
            issue_dt = date.fromisoformat(effective_issue)
        except ValueError:
            return {"ok": False, "status": 400, "error": "Invalid LL issue date on learner record"}
        if test_dt < issue_dt + timedelta(days=30):
            return {"ok": False, "status": 400, "error": "Test date must be at least 30 days after LL issue date"}

    try:
        conn.execute(
            """
            UPDATE learners
            SET stage = ?,
                ll_number = COALESCE(?, ll_number),
                ll_issue_date = COALESCE(?, ll_issue_date),
                test_date = COALESCE(?, test_date)
            WHERE id = ?
            """,
            (new_stage, ll_num_clean, ll_date_clean, test_date_clean, learner_id),
        )
        log_activity(
            conn,
            actor_id,
            "rto_stage_change",
            f"learner_id={learner_id} {current_stage}->{new_stage}",
            clock=clock,
        )
        conn.commit()
    except sqlite3.IntegrityError:
        conn.rollback()
        return {"ok": False, "status": 409, "error": "LL number already belongs to another learner"}
    except Exception:
        conn.rollback()
        raise

    updated = dict(conn.execute("SELECT * FROM learners WHERE id = ?", (learner_id,)).fetchone())
    return {"ok": True, "status": 200, "learner": updated}


def ll_test_eligible_date(ll_issue_date_str):
    """Return YYYY-MM-DD equal to ll_issue_date + 30 days."""
    issue = date.fromisoformat(ll_issue_date_str)
    return (issue + timedelta(days=30)).isoformat()


def ll_expiry_date(ll_issue_date_str):
    """Return YYYY-MM-DD equal to ll_issue_date + 180 days."""
    issue = date.fromisoformat(ll_issue_date_str)
    return (issue + timedelta(days=180)).isoformat()


def ll_expiry_status(ll_issue_date_str, today=None):
    """Return expiry date, days remaining, and warning flag (<= 14 days remaining)."""
    current = today if today is not None else today_ist()
    if isinstance(current, str):
        current = date.fromisoformat(current)
    expiry = date.fromisoformat(ll_expiry_date(ll_issue_date_str))
    days_remaining = (expiry - current).days
    return {
        "ll_issue_date": ll_issue_date_str,
        "test_eligible_date": ll_test_eligible_date(ll_issue_date_str),
        "expiry_date": expiry.isoformat(),
        "days_remaining": days_remaining,
        "warning": days_remaining <= 14,
    }


def match_and_record_challan(conn, actor_id, vehicle_id, challan_date, challan_time, amount_paise, clock=None):
    """Match a challan to booked/completed lessons covering [start_time, end_time) in integer paise."""
    clean_date, date_err = _validate_iso_date(challan_date, "challan date")
    if date_err:
        return {"ok": False, "status": 400, "error": date_err}
    clean_time, time_err = _validate_hhmm(challan_time, "challan time")
    if time_err:
        return {"ok": False, "status": 400, "error": time_err}
    challan_date = clean_date
    challan_time = clean_time

    if isinstance(amount_paise, (bool, float)):
        return {"ok": False, "status": 400, "error": "Challan amount must be integer paise"}
    try:
        amt_val = int(amount_paise)
    except (TypeError, ValueError):
        return {"ok": False, "status": 400, "error": "Invalid challan amount"}
    if amt_val < 0:
        return {"ok": False, "status": 400, "error": "Challan amount cannot be negative"}

    vehicle = conn.execute("SELECT id FROM vehicles WHERE id = ?", (vehicle_id,)).fetchone()
    if vehicle is None:
        return {"ok": False, "status": 404, "error": "Vehicle not found"}

    matches = conn.execute(
        """
        SELECT id, learner_id, instructor_id, vehicle_id, lesson_date, start_time, end_time
        FROM lessons
        WHERE vehicle_id = ? AND lesson_date = ?
          AND start_time <= ? AND ? < end_time
          AND status IN ('booked', 'completed')
        ORDER BY id
        """,
        (vehicle_id, challan_date, challan_time, challan_time),
    ).fetchall()

    matched_lesson_id = matches[0]["id"] if len(matches) == 1 else None
    if len(matches) == 1:
        match_status = "matched"
        flagged = False
    elif len(matches) == 0:
        match_status = "no match"
        flagged = False
    else:
        match_status = "multiple"
        flagged = True

    db_match_status = "unmatched" if match_status == "no match" else match_status
    try:
        cursor = conn.execute(
            """
            INSERT INTO challans (vehicle_id, challan_date, challan_time, amount_paise, matched_lesson_id, match_status)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (vehicle_id, challan_date, challan_time, amt_val, matched_lesson_id, db_match_status),
        )
        challan_id = cursor.lastrowid
        log_activity(
            conn,
            actor_id,
            "record_challan",
            f"challan_id={challan_id} vehicle_id={vehicle_id} {challan_date} {challan_time} status={match_status}",
            clock=clock,
        )
        conn.commit()
    except Exception:
        conn.rollback()
        raise

    result = {
        "ok": True,
        "status": 200,
        "challan_id": challan_id,
        "match_status": match_status,
        "matched_lesson_id": matched_lesson_id,
        "flagged_for_owner": flagged,
        "matches": [dict(m) for m in matches],
    }
    if len(matches) == 1:
        result["learner_id"] = matches[0]["learner_id"]
        result["instructor_id"] = matches[0]["instructor_id"]
    return result


METHOD_LABELS = {
    "cash": "Cash",
    "card": "Card",
    "upi": "UPI",
    "razorpay": "Razorpay",
}


def to_paise(rupees_value):
    """Convert a rupee amount (str, int, Decimal, or float) to exact integer paise (D-31)."""
    if rupees_value is None or rupees_value == "":
        return 0
    dec = Decimal(str(rupees_value).strip()) * Decimal(100)
    return int(dec.quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def rupees(paise):
    """Format integer paise as ₹X.XX string with two decimal places (D-31)."""
    val = int(paise or 0)
    sign = "-" if val < 0 else ""
    abs_val = abs(val)
    return f"{sign}₹{abs_val // 100}.{abs_val % 100:02d}"


def compute_gst_paise(school_fee_paise):
    """Extract GST included in an 18%-GST-inclusive school fee portion (D-63): fee - ((fee * 100 + 59) // 118)."""
    fee = int(school_fee_paise)
    base = (fee * 100 + 59) // 118
    return fee - base


def compute_bill(school_fee_paise, govt_rto_fee_paise=0):
    """Extract base and 18% GST from GST-inclusive school_fee_paise (D-63); govt RTO has no GST."""
    fee_val = int(school_fee_paise)
    govt_val = int(govt_rto_fee_paise)
    base_val = (fee_val * 100 + 59) // 118
    gst_val = fee_val - base_val
    total_due = base_val + gst_val + govt_val
    return {
        "school_fee_paise": base_val,
        "gst_amount_paise": gst_val,
        "govt_rto_fee_paise": govt_val,
        "total_due_paise": total_due,
    }


def _compute_learner_due_and_paid(conn, learner_id):
    """Compute D-77 total_due_paise (course/refresher + non-cancelled extra + govt RTO) and total_paid_paise."""
    learner = conn.execute(
        """
        SELECT l.id, c.name AS course_name, c.fee_paise, c.total_lessons, c.extra_lesson_rate_paise
        FROM learners l
        JOIN courses c ON c.id = l.course_id
        WHERE l.id = ?
        """,
        (learner_id,),
    ).fetchone()
    if learner is None:
        return None

    if learner["total_lessons"] is None:
        # Refresher (no fixed lesson count): every non-cancelled lesson (booked/completed/cancelled_late/reassigned) is billed at courses.fee_paise.
        ref_count = conn.execute(
            """
            SELECT COUNT(*) FROM lessons
            WHERE learner_id = ? AND lesson_type IN ('refresher', 'extra')
              AND status IN ('booked', 'completed', 'cancelled_late', 'reassigned')
            """,
            (learner_id,),
        ).fetchone()[0]
        school_due = int(learner["fee_paise"]) * int(ref_count)
    else:
        extra_count = conn.execute(
            """
            SELECT COUNT(*) FROM lessons
            WHERE learner_id = ? AND is_extra = 1 AND status != 'cancelled'
            """,
            (learner_id,),
        ).fetchone()[0]
        school_due = int(learner["fee_paise"]) + int(extra_count) * int(learner["extra_lesson_rate_paise"])

    totals = conn.execute(
        """
        SELECT COALESCE(SUM(govt_rto_fee_paise), 0) AS govt_sum,
               COALESCE(SUM(amount_paid_paise), 0) AS paid_sum
        FROM payments
        WHERE learner_id = ?
        """,
        (learner_id,),
    ).fetchone()
    govt_sum = int(totals["govt_sum"])
    paid_sum = int(totals["paid_sum"])
    total_due = school_due + govt_sum
    return {
        "school_due_paise": school_due,
        "govt_rto_sum_paise": govt_sum,
        "total_due_paise": total_due,
        "total_paid_paise": paid_sum,
        "balance_due_paise": total_due - paid_sum,
    }


def _next_receipt_no(conn, paid_date_str):
    ymd = paid_date_str.replace("-", "")
    prefix = f"FG-{ymd}-"
    row = conn.execute(
        """
        SELECT receipt_no FROM payments
        WHERE receipt_no LIKE ?
        ORDER BY receipt_no DESC
        LIMIT 1
        """,
        (f"{prefix}%",),
    ).fetchone()
    if row is None:
        seq = 1
    else:
        seq = int(row["receipt_no"].split("-")[-1]) + 1
    return f"{prefix}{seq:04d}"


def record_payment(
    conn,
    actor_id,
    learner_id,
    school_fee_paise,
    govt_rto_fee_paise,
    amount_paid_paise,
    method="cash",
    paid_date=None,
    clock=None,
):
    """Record a split-fee payment in integer paise with unique FG-YYYYMMDD-NNNN receipt number."""
    if method == "razorpay" and not config.ONLINE_PAYMENTS_ENABLED:
        return {"ok": False, "status": 409, "error": "Online payments are disabled"}
    if method not in METHOD_LABELS:
        return {"ok": False, "status": 409, "error": "Unsupported payment method"}
    for field_label, raw_val in (
        ("school_fee_paise", school_fee_paise),
        ("govt_rto_fee_paise", govt_rto_fee_paise),
        ("amount_paid_paise", amount_paid_paise),
    ):
        if raw_val is None or isinstance(raw_val, (bool, float)):
            return {"ok": False, "status": 400, "error": f"{field_label} must be an integer"}
        try:
            int_val = int(raw_val)
        except (TypeError, ValueError):
            return {"ok": False, "status": 400, "error": f"{field_label} must be an integer"}
        if int_val < 0 or (field_label == "amount_paid_paise" and int_val <= 0):
            return {"ok": False, "status": 400, "error": "Payment amounts cannot be negative and amount paid must be greater than 0"}

    learner = conn.execute("SELECT id FROM learners WHERE id = ?", (learner_id,)).fetchone()
    if learner is None:
        return {"ok": False, "status": 404, "error": "Learner not found"}

    paid_date_str = paid_date if paid_date is not None else today_ist(clock)
    bill = compute_bill(int(school_fee_paise), int(govt_rto_fee_paise))
    paid_val = int(amount_paid_paise)
    expected_total = bill["school_fee_paise"] + bill["gst_amount_paise"] + bill["govt_rto_fee_paise"]
    if paid_val != expected_total:
        return {
            "ok": False,
            "status": 400,
            "error": (
                f"Amount paid ({rupees(paid_val)}) must equal school fee ({rupees(int(school_fee_paise))}) "
                f"plus government RTO fee ({rupees(int(govt_rto_fee_paise))})"
            ),
        }

    try:
        due_state = _compute_learner_due_and_paid(conn, learner_id)
        new_total_due = due_state["total_due_paise"] + bill["govt_rto_fee_paise"]
        new_total_paid = due_state["total_paid_paise"] + paid_val
        if new_total_paid > new_total_due:
            max_allowed = max(0, new_total_due - due_state["total_paid_paise"])
            return {
                "ok": False,
                "status": 400,
                "error": f"Payment exceeds learner balance due (maximum school fee allowed: {rupees(max_allowed - bill['govt_rto_fee_paise'])})",
            }

        receipt_no = _next_receipt_no(conn, paid_date_str)
        cursor = conn.execute(
            """
            INSERT INTO payments (
                learner_id, receipt_no, school_fee_paise, gst_amount_paise, govt_rto_fee_paise,
                amount_paid_paise, method, recorded_by, paid_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                learner_id,
                receipt_no,
                bill["school_fee_paise"],
                bill["gst_amount_paise"],
                bill["govt_rto_fee_paise"],
                paid_val,
                method,
                actor_id,
                paid_date_str,
            ),
        )
        payment_id = cursor.lastrowid
        log_activity(
            conn,
            actor_id,
            "record_payment",
            f"payment_id={payment_id} receipt_no={receipt_no} learner_id={learner_id} method={method} amount_paid_paise={paid_val}",
            clock=clock,
        )
        conn.commit()
    except Exception:
        conn.rollback()
        raise

    payment = dict(conn.execute("SELECT * FROM payments WHERE id = ?", (payment_id,)).fetchone())
    payment["method_label"] = METHOD_LABELS.get(payment["method"], payment["method"])
    return {"ok": True, "status": 200, "payment": payment}


def get_learner_payment_history(conn, learner_id):
    """Return a learner's payments with Cash labels and D-77 balance due in exact integer paise."""
    due_state = _compute_learner_due_and_paid(conn, learner_id)
    if due_state is None:
        return None
    rows = conn.execute(
        "SELECT * FROM payments WHERE learner_id = ? ORDER BY paid_at DESC, id DESC",
        (learner_id,),
    ).fetchall()
    payments = []
    for row in rows:
        item = dict(row)
        item["method_label"] = METHOD_LABELS.get(item["method"], item["method"])
        item["row_total_due_paise"] = (
            int(item["school_fee_paise"]) + int(item["gst_amount_paise"]) + int(item["govt_rto_fee_paise"])
        )
        payments.append(item)
    return {
        "learner_id": learner_id,
        "payments": payments,
        "total_due_paise": due_state["total_due_paise"],
        "total_paid_paise": due_state["total_paid_paise"],
        "balance_due_paise": due_state["balance_due_paise"],
    }


def calculate_instructor_payout(conn, instructor_id, year_month):
    """Compute payout = (total_minutes * hourly_rate_paise + 30) // 60 for YYYY-MM. Missing rate returns 409."""
    instructor = conn.execute(
        """
        SELECT u.id, u.name, i.hourly_rate_paise
        FROM users u
        JOIN instructors i ON i.user_id = u.id
        WHERE u.id = ? AND u.role = 'instructor'
        """,
        (instructor_id,),
    ).fetchone()
    if instructor is None:
        return {"ok": False, "status": 404, "error": "Instructor not found"}
    if instructor["hourly_rate_paise"] is None:
        return {"ok": False, "status": 409, "error": "Instructor hourly rate is missing"}

    lessons = conn.execute(
        """
        SELECT start_time, end_time FROM lessons
        WHERE instructor_id = ? AND status = 'completed'
          AND lesson_date LIKE ?
        """,
        (instructor_id, f"{year_month}-%"),
    ).fetchall()
    total_minutes = sum(_to_minutes(row["end_time"]) - _to_minutes(row["start_time"]) for row in lessons)
    rate_paise = int(instructor["hourly_rate_paise"])
    payout_paise = (total_minutes * rate_paise + 30) // 60
    hours = round(total_minutes / 60.0, 2)
    return {
        "ok": True,
        "status": 200,
        "instructor_id": instructor_id,
        "month": year_month,
        "completed_lessons": len(lessons),
        "total_minutes": total_minutes,
        "hours": hours,
        "hourly_rate_paise": rate_paise,
        "payout_paise": payout_paise,
    }


def _accumulate_vehicle_costs(lesson_rows):
    """Aggregate completed lesson duration and integer-paise instructor cost per vehicle."""
    by_vehicle = {}
    for row in lesson_rows:
        vid = row["vehicle_id"]
        if vid not in by_vehicle:
            by_vehicle[vid] = {
                "vehicle_id": vid,
                "label": row["label"],
                "total_minutes": 0,
                "hours": 0.0,
                "cost_paise": 0,
                "missing_rate_lessons": 0,
            }
        dur_min = _to_minutes(row["end_time"]) - _to_minutes(row["start_time"])
        by_vehicle[vid]["total_minutes"] += dur_min
        if row["hourly_rate_paise"] is None:
            by_vehicle[vid]["missing_rate_lessons"] += 1
        else:
            rate_paise = int(row["hourly_rate_paise"])
            by_vehicle[vid]["cost_paise"] += (dur_min * rate_paise + 30) // 60

    cost_per_car = []
    for entry in by_vehicle.values():
        entry["hours"] = round(entry["total_minutes"] / 60.0, 2)
        cost_per_car.append(entry)
    return cost_per_car


def get_owner_monthly_summary(conn, year_month):
    """Return income per course (integer paise) and completed-lesson cost per car (integer paise) for YYYY-MM."""
    income_rows = conn.execute(
        """
        SELECT c.name AS course_name,
               SUM(p.school_fee_paise) AS school_fee_paise,
               SUM(p.gst_amount_paise) AS gst_amount_paise,
               SUM(p.govt_rto_fee_paise) AS govt_rto_fee_paise,
               SUM(p.amount_paid_paise) AS total_paid_paise
        FROM payments p
        JOIN learners l ON l.id = p.learner_id
        JOIN courses c ON c.id = l.course_id
        WHERE p.paid_at LIKE ?
        GROUP BY c.id, c.name
        ORDER BY c.name
        """,
        (f"{year_month}-%",),
    ).fetchall()

    lesson_rows = conn.execute(
        """
        SELECT v.id AS vehicle_id, v.label, les.start_time, les.end_time, i.hourly_rate_paise
        FROM lessons les
        JOIN vehicles v ON v.id = les.vehicle_id
        JOIN instructors i ON i.user_id = les.instructor_id
        WHERE v.vehicle_type = 'car' AND les.status = 'completed'
          AND les.lesson_date LIKE ?
        ORDER BY v.id, les.id
        """,
        (f"{year_month}-%",),
    ).fetchall()

    cost_per_car = _accumulate_vehicle_costs(lesson_rows)
    cost_per_vehicle = get_vehicle_costs_summary(conn, f"{year_month}-01", f"{year_month}-31")
    total_vehicle_cost_paise = sum(int(r["total_cost_paise"] or 0) for r in cost_per_vehicle)

    return {
        "month": year_month,
        "income_per_course": [dict(row) for row in income_rows],
        "cost_per_car": cost_per_car,
        "cost_per_vehicle": cost_per_vehicle,
        "total_vehicle_cost_paise": total_vehicle_cost_paise,
    }


def create_backup(db_path, backups_dir=None, actor_id=None, clock=None):
    """Write a timestamped SQLite backup file into backups_dir and log activity."""
    src_path = Path(db_path)
    target_dir = Path(backups_dir) if backups_dir is not None else Path(config.BACKUPS_DIR)
    target_dir.mkdir(parents=True, exist_ok=True)
    ts = now_ist(clock).strftime("%Y%m%d-%H%M%S")
    dest_path = target_dir / f"firstgear-{ts}.db"
    suffix = 1
    while dest_path.exists():
        dest_path = target_dir / f"firstgear-{ts}-{suffix}.db"
        suffix += 1

    src_conn = sqlite3.connect(src_path)
    dest_conn = sqlite3.connect(dest_path)
    try:
        src_conn.backup(dest_conn)
        if actor_id is not None:
            src_conn.row_factory = sqlite3.Row
            log_activity(src_conn, actor_id, "backup_database", f"file={dest_path.name}", clock=clock)
            src_conn.commit()
    finally:
        dest_conn.close()
        src_conn.close()

    return {
        "ok": True,
        "status": 200,
        "filename": dest_path.name,
        "path": str(dest_path),
        "size_bytes": dest_path.stat().st_size,
    }


def list_backups(backups_dir=None):
    """Return metadata for backup files sorted newest first."""
    target_dir = Path(backups_dir) if backups_dir is not None else Path(config.BACKUPS_DIR)
    if not target_dir.exists():
        return []
    files = sorted(target_dir.glob("firstgear-*.db"), key=lambda p: p.name, reverse=True)
    items = []
    for f in files:
        stat = f.stat()
        items.append(
            {
                "filename": f.name,
                "size_bytes": stat.st_size,
                "modified_at": datetime.fromtimestamp(stat.st_mtime, tz=IST).strftime("%Y-%m-%d %H:%M:%S IST"),
            }
        )
    return items


def _parse_rate_paise(hourly_rate_paise=None, hourly_rate=None):
    """Parse integer paise rate from explicit paise or rupees string; return (value_or_none, error_msg)."""
    if hourly_rate_paise not in (None, ""):
        try:
            val = int(hourly_rate_paise)
        except (TypeError, ValueError):
            return None, "Invalid hourly rate"
        if val < 0:
            return None, "Hourly rate cannot be negative"
        return val, None
    if hourly_rate not in (None, ""):
        try:
            val = to_paise(hourly_rate)
        except ValueError:
            return None, "Invalid hourly rate"
        if val < 0:
            return None, "Hourly rate cannot be negative"
        return val, None
    return None, None


def _parse_categories(categories, default_when_none=None):
    """Normalize and validate instructor vehicle categories; return (list_or_none, error_msg)."""
    if categories is None:
        return list(default_when_none) if default_when_none is not None else None, None
    if isinstance(categories, str):
        raw_items = [c.strip().lower() for c in categories.split(",") if c.strip()]
    else:
        raw_items = [str(c).strip().lower() for c in categories if str(c).strip()]
    if not raw_items:
        return None, "At least one vehicle category is required for instructors"
    seen = []
    for c in raw_items:
        if c not in VALID_INSTRUCTOR_CATEGORIES:
            return None, f"Invalid vehicle category: {c}"
        if c not in seen:
            seen.append(c)
    return seen, None


def create_staff_account(
    conn,
    actor_id,
    name,
    phone,
    password,
    role,
    gender=None,
    hourly_rate=None,
    hourly_rate_paise=None,
    licence_no=None,
    joined_on=None,
    status="active",
    categories=None,
    clock=None,
):
    """Create an office_staff or instructor account (plus instructors & categories) and audit log."""
    name = (name or "").strip()
    phone = (phone or "").strip()
    password = password or ""
    role = (role or "").strip()
    gender, gender_ok = _normalise_gender(gender)

    if role not in ("office_staff", "instructor"):
        return {"ok": False, "status": 409, "error": "Role must be office_staff or instructor"}
    if not name or not phone or not password:
        return {"ok": False, "status": 409, "error": "Name, phone, and password are required"}
    if not gender_ok:
        return {"ok": False, "status": 400, "error": "Gender must be male, female, or other"}

    rate_paise, rate_err = _parse_rate_paise(hourly_rate_paise=hourly_rate_paise, hourly_rate=hourly_rate)
    if rate_err:
        return {"ok": False, "status": 400, "error": rate_err}

    clean_status = (status or "active").strip().lower()
    if role == "instructor" and clean_status not in ("active", "inactive"):
        return {"ok": False, "status": 400, "error": "Instructor status must be active or inactive"}

    clean_joined = today_ist(clock)
    if role == "instructor" and joined_on not in (None, ""):
        clean_joined, j_err = _validate_iso_date(joined_on, "joined date")
        if j_err:
            return {"ok": False, "status": 400, "error": j_err}

    cat_list = []
    if role == "instructor":
        cat_list, cat_err = _parse_categories(categories, default_when_none=("car",))
        if cat_err:
            return {"ok": False, "status": 400, "error": cat_err}

    existing = conn.execute("SELECT id FROM users WHERE phone = ?", (phone,)).fetchone()
    if existing is not None:
        return {"ok": False, "status": 409, "error": "Phone number is already registered"}

    clean_lic = None
    if role == "instructor":
        if licence_no is None:
            clean_lic = f"OPEN-LIC-{phone}"
        else:
            clean_lic = str(licence_no).strip()
            if not clean_lic:
                return {"ok": False, "status": 400, "error": "Licence number is required for instructors"}
        dup_lic = conn.execute("SELECT id FROM instructors WHERE licence_no = ?", (clean_lic,)).fetchone()
        if dup_lic is not None:
            return {"ok": False, "status": 409, "error": "Licence number is already registered"}

    pw_hash = generate_password_hash(password)
    try:
        cursor = conn.execute(
            """
            INSERT INTO users (name, phone, password_hash, role, gender)
            VALUES (?, ?, ?, ?, ?)
            """,
            (name, phone, pw_hash, role, gender),
        )
        user_id = cursor.lastrowid
        if role == "instructor":
            conn.execute(
                """
                INSERT INTO instructors (user_id, licence_no, joined_on, status, hourly_rate_paise)
                VALUES (?, ?, ?, ?, ?)
                """,
                (user_id, clean_lic, clean_joined, clean_status, rate_paise),
            )
            conn.executemany(
                "INSERT INTO instructor_categories (instructor_id, vehicle_type) VALUES (?, ?)",
                [(user_id, c) for c in cat_list],
            )
        log_activity(
            conn,
            actor_id,
            "create_staff",
            f"user_id={user_id} role={role} phone={phone}",
            clock=clock,
        )
        conn.commit()
    except sqlite3.IntegrityError:
        conn.rollback()
        return {"ok": False, "status": 409, "error": "Phone or licence number is already registered"}
    except Exception:
        conn.rollback()
        raise

    user = dict(
        conn.execute(
            """
            SELECT u.id, u.name, u.phone, u.role, u.gender,
                   i.licence_no, i.joined_on, i.status AS instructor_status, i.hourly_rate_paise
            FROM users u
            LEFT JOIN instructors i ON i.user_id = u.id
            WHERE u.id = ?
            """,
            (user_id,),
        ).fetchone()
    )
    return {"ok": True, "status": 200, "user": user}


def update_instructor_profile(
    conn,
    actor_id,
    instructor_user_id,
    name=None,
    phone=None,
    gender=None,
    hourly_rate=None,
    hourly_rate_paise=None,
    clear_rate=False,
    status=None,
    licence_no=None,
    categories=None,
    clock=None,
):
    """Edit instructor name, phone, gender, hourly_rate_paise, status, licence_no, and categories."""
    current = conn.execute(
        """
        SELECT u.id, u.name, u.phone, u.gender,
               i.licence_no, i.joined_on, i.status, i.hourly_rate_paise
        FROM users u
        JOIN instructors i ON i.user_id = u.id
        WHERE u.id = ? AND u.role = 'instructor'
        """,
        (instructor_user_id,),
    ).fetchone()
    if current is None:
        return {"ok": False, "status": 404, "error": "Instructor not found"}

    new_name = current["name"] if name is None else str(name).strip()
    if not new_name:
        return {"ok": False, "status": 400, "error": "Name is required"}

    new_phone = current["phone"] if phone is None else str(phone).strip()
    if not new_phone:
        return {"ok": False, "status": 400, "error": "Phone number is required"}
    dup_phone = conn.execute(
        "SELECT id FROM users WHERE phone = ? AND id != ?",
        (new_phone, instructor_user_id),
    ).fetchone()
    if dup_phone is not None:
        return {"ok": False, "status": 409, "error": "Phone number is already registered"}

    if gender is None:
        new_gender = current["gender"]
    else:
        new_gender, gender_ok = _normalise_gender(gender)
        if not gender_ok:
            return {"ok": False, "status": 400, "error": "Gender must be male, female, or other"}

    if clear_rate:
        new_rate = None
    elif hourly_rate_paise is not None or hourly_rate not in (None, ""):
        new_rate, rate_err = _parse_rate_paise(hourly_rate_paise=hourly_rate_paise, hourly_rate=hourly_rate)
        if rate_err:
            return {"ok": False, "status": 400, "error": rate_err}
    else:
        new_rate = current["hourly_rate_paise"]

    if status is None:
        new_status = current["status"]
    else:
        new_status = str(status).strip().lower()
        if new_status not in ("active", "inactive"):
            return {"ok": False, "status": 400, "error": "Instructor status must be active or inactive"}

    new_lic = current["licence_no"] if licence_no is None else str(licence_no).strip()
    if not new_lic:
        return {"ok": False, "status": 400, "error": "Licence number is required"}
    dup_lic = conn.execute(
        "SELECT id FROM instructors WHERE licence_no = ? AND user_id != ?",
        (new_lic, instructor_user_id),
    ).fetchone()
    if dup_lic is not None:
        return {"ok": False, "status": 409, "error": "Licence number is already registered"}

    cat_list, cat_err = _parse_categories(categories, default_when_none=None)
    if cat_err:
        return {"ok": False, "status": 400, "error": cat_err}

    try:
        conn.execute(
            "UPDATE users SET name = ?, phone = ?, gender = ? WHERE id = ?",
            (new_name, new_phone, new_gender, instructor_user_id),
        )
        conn.execute(
            "UPDATE instructors SET licence_no = ?, status = ?, hourly_rate_paise = ? WHERE user_id = ?",
            (new_lic, new_status, new_rate, instructor_user_id),
        )
        if cat_list is not None:
            conn.execute("DELETE FROM instructor_categories WHERE instructor_id = ?", (instructor_user_id,))
            conn.executemany(
                "INSERT INTO instructor_categories (instructor_id, vehicle_type) VALUES (?, ?)",
                [(instructor_user_id, c) for c in cat_list],
            )
        log_activity(
            conn,
            actor_id,
            "update_instructor",
            f"user_id={instructor_user_id} phone={new_phone} status={new_status} rate_paise={new_rate}",
            clock=clock,
        )
        conn.commit()
    except sqlite3.IntegrityError:
        conn.rollback()
        return {"ok": False, "status": 409, "error": "Phone or licence number is already registered"}
    except Exception:
        conn.rollback()
        raise

    updated = dict(
        conn.execute(
            """
            SELECT u.id, u.name, u.phone, u.role, u.gender,
                   i.licence_no, i.joined_on, i.status AS instructor_status, i.hourly_rate_paise
            FROM users u
            JOIN instructors i ON i.user_id = u.id
            WHERE u.id = ?
            """,
            (instructor_user_id,),
        ).fetchone()
    )
    return {"ok": True, "status": 200, "instructor": updated}


def get_linked_learner_ids_for_parent(conn, parent_user_id):
    """Return list of learner IDs linked to parent_user_id via guardians."""
    rows = conn.execute(
        "SELECT learner_id FROM guardians WHERE parent_user_id = ? ORDER BY learner_id",
        (parent_user_id,),
    ).fetchall()
    return [row["learner_id"] for row in rows]


def can_access_learner(conn, user, learner_id, allow_staff=True, allow_instructor=False):
    """Server-side authorization check for learner-scoped data (D-23)."""
    role = user["role"]
    if role == "owner":
        return True
    if role == "office_staff" and allow_staff:
        return True
    if role == "instructor" and allow_instructor:
        return True
    if role == "learner":
        row = conn.execute("SELECT user_id FROM learners WHERE id = ?", (learner_id,)).fetchone()
        return row is not None and row["user_id"] == user["id"]
    if role == "parent":
        row = conn.execute(
            "SELECT id FROM guardians WHERE parent_user_id = ? AND learner_id = ?",
            (user["id"], learner_id),
        ).fetchone()
        return row is not None
    return False


def get_primary_learner_id_for_user(conn, user):
    """Return the own learner id (for learner) or first linked learner id (for parent)."""
    if user["role"] == "learner":
        row = conn.execute("SELECT id FROM learners WHERE user_id = ? ORDER BY id LIMIT 1", (user["id"],)).fetchone()
        return row["id"] if row else None
    if user["role"] == "parent":
        row = conn.execute(
            "SELECT learner_id FROM guardians WHERE parent_user_id = ? ORDER BY learner_id LIMIT 1",
            (user["id"],),
        ).fetchone()
        return row["learner_id"] if row else None
    return None


def add_instructor_block(conn, actor_id, instructor_id, block_date, start_time, block_type="lunch", duration_minutes=None, clock=None):
    """Add a lunch (default 60 min) or unavailable block inside the instructor's shift."""
    if block_type not in ("lunch", "unavailable"):
        return {"ok": False, "status": 409, "error": "Invalid block type"}
    clean_date, date_err = _validate_iso_date(block_date, "block date")
    if date_err:
        return {"ok": False, "status": 400, "error": date_err}
    block_date = clean_date
    inst, inst_err = _get_active_instructor(conn, instructor_id)
    if inst_err:
        return inst_err
    dur = int(duration_minutes) if duration_minutes not in (None, "") else config.LUNCH_BLOCK_MINUTES
    end_time, time_err = _validate_time_range(start_time, dur)
    if time_err:
        return {"ok": False, "status": 400, "error": time_err}
    if not _check_operating_hours(start_time, end_time):
        return {
            "ok": False,
            "status": 409,
            "error": f"Block must be within {config.OPERATING_START} to {config.OPERATING_END}",
        }
    if _has_overlap(conn, "instructor_id", instructor_id, block_date, start_time, end_time):
        return {"ok": False, "status": 409, "error": "Block overlaps an existing lesson"}
    if _has_block_overlap(conn, instructor_id, block_date, start_time, end_time):
        return {"ok": False, "status": 409, "error": "Block overlaps an existing block"}

    try:
        cursor = conn.execute(
            """
            INSERT INTO instructor_blocks (instructor_id, block_date, start_time, end_time, block_type)
            VALUES (?, ?, ?, ?, ?)
            """,
            (instructor_id, block_date, start_time, end_time, block_type),
        )
        block_id = cursor.lastrowid
        log_activity(
            conn,
            actor_id,
            "add_instructor_block",
            f"block_id={block_id} instructor_id={instructor_id} {block_date} {start_time}-{end_time} type={block_type}",
            clock=clock,
        )
        conn.commit()
    except Exception:
        conn.rollback()
        raise

    block = dict(conn.execute("SELECT * FROM instructor_blocks WHERE id = ?", (block_id,)).fetchone())
    return {"ok": True, "status": 200, "block": block}


def remove_instructor_block(conn, actor_id, block_id, instructor_id_limit=None, clock=None):
    """Remove an instructor block and record an activity_logs row."""
    block = conn.execute("SELECT * FROM instructor_blocks WHERE id = ?", (block_id,)).fetchone()
    if block is None:
        return {"ok": False, "status": 404, "error": "Block not found"}
    if instructor_id_limit is not None and block["instructor_id"] != instructor_id_limit:
        return {"ok": False, "status": 403, "error": "You can remove only your own blocks"}

    try:
        conn.execute("DELETE FROM instructor_blocks WHERE id = ?", (block_id,))
        log_activity(
            conn,
            actor_id,
            "remove_instructor_block",
            f"block_id={block_id} instructor_id={block['instructor_id']} {block['block_date']} {block['start_time']}-{block['end_time']}",
            clock=clock,
        )
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    return {"ok": True, "status": 200}


def build_instructor_day_slots(conn, instructor_id, day_str):
    """Build 15-minute slots across operating hours with lunch, leave, lesson, and block state."""
    on_leave = _is_instructor_on_approved_leave(conn, instructor_id, day_str)
    lessons = [
        dict(row)
        for row in conn.execute(
            """
            SELECT les.*, u.name AS learner_name, v.label AS vehicle_label
            FROM lessons les
            JOIN learners l ON l.id = les.learner_id
            JOIN users u ON u.id = l.user_id
            JOIN vehicles v ON v.id = les.vehicle_id
            WHERE les.instructor_id = ? AND les.lesson_date = ? AND les.status NOT IN ('cancelled', 'needs_reschedule')
            ORDER BY les.start_time
            """,
            (instructor_id, day_str),
        ).fetchall()
    ]
    blocks = [
        dict(row)
        for row in conn.execute(
            """
            SELECT * FROM instructor_blocks
            WHERE instructor_id = ? AND block_date = ?
            ORDER BY start_time
            """,
            (instructor_id, day_str),
        ).fetchall()
    ]

    op_start = _to_minutes(config.OPERATING_START)
    op_end = _to_minutes(config.OPERATING_END)
    step = config.SLOT_STEP_MINUTES

    slots = []
    cur = op_start
    while cur < op_end:
        s_str = f"{cur // 60:02d}:{cur % 60:02d}"
        e_min = cur + step
        e_str = f"{e_min // 60:02d}:{e_min % 60:02d}"

        matched_lesson = next(
            (les for les in lessons if slots_overlap(s_str, e_str, les["start_time"], les["end_time"])),
            None,
        )
        matched_block = next(
            (b for b in blocks if slots_overlap(s_str, e_str, b["start_time"], b["end_time"])),
            None,
        )

        if matched_lesson:
            state = "booked"
            label = f"{matched_lesson['learner_name']} ({matched_lesson['vehicle_label']}, {matched_lesson['lesson_type']})"
        elif on_leave:
            state = "unavailable"
            label = "On Approved Leave"
        elif matched_block:
            state = matched_block["block_type"]
            label = "Lunch Break" if matched_block["block_type"] == "lunch" else "Unavailable"
        elif _overlaps_fixed_lunch(s_str, e_str):
            state = "lunch"
            label = f"Lunch Break ({config.LUNCH_START}–{config.LUNCH_END})"
        else:
            state = "free"
            label = "Free"

        slots.append(
            {
                "start_time": s_str,
                "end_time": e_str,
                "state": state,
                "label": label,
                "lesson": matched_lesson,
                "block": matched_block,
            }
        )
        cur = e_min

    return {"date": day_str, "blocks": blocks, "lessons": lessons, "slots": slots}


def build_instructor_week_grid(conn, instructor_id, start_date_str):
    """Build 7 consecutive day summaries starting from start_date_str."""
    start = date.fromisoformat(start_date_str)
    days = []
    for offset in range(7):
        d_str = (start + timedelta(days=offset)).isoformat()
        day_data = build_instructor_day_slots(conn, instructor_id, d_str)
        day_data["weekday"] = (start + timedelta(days=offset)).strftime("%a")
        days.append(day_data)
    return days


def find_free_slots(conn, lesson_date, course_id, female_only=False, limit=60, vehicle_type=None):
    """List free start slots matching operating hours, shifts, blocks, vehicle type, and gender."""
    course = conn.execute("SELECT * FROM courses WHERE id = ?", (course_id,)).fetchone()
    if course is None:
        return []

    duration = course["lesson_minutes"]
    req_vtype = (vehicle_type or "").strip().lower() or None
    if req_vtype is not None and req_vtype not in VALID_VEHICLE_TYPES:
        return []

    if course["vehicle_type"] is not None:
        if req_vtype is not None and req_vtype != course["vehicle_type"]:
            return []
        allowed_vtypes = (course["vehicle_type"],)
    elif course["name"] == "Two-Wheeler":
        if req_vtype is not None:
            if req_vtype not in ("scooter_gearless", "bike_geared"):
                return []
            allowed_vtypes = (req_vtype,)
        else:
            allowed_vtypes = ("scooter_gearless", "bike_geared")
    else:
        allowed_vtypes = (req_vtype,) if req_vtype is not None else VALID_VEHICLE_TYPES

    if female_only:
        instructors = conn.execute(
            """
            SELECT u.id, u.name, u.gender
            FROM users u
            JOIN instructors i ON i.user_id = u.id
            WHERE u.role = 'instructor' AND u.approval_status = 'approved'
              AND i.status = 'active' AND u.gender = 'female'
            ORDER BY u.id
            """
        ).fetchall()
    else:
        instructors = conn.execute(
            """
            SELECT u.id, u.name, u.gender
            FROM users u
            JOIN instructors i ON i.user_id = u.id
            WHERE u.role = 'instructor' AND u.approval_status = 'approved'
              AND i.status = 'active'
            ORDER BY u.id
            """
        ).fetchall()

    vehicles = [
        v
        for v in conn.execute(
            "SELECT id, label, vehicle_type FROM vehicles WHERE status = 'active' ORDER BY id"
        ).fetchall()
        if v["vehicle_type"] in allowed_vtypes
    ]

    if not instructors or not vehicles:
        return []

    on_leave_ids = {
        row["instructor_id"]
        for row in conn.execute(
            "SELECT instructor_id FROM instructor_leaves WHERE status = 'approved' AND start_date <= ? AND end_date >= ?",
            (lesson_date, lesson_date),
        ).fetchall()
    }
    instructors = [inst for inst in instructors if inst["id"] not in on_leave_ids]
    if not instructors:
        return []

    inst_cats = {}
    for row in conn.execute("SELECT instructor_id, vehicle_type FROM instructor_categories").fetchall():
        inst_cats.setdefault(row["instructor_id"], set()).add(row["vehicle_type"])

    blocks_by_inst = {}
    for row in conn.execute(
        "SELECT instructor_id, start_time, end_time FROM instructor_blocks WHERE block_date = ?",
        (lesson_date,),
    ).fetchall():
        blocks_by_inst.setdefault(row["instructor_id"], []).append((row["start_time"], row["end_time"]))

    inst_busy = {}
    veh_busy = {}
    for row in conn.execute(
        "SELECT instructor_id, vehicle_id, start_time, end_time FROM lessons WHERE lesson_date = ? AND status NOT IN ('cancelled', 'needs_reschedule')",
        (lesson_date,),
    ).fetchall():
        inst_busy.setdefault(row["instructor_id"], []).append((row["start_time"], row["end_time"]))
        veh_busy.setdefault(row["vehicle_id"], []).append((row["start_time"], row["end_time"]))

    op_start = _to_minutes(config.OPERATING_START)
    op_end = _to_minutes(config.OPERATING_END)
    step = config.SLOT_STEP_MINUTES

    free = []
    cur = op_start
    while cur + duration <= op_end:
        s_str = f"{cur // 60:02d}:{cur % 60:02d}"
        e_min = cur + duration
        e_str = f"{e_min // 60:02d}:{e_min % 60:02d}"
        if _overlaps_fixed_lunch(s_str, e_str):
            cur += step
            continue

        for inst in instructors:
            i_id = inst["id"]
            i_cats = inst_cats.get(i_id, set())
            if not i_cats:
                continue
            if any(slots_overlap(s_str, e_str, bs, be) for bs, be in blocks_by_inst.get(i_id, [])):
                continue
            if any(slots_overlap(s_str, e_str, ls, le) for ls, le in inst_busy.get(i_id, [])):
                continue

            chosen_vehicle = next(
                (
                    v
                    for v in vehicles
                    if v["vehicle_type"] in i_cats
                    and not any(slots_overlap(s_str, e_str, ls, le) for ls, le in veh_busy.get(v["id"], []))
                ),
                None,
            )
            if chosen_vehicle is None:
                continue

            free.append(
                {
                    "lesson_date": lesson_date,
                    "start_time": s_str,
                    "end_time": e_str,
                    "instructor_id": i_id,
                    "instructor_name": inst["name"],
                    "instructor_gender": inst["gender"],
                    "vehicle_id": chosen_vehicle["id"],
                    "vehicle_label": chosen_vehicle["label"],
                    "vehicle_type": chosen_vehicle["vehicle_type"],
                }
            )
            if len(free) >= limit:
                return free
        cur += step
    return free


def move_lesson(
    conn,
    actor_id,
    lesson_id,
    new_date,
    new_start_time,
    new_instructor_id=None,
    new_vehicle_id=None,
    learner_id_limit=None,
    clock=None,
):
    """Move an existing booked lesson to a new date/time/instructor/vehicle with all booking checks."""
    clean_date, date_err = _validate_iso_date(new_date, "lesson date")
    if date_err:
        return {"ok": False, "status": 400, "error": date_err}
    new_date = clean_date

    lesson = conn.execute("SELECT * FROM lessons WHERE id = ?", (lesson_id,)).fetchone()
    if lesson is None:
        return {"ok": False, "status": 404, "error": "Lesson not found"}
    if learner_id_limit is not None and lesson["learner_id"] != learner_id_limit:
        return {"ok": False, "status": 403, "error": "You can move only your own lessons"}
    if lesson["status"] != "booked":
        return {"ok": False, "status": 409, "error": "Only booked lessons can be moved"}

    learner = conn.execute(
        """
        SELECT l.*, c.lesson_minutes, c.vehicle_type AS course_vehicle_type, c.name AS course_name
        FROM learners l
        JOIN courses c ON c.id = l.course_id
        WHERE l.id = ?
        """,
        (lesson["learner_id"],),
    ).fetchone()
    target_inst_id = int(new_instructor_id) if new_instructor_id else lesson["instructor_id"]
    target_veh_id = int(new_vehicle_id) if new_vehicle_id else lesson["vehicle_id"]

    instructor, inst_err = _get_active_instructor(conn, target_inst_id)
    if inst_err:
        return inst_err
    if learner["prefer_female_instructor"] and instructor["gender"] != "female":
        return {"ok": False, "status": 409, "error": "Female instructor required for this learner"}

    vehicle = conn.execute("SELECT id, vehicle_type, status FROM vehicles WHERE id = ?", (target_veh_id,)).fetchone()
    if vehicle is None or vehicle["status"] != "active":
        return {"ok": False, "status": 409, "error": "Vehicle is not available"}
    allowed_types = _allowed_vehicle_types_for_learner(
        learner["course_name"], learner["course_vehicle_type"], learner["preferred_vehicle_type"]
    )
    if vehicle["vehicle_type"] not in allowed_types:
        return {"ok": False, "status": 409, "error": "Vehicle type does not match course or chosen category"}
    if not _instructor_teaches_category(conn, target_inst_id, vehicle["vehicle_type"]):
        return {"ok": False, "status": 409, "error": "Instructor does not teach this vehicle category"}

    new_end_time, time_err = _validate_time_range(new_start_time, learner["lesson_minutes"])
    if time_err:
        return {"ok": False, "status": 400, "error": time_err}
    if not _check_operating_hours(new_start_time, new_end_time):
        return {
            "ok": False,
            "status": 409,
            "error": f"Lesson must be within {config.OPERATING_START} to {config.OPERATING_END}",
        }
    if _overlaps_fixed_lunch(new_start_time, new_end_time):
        return {
            "ok": False,
            "status": 409,
            "error": f"Lesson cannot overlap lunch break ({config.LUNCH_START} to {config.LUNCH_END})",
        }
    if _is_instructor_on_approved_leave(conn, target_inst_id, new_date):
        return {"ok": False, "status": 409, "error": "Instructor is on approved leave on this date"}
    if _has_block_overlap(conn, target_inst_id, new_date, new_start_time, new_end_time):
        return {"ok": False, "status": 409, "error": "Instructor is blocked in this slot"}
    if _has_overlap(conn, "instructor_id", target_inst_id, new_date, new_start_time, new_end_time, exclude_lesson_id=lesson_id):
        return {"ok": False, "status": 409, "error": "Instructor already booked in this slot"}
    if _has_overlap(conn, "vehicle_id", target_veh_id, new_date, new_start_time, new_end_time, exclude_lesson_id=lesson_id):
        return {"ok": False, "status": 409, "error": "Vehicle already booked in this slot"}
    if _has_overlap(conn, "learner_id", lesson["learner_id"], new_date, new_start_time, new_end_time, exclude_lesson_id=lesson_id):
        return {"ok": False, "status": 409, "error": "Learner already booked in this slot"}

    try:
        conn.execute(
            """
            UPDATE lessons
            SET lesson_date = ?, start_time = ?, end_time = ?, instructor_id = ?, vehicle_id = ?
            WHERE id = ?
            """,
            (new_date, new_start_time, new_end_time, target_inst_id, target_veh_id, lesson_id),
        )
        log_activity(
            conn,
            actor_id,
            "move_lesson",
            f"lesson_id={lesson_id} {lesson['lesson_date']} {lesson['start_time']}->{new_date} {new_start_time}",
            clock=clock,
        )
        conn.commit()
    except Exception:
        conn.rollback()
        raise

    updated = dict(conn.execute("SELECT * FROM lessons WHERE id = ?", (lesson_id,)).fetchone())
    return {"ok": True, "status": 200, "lesson": updated}


ENQUIRY_SOURCES = ("call", "walk-in", "WhatsApp")
ENQUIRY_STATUSES = ("new", "trial booked", "enrolled", "lost")


def create_enquiry(conn, actor_id, name, phone, source, interest, clock=None):
    """Create a new enquiry record and log activity."""
    name = (name or "").strip()
    phone = (phone or "").strip()
    source = (source or "").strip()
    interest = (interest or "").strip()

    if not name or not phone or not interest:
        return {"ok": False, "status": 409, "error": "Name, phone, and interest are required"}
    if source not in ENQUIRY_SOURCES:
        return {"ok": False, "status": 409, "error": "Invalid enquiry source"}

    try:
        cursor = conn.execute(
            """
            INSERT INTO enquiries (name, phone, source, interest, status, learner_id, created_at)
            VALUES (?, ?, ?, ?, 'new', NULL, ?)
            """,
            (name, phone, source, interest, now_ist(clock).replace(microsecond=0).isoformat()),
        )
        enq_id = cursor.lastrowid
        log_activity(conn, actor_id, "create_enquiry", f"enquiry_id={enq_id} source={source} interest={interest}", clock=clock)
        conn.commit()
    except Exception:
        conn.rollback()
        raise

    enq = dict(conn.execute("SELECT * FROM enquiries WHERE id = ?", (enq_id,)).fetchone())
    return {"ok": True, "status": 200, "enquiry": enq}


def update_enquiry_status(conn, actor_id, enquiry_id, new_status, clock=None):
    """Update an enquiry's status and log activity."""
    new_status = (new_status or "").strip()
    if new_status not in ENQUIRY_STATUSES:
        return {"ok": False, "status": 409, "error": "Invalid enquiry status"}
    enq = conn.execute("SELECT * FROM enquiries WHERE id = ?", (enquiry_id,)).fetchone()
    if enq is None:
        return {"ok": False, "status": 404, "error": "Enquiry not found"}

    try:
        conn.execute("UPDATE enquiries SET status = ? WHERE id = ?", (new_status, enquiry_id))
        log_activity(
            conn,
            actor_id,
            "update_enquiry_status",
            f"enquiry_id={enquiry_id} {enq['status']}->{new_status}",
            clock=clock,
        )
        conn.commit()
    except Exception:
        conn.rollback()
        raise

    updated = dict(conn.execute("SELECT * FROM enquiries WHERE id = ?", (enquiry_id,)).fetchone())
    return {"ok": True, "status": 200, "enquiry": updated}


def book_trial_from_enquiry(
    conn,
    actor_id,
    enquiry_id,
    course_id,
    instructor_id,
    vehicle_id,
    lesson_date,
    start_time,
    prefer_female_only=False,
    clock=None,
):
    """Book a trial lesson for an enquiry with full overlap, shift, and lunch block checks."""
    clean_date, date_err = _validate_iso_date(lesson_date, "lesson date")
    if date_err:
        return {"ok": False, "status": 400, "error": date_err}
    lesson_date = clean_date

    enq = conn.execute("SELECT * FROM enquiries WHERE id = ?", (enquiry_id,)).fetchone()
    if enq is None:
        return {"ok": False, "status": 404, "error": "Enquiry not found"}

    course = conn.execute("SELECT * FROM courses WHERE id = ?", (course_id,)).fetchone()
    if course is None:
        return {"ok": False, "status": 404, "error": "Course not found"}

    instructor, inst_err = _get_active_instructor(conn, instructor_id)
    if inst_err:
        return inst_err
    if prefer_female_only and instructor["gender"] != "female":
        return {"ok": False, "status": 409, "error": "Female instructor required for this trial"}

    vehicle = conn.execute("SELECT id, vehicle_type, status FROM vehicles WHERE id = ?", (vehicle_id,)).fetchone()
    if vehicle is None or vehicle["status"] != "active":
        return {"ok": False, "status": 409, "error": "Vehicle is not available"}
    allowed_types = _allowed_vehicle_types_for_learner(course["name"], course["vehicle_type"])
    if vehicle["vehicle_type"] not in allowed_types:
        return {"ok": False, "status": 409, "error": "Vehicle type does not match course"}
    if not _instructor_teaches_category(conn, instructor_id, vehicle["vehicle_type"]):
        return {"ok": False, "status": 409, "error": "Instructor does not teach this vehicle category"}

    end_time, time_err = _validate_time_range(start_time, course["lesson_minutes"])
    if time_err:
        return {"ok": False, "status": 400, "error": time_err}
    if not _check_operating_hours(start_time, end_time):
        return {
            "ok": False,
            "status": 409,
            "error": f"Lesson must be within {config.OPERATING_START} to {config.OPERATING_END}",
        }
    if _overlaps_fixed_lunch(start_time, end_time):
        return {
            "ok": False,
            "status": 409,
            "error": f"Lesson cannot overlap lunch break ({config.LUNCH_START} to {config.LUNCH_END})",
        }
    if _is_instructor_on_approved_leave(conn, instructor_id, lesson_date):
        return {"ok": False, "status": 409, "error": "Instructor is on approved leave on this date"}
    if _has_block_overlap(conn, instructor_id, lesson_date, start_time, end_time):
        return {"ok": False, "status": 409, "error": "Instructor is blocked in this slot"}
    if _has_overlap(conn, "instructor_id", instructor_id, lesson_date, start_time, end_time):
        return {"ok": False, "status": 409, "error": "Instructor already booked in this slot"}
    if _has_overlap(conn, "vehicle_id", vehicle_id, lesson_date, start_time, end_time):
        return {"ok": False, "status": 409, "error": "Vehicle already booked in this slot"}
    if enq["learner_id"] is not None and _has_overlap(conn, "learner_id", enq["learner_id"], lesson_date, start_time, end_time):
        return {"ok": False, "status": 409, "error": "Learner already booked in this slot"}

    try:
        learner_id = enq["learner_id"]
        generated_pw = None
        if learner_id is None:
            existing_user = conn.execute("SELECT id, role FROM users WHERE phone = ?", (enq["phone"],)).fetchone()
            if existing_user is not None:
                existing_learner = conn.execute(
                    "SELECT id FROM learners WHERE user_id = ? ORDER BY id LIMIT 1", (existing_user["id"],)
                ).fetchone()
                if existing_learner is not None:
                    learner_id = existing_learner["id"]
                else:
                    return {"ok": False, "status": 409, "error": "Phone already belongs to a non-learner account"}
            else:
                generated_pw = secrets.token_urlsafe(10)
                pw_hash = generate_password_hash(generated_pw)
                u_cur = conn.execute(
                    "INSERT INTO users (name, phone, password_hash, role) VALUES (?, ?, ?, 'learner')",
                    (enq["name"], enq["phone"], pw_hash),
                )
                l_cur = conn.execute(
                    """
                    INSERT INTO learners (
                        user_id, learner_code, access_code, application_no, course_id, stage,
                        prefer_female_instructor, total_lessons, remaining_lessons
                    )
                    VALUES (?, ?, ?, ?, ?, 'enrolled', ?, ?, ?)
                    """,
                    (
                        u_cur.lastrowid,
                        utils.generate_learner_code(conn),
                        utils.generate_access_code(),
                        utils.generate_application_no(conn, year=today_ist(clock)[:4]),
                        course_id,
                        1 if prefer_female_only else 0,
                        course["total_lessons"],
                        course["total_lessons"],
                    ),
                )
                learner_id = l_cur.lastrowid

        les_cur = conn.execute(
            """
            INSERT INTO lessons (
                learner_id, instructor_id, vehicle_id, lesson_type,
                lesson_date, start_time, end_time, status, is_extra
            )
            VALUES (?, ?, ?, 'trial', ?, ?, ?, 'booked', 0)
            """,
            (learner_id, instructor_id, vehicle_id, lesson_date, start_time, end_time),
        )
        lesson_id = les_cur.lastrowid
        conn.execute(
            "UPDATE enquiries SET status = 'trial booked', learner_id = ? WHERE id = ?",
            (learner_id, enquiry_id),
        )
        log_activity(
            conn,
            actor_id,
            "book_trial",
            f"enquiry_id={enquiry_id} lesson_id={lesson_id} learner_id={learner_id} {lesson_date} {start_time}-{end_time}",
            clock=clock,
        )
        conn.commit()
    except Exception:
        conn.rollback()
        raise

    lesson = dict(conn.execute("SELECT * FROM lessons WHERE id = ?", (lesson_id,)).fetchone())
    res = {"ok": True, "status": 200, "lesson": lesson, "learner_id": learner_id}
    if generated_pw:
        res["generated_password"] = generated_pw
    return res


def enrol_learner(
    conn,
    actor_id,
    name,
    phone,
    course_id,
    prefer_female_instructor=False,
    password=None,
    enquiry_id=None,
    clock=None,
):
    """Enrol a new learner or convert an enquiry/trial into an enrolled learner."""
    name = (name or "").strip()
    phone = (phone or "").strip()
    if not name or not phone:
        return {"ok": False, "status": 409, "error": "Name and phone are required"}

    course = conn.execute("SELECT * FROM courses WHERE id = ?", (course_id,)).fetchone()
    if course is None:
        return {"ok": False, "status": 404, "error": "Course not found"}

    enq_id_val = None
    if enquiry_id not in (None, ""):
        if isinstance(enquiry_id, (bool, float)):
            return {"ok": False, "status": 400, "error": "Invalid enquiry"}
        try:
            enq_id_val = int(enquiry_id)
        except (TypeError, ValueError):
            return {"ok": False, "status": 400, "error": "Invalid enquiry"}
        enq_check = conn.execute("SELECT * FROM enquiries WHERE id = ?", (enq_id_val,)).fetchone()
        if enq_check is None:
            return {"ok": False, "status": 404, "error": "Enquiry not found"}

    generated_pw = None
    if password:
        pw = password
    else:
        generated_pw = secrets.token_urlsafe(10)
        pw = generated_pw
    pref_flag = 1 if prefer_female_instructor else 0

    try:
        learner_id = None
        if enq_id_val is not None:
            enq = conn.execute("SELECT * FROM enquiries WHERE id = ?", (enq_id_val,)).fetchone()
            if enq is not None and enq["learner_id"] is not None:
                learner_id = enq["learner_id"]
                conn.execute(
                    """
                    UPDATE learners
                    SET course_id = ?, prefer_female_instructor = ?,
                        total_lessons = ?, remaining_lessons = ?
                    WHERE id = ?
                    """,
                    (course_id, pref_flag, course["total_lessons"], course["total_lessons"], learner_id),
                )
                l_row = conn.execute("SELECT user_id FROM learners WHERE id = ?", (learner_id,)).fetchone()
                conn.execute("UPDATE users SET name = ? WHERE id = ?", (name, l_row["user_id"]))

        if learner_id is None:
            existing = conn.execute("SELECT id FROM users WHERE phone = ?", (phone,)).fetchone()
            if existing is not None:
                return {"ok": False, "status": 409, "error": "Phone number is already registered"}
            u_cur = conn.execute(
                "INSERT INTO users (name, phone, password_hash, role) VALUES (?, ?, ?, 'learner')",
                (name, phone, generate_password_hash(pw)),
            )
            l_cur = conn.execute(
                """
                INSERT INTO learners (
                    user_id, learner_code, access_code, application_no, course_id, stage,
                    prefer_female_instructor, total_lessons, remaining_lessons
                )
                VALUES (?, ?, ?, ?, ?, 'enrolled', ?, ?, ?)
                """,
                (
                    u_cur.lastrowid,
                    utils.generate_learner_code(conn),
                    utils.generate_access_code(),
                    utils.generate_application_no(conn, year=today_ist(clock)[:4]),
                    course_id,
                    pref_flag,
                    course["total_lessons"],
                    course["total_lessons"],
                ),
            )
            learner_id = l_cur.lastrowid

        if enq_id_val is not None:
            conn.execute(
                "UPDATE enquiries SET status = 'enrolled', learner_id = ? WHERE id = ?",
                (learner_id, enq_id_val),
            )

        log_activity(
            conn,
            actor_id,
            "enrol_learner",
            f"learner_id={learner_id} course_id={course_id} enquiry_id={enq_id_val or 'none'}",
            clock=clock,
        )
        conn.commit()
    except sqlite3.IntegrityError:
        conn.rollback()
        return {"ok": False, "status": 409, "error": "Phone number is already registered"}
    except Exception:
        conn.rollback()
        raise

    learner = dict(conn.execute("SELECT * FROM learners WHERE id = ?", (learner_id,)).fetchone())
    res = {"ok": True, "status": 200, "learner": learner}
    if generated_pw and learner["user_id"]:
        # Only expose generated_pw when a brand-new user account was created (not existing enquiry learner)
        if enq_id_val is None or (enq_check is not None and enq_check["learner_id"] is None):
            res["generated_password"] = generated_pw
    return res


def link_guardian(conn, actor_id, parent_user_id, learner_id, clock=None):
    """Link a parent user to a learner (D-23)."""
    parent = conn.execute("SELECT id, role FROM users WHERE id = ?", (parent_user_id,)).fetchone()
    if parent is None or parent["role"] != "parent":
        return {"ok": False, "status": 404, "error": "Parent account not found"}
    learner = conn.execute("SELECT id FROM learners WHERE id = ?", (learner_id,)).fetchone()
    if learner is None:
        return {"ok": False, "status": 404, "error": "Learner not found"}

    try:
        conn.execute(
            "INSERT INTO guardians (parent_user_id, learner_id) VALUES (?, ?)",
            (parent_user_id, learner_id),
        )
        log_activity(
            conn,
            actor_id,
            "link_guardian",
            f"parent_user_id={parent_user_id} learner_id={learner_id}",
            clock=clock,
        )
        conn.commit()
    except sqlite3.IntegrityError:
        conn.rollback()
        return {"ok": False, "status": 409, "error": "Guardian link already exists"}
    except Exception:
        conn.rollback()
        raise
    return {"ok": True, "status": 200, "parent_user_id": parent_user_id, "learner_id": learner_id}


PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
PDF_MAGIC = b"%PDF-"
JPG_MAGIC = b"\xff\xd8\xff"
ALLOWED_DOC_TYPES = ("ID Proof", "Address Proof", "Photo", "Learner Licence")


def _valid_upload_magic(ext, file_bytes):
    """Verify file magic bytes match the allowed extension."""
    if not file_bytes:
        return False
    ext_low = (ext or "").lower()
    if ext_low == "pdf":
        return file_bytes.startswith(PDF_MAGIC)
    if ext_low == "png":
        return file_bytes.startswith(PNG_MAGIC)
    if ext_low in ("jpg", "jpeg"):
        return file_bytes.startswith(JPG_MAGIC)
    return False


def _safe_filename(original_name):
    base = Path(original_name or "").name
    ext = base.rsplit(".", 1)[-1].lower() if "." in base else ""
    if ext not in config.ALLOWED_UPLOAD_EXTENSIONS:
        return None, None
    stem = re.sub(r"[^A-Za-z0-9_-]+", "_", base.rsplit(".", 1)[0])[:40] or "doc"
    return f"{stem}-{uuid4().hex[:8]}.{ext}", ext


def save_learner_document(conn, actor_id, learner_id, doc_type, filename, file_bytes, uploads_dir=None, clock=None):
    """Validate and save a learner document under uploads/<learner_id>/ (REQ-DOC-01)."""
    doc_type = (doc_type or "").strip()
    if doc_type not in ALLOWED_DOC_TYPES:
        return {"ok": False, "status": 400, "error": "Invalid document type"}
    learner = conn.execute("SELECT id FROM learners WHERE id = ?", (learner_id,)).fetchone()
    if learner is None:
        return {"ok": False, "status": 404, "error": "Learner not found"}
    if not file_bytes:
        return {"ok": False, "status": 409, "error": "Empty file"}
    if len(file_bytes) > config.MAX_UPLOAD_BYTES:
        return {"ok": False, "status": 409, "error": "File exceeds 5 MB limit"}

    safe_name, ext = _safe_filename(filename)
    if safe_name is None:
        return {"ok": False, "status": 409, "error": "Only PDF, JPG, and PNG files are allowed"}
    if not _valid_upload_magic(ext, file_bytes):
        return {"ok": False, "status": 400, "error": "File contents do not match PDF, JPG, or PNG format"}

    root = Path(uploads_dir) if uploads_dir is not None else Path(config.UPLOADS_DIR)
    folder = root / str(learner_id)
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / safe_name
    target.write_bytes(file_bytes)
    rel_path = f"{learner_id}/{safe_name}"

    try:
        cursor = conn.execute(
            """
            INSERT INTO learner_documents (learner_id, doc_type, file_path, uploaded_at)
            VALUES (?, ?, ?, ?)
            """,
            (learner_id, doc_type, rel_path, now_ist(clock).replace(microsecond=0).isoformat()),
        )
        doc_id = cursor.lastrowid
        log_activity(conn, actor_id, "upload_document", f"doc_id={doc_id} learner_id={learner_id} type={doc_type}", clock=clock)
        conn.commit()
    except Exception:
        conn.rollback()
        if target.exists():
            target.unlink()
        raise

    doc = dict(conn.execute("SELECT * FROM learner_documents WHERE id = ?", (doc_id,)).fetchone())
    return {"ok": True, "status": 200, "document": doc}


def save_learner_signature(conn, actor_id, learner_id, data_url, uploads_dir=None, clock=None):
    """Decode a PNG data URL from the signature canvas and store it under uploads/<learner_id>/."""
    learner = conn.execute("SELECT id FROM learners WHERE id = ?", (learner_id,)).fetchone()
    if learner is None:
        return {"ok": False, "status": 404, "error": "Learner not found"}
    if not data_url or not data_url.startswith("data:image/png;base64,"):
        return {"ok": False, "status": 409, "error": "Invalid PNG signature data"}

    b64_part = data_url.split(",", 1)[1]
    try:
        raw = base64.b64decode(b64_part, validate=True)
    except Exception:
        return {"ok": False, "status": 409, "error": "Corrupt base64 signature"}

    if not raw.startswith(PNG_MAGIC) or len(raw) > config.MAX_UPLOAD_BYTES:
        return {"ok": False, "status": 409, "error": "Signature must be a valid PNG under 5 MB"}

    root = Path(uploads_dir) if uploads_dir is not None else Path(config.UPLOADS_DIR)
    folder = root / str(learner_id)
    folder.mkdir(parents=True, exist_ok=True)
    filename = f"signature-{now_ist(clock).strftime('%Y%m%d-%H%M%S')}-{uuid4().hex[:6]}.png"
    target = folder / filename
    target.write_bytes(raw)
    rel_path = f"{learner_id}/{filename}"

    try:
        conn.execute("UPDATE learners SET signature_path = ? WHERE id = ?", (rel_path, learner_id))
        log_activity(conn, actor_id, "save_signature", f"learner_id={learner_id} path={rel_path}", clock=clock)
        conn.commit()
    except Exception:
        conn.rollback()
        if target.exists():
            target.unlink()
        raise

    return {"ok": True, "status": 200, "signature_path": rel_path}


def complete_lesson(conn, actor_id, lesson_id, instructor_id_limit=None, clock=None):
    """Mark a booked lesson as completed and log activity."""
    lesson = conn.execute("SELECT * FROM lessons WHERE id = ?", (lesson_id,)).fetchone()
    if lesson is None:
        return {"ok": False, "status": 404, "error": "Lesson not found"}
    if instructor_id_limit is not None and lesson["instructor_id"] != instructor_id_limit:
        return {"ok": False, "status": 403, "error": "You can complete only your own lessons"}
    if lesson["status"] != "booked":
        return {"ok": False, "status": 409, "error": "Only booked lessons can be marked completed"}

    try:
        conn.execute("UPDATE lessons SET status = 'completed' WHERE id = ?", (lesson_id,))
        log_activity(conn, actor_id, "complete_lesson", f"lesson_id={lesson_id}", clock=clock)
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    updated = dict(conn.execute("SELECT * FROM lessons WHERE id = ?", (lesson_id,)).fetchone())
    return {"ok": True, "status": 200, "lesson": updated}


SKILL_LIST = ("steering", "reverse parking", "hill start", "clutch", "brake")


def get_lesson_ratings(conn, lesson_id):
    """Return {skill: rating} dict for a lesson (D-41)."""
    rows = conn.execute(
        "SELECT skill, rating FROM lesson_ratings WHERE lesson_id = ?",
        (lesson_id,),
    ).fetchall()
    return {row["skill"]: row["rating"] for row in rows}


def save_skill_notes(conn, actor_id, lesson_id, skill_notes, instructor_id_limit=None, ratings=None, clock=None):
    """Save instructor skill notes and optional 1-5 skill ratings on a completed lesson (REQ-PROG-01, REQ-PROG-03)."""
    lesson = conn.execute("SELECT * FROM lessons WHERE id = ?", (lesson_id,)).fetchone()
    if lesson is None:
        return {"ok": False, "status": 404, "error": "Lesson not found"}
    if instructor_id_limit is not None and lesson["instructor_id"] != instructor_id_limit:
        return {"ok": False, "status": 403, "error": "You can add notes only to your own lessons"}
    if lesson["status"] != "completed":
        return {"ok": False, "status": 409, "error": "Skill notes can be added only after a lesson is completed"}

    validated_ratings = {}
    if ratings is not None:
        if not isinstance(ratings, dict):
            return {"ok": False, "status": 400, "error": "Ratings must be an object"}
        for skill, val in ratings.items():
            if val in (None, ""):
                continue
            skill_norm = str(skill).strip().lower()
            if skill_norm not in SKILL_LIST:
                return {"ok": False, "status": 409, "error": f"Unknown skill: {skill}"}
            try:
                r_int = int(val)
            except (TypeError, ValueError):
                return {"ok": False, "status": 409, "error": f"Invalid rating for {skill_norm}"}
            if r_int < 1 or r_int > 5:
                return {"ok": False, "status": 409, "error": "Ratings must be between 1 and 5"}
            validated_ratings[skill_norm] = r_int

    notes_text = (skill_notes or "").strip()
    try:
        conn.execute("UPDATE lessons SET skill_notes = ? WHERE id = ?", (notes_text, lesson_id))
        for skill_norm, r_int in validated_ratings.items():
            conn.execute(
                """
                INSERT INTO lesson_ratings (lesson_id, skill, rating)
                VALUES (?, ?, ?)
                ON CONFLICT(lesson_id, skill) DO UPDATE SET rating = excluded.rating
                """,
                (lesson_id, skill_norm, r_int),
            )
        log_activity(
            conn,
            actor_id,
            "save_skill_notes",
            f"lesson_id={lesson_id} ratings={len(validated_ratings)}",
            clock=clock,
        )
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    updated = dict(conn.execute("SELECT * FROM lessons WHERE id = ?", (lesson_id,)).fetchone())
    updated["ratings"] = get_lesson_ratings(conn, lesson_id)
    return {"ok": True, "status": 200, "lesson": updated}


def get_instructor_progress_summary(conn, instructor_id):
    """Return each learner taught by instructor_id with completed count and last note (REQ-PROG-02)."""
    rows = conn.execute(
        """
        SELECT l.id AS learner_id, u.name AS learner_name, c.name AS course_name,
               SUM(CASE WHEN les.status = 'completed' THEN 1 ELSE 0 END) AS completed_count
        FROM lessons les
        JOIN learners l ON l.id = les.learner_id
        JOIN users u ON u.id = l.user_id
        JOIN courses c ON c.id = l.course_id
        WHERE les.instructor_id = ?
        GROUP BY l.id, u.name, c.name
        ORDER BY u.name
        """,
        (instructor_id,),
    ).fetchall()
    summary = []
    for row in rows:
        item = dict(row)
        last_note_row = conn.execute(
            """
            SELECT skill_notes, lesson_date FROM lessons
            WHERE instructor_id = ? AND learner_id = ? AND skill_notes IS NOT NULL AND skill_notes != ''
            ORDER BY lesson_date DESC, start_time DESC, id DESC
            LIMIT 1
            """,
            (instructor_id, row["learner_id"]),
        ).fetchone()
        item["last_note"] = last_note_row["skill_notes"] if last_note_row else None
        item["last_note_date"] = last_note_row["lesson_date"] if last_note_row else None
        summary.append(item)
    return summary


def get_learner_progress(conn, learner_id):
    """Return learner info and lesson history with instructor skill notes."""
    learner = conn.execute(
        """
        SELECT l.*, u.name, u.phone, c.name AS course_name
        FROM learners l
        JOIN users u ON u.id = l.user_id
        JOIN courses c ON c.id = l.course_id
        WHERE l.id = ?
        """,
        (learner_id,),
    ).fetchone()
    if learner is None:
        return None
    lessons = []
    for r in conn.execute(
        """
        SELECT les.*, iu.name AS instructor_name, v.label AS vehicle_label
        FROM lessons les
        JOIN users iu ON iu.id = les.instructor_id
        JOIN vehicles v ON v.id = les.vehicle_id
        WHERE les.learner_id = ?
        ORDER BY les.lesson_date DESC, les.start_time DESC, les.id DESC
        """,
        (learner_id,),
    ).fetchall():
        item = dict(r)
        item["ratings"] = get_lesson_ratings(conn, item["id"])
        lessons.append(item)
    return {"learner": dict(learner), "lessons": lessons}


def _period_bounds(period, ref_date_str=None, year_month=None):
    ref = date.fromisoformat(ref_date_str) if ref_date_str else date.fromisoformat(today_ist())
    if period == "today":
        return ref.isoformat(), ref.isoformat(), ref.isoformat()
    if period == "week":
        start = ref - timedelta(days=ref.weekday())
        end = start + timedelta(days=6)
        return start.isoformat(), end.isoformat(), f"{start.isoformat()} to {end.isoformat()}"
    if year_month:
        y, m = (int(x) for x in year_month.split("-"))
    else:
        y, m = ref.year, ref.month
    start = date(y, m, 1)
    if m == 12:
        end = date(y + 1, 1, 1) - timedelta(days=1)
    else:
        end = date(y, m + 1, 1) - timedelta(days=1)
    return start.isoformat(), end.isoformat(), f"{y:04d}-{m:02d}"


def get_owner_dashboard_metrics(conn, period="month", ref_date=None, year_month=None):
    """Owner dashboard metrics for today, this week, or this month (REQ-ROL-01, REQ-OWN-02)."""
    if period not in ("today", "week", "month"):
        period = "month"
    d_from, d_to, label = _period_bounds(period, ref_date_str=ref_date, year_month=year_month)

    income_rows = conn.execute(
        """
        SELECT c.name AS course_name,
               SUM(p.school_fee_paise) AS school_fee_paise,
               SUM(p.gst_amount_paise) AS gst_amount_paise,
               SUM(p.govt_rto_fee_paise) AS govt_rto_fee_paise,
               SUM(p.amount_paid_paise) AS total_paid_paise
        FROM payments p
        JOIN learners l ON l.id = p.learner_id
        JOIN courses c ON c.id = l.course_id
        WHERE p.paid_at >= ? AND p.paid_at <= ?
        GROUP BY c.id, c.name
        ORDER BY c.name
        """,
        (d_from, d_to),
    ).fetchall()

    lesson_rows = conn.execute(
        """
        SELECT v.id AS vehicle_id, v.label, les.start_time, les.end_time, i.hourly_rate_paise
        FROM lessons les
        JOIN vehicles v ON v.id = les.vehicle_id
        JOIN instructors i ON i.user_id = les.instructor_id
        WHERE v.vehicle_type = 'car' AND les.status = 'completed'
          AND les.lesson_date >= ? AND les.lesson_date <= ?
        ORDER BY v.id, les.id
        """,
        (d_from, d_to),
    ).fetchall()

    cost_per_car = _accumulate_vehicle_costs(lesson_rows)

    # First-attempt pass rate: learners currently passed/failed; first-attempt if never logged ->failed
    tested_rows = conn.execute(
        "SELECT id, stage FROM learners WHERE stage IN ('passed', 'failed')"
    ).fetchall()
    first_attempt_passed = 0
    for l_row in tested_rows:
        if l_row["stage"] == "passed":
            failed_before = conn.execute(
                """
                SELECT COUNT(*) FROM activity_logs
                WHERE action = 'rto_stage_change'
                  AND details LIKE ? AND details LIKE '%->failed%'
                """,
                (f"learner_id={l_row['id']} %",),
            ).fetchone()[0]
            if failed_before == 0:
                first_attempt_passed += 1
    tested_total = len(tested_rows)
    pass_rate = round((first_attempt_passed / tested_total) * 100.0, 1) if tested_total else 0.0

    # Enquiry conversion for the period (created_at stores ISO timestamp starting with YYYY-MM-DD)
    enq_rows = conn.execute(
        "SELECT status FROM enquiries WHERE substr(created_at, 1, 10) >= ? AND substr(created_at, 1, 10) <= ?",
        (d_from, d_to),
    ).fetchall()
    enq_total = len(enq_rows)
    enq_enrolled = sum(1 for r in enq_rows if r["status"] == "enrolled")
    conv_rate = round((enq_enrolled / enq_total) * 100.0, 1) if enq_total else 0.0

    income_list = [dict(r) for r in income_rows]
    total_income_paise = sum(int(r["total_paid_paise"] or 0) for r in income_list)
    total_cost_paise = sum(int(r["cost_paise"] or 0) for r in cost_per_car)
    cost_per_vehicle = get_vehicle_costs_summary(conn, d_from, d_to)
    total_vehicle_cost_paise = sum(int(r["total_cost_paise"] or 0) for r in cost_per_vehicle)

    return {
        "period": period,
        "month": year_month or d_from[:7],
        "label": label,
        "date_from": d_from,
        "date_to": d_to,
        "income_per_course": income_list,
        "cost_per_car": cost_per_car,
        "cost_per_vehicle": cost_per_vehicle,
        "total_income_paise": total_income_paise,
        "total_cost_paise": total_cost_paise,
        "total_vehicle_cost_paise": total_vehicle_cost_paise,
        "first_attempt_pass": {
            "passed": first_attempt_passed,
            "total": tested_total,
            "rate_pct": pass_rate,
        },
        "enquiry_conversion": {
            "enrolled": enq_enrolled,
            "total": enq_total,
            "rate_pct": conv_rate,
        },
    }


def get_payment_bill(conn, payment_id):
    """Return full payment details in integer paise for printable GST bill (REQ-BILL-01, D-31)."""
    row = conn.execute(
        """
        SELECT p.*, l.user_id AS learner_user_id, lu.name AS learner_name, lu.phone AS learner_phone,
               c.name AS course_name, ru.name AS recorded_by_name
        FROM payments p
        JOIN learners l ON l.id = p.learner_id
        JOIN users lu ON lu.id = l.user_id
        JOIN courses c ON c.id = l.course_id
        JOIN users ru ON ru.id = p.recorded_by
        WHERE p.id = ?
        """,
        (payment_id,),
    ).fetchone()
    if row is None:
        return None
    bill = dict(row)
    bill["method_label"] = METHOD_LABELS.get(bill["method"], bill["method"])
    bill["total_due_paise"] = (
        int(bill["school_fee_paise"]) + int(bill["gst_amount_paise"]) + int(bill["govt_rto_fee_paise"])
    )
    bill["gst_rate_pct"] = config.GST_PERCENT
    return bill


def get_all_instructor_payouts(conn, year_month):
    """Return payout table for every instructor for YYYY-MM in integer paise (REQ-PAY-06)."""
    instructors = conn.execute(
        """
        SELECT u.id, u.name, i.status AS instructor_status, i.hourly_rate_paise
        FROM users u
        JOIN instructors i ON i.user_id = u.id
        WHERE u.role = 'instructor'
        ORDER BY u.id
        """
    ).fetchall()
    rows = []
    for inst in instructors:
        res = calculate_instructor_payout(conn, inst["id"], year_month)
        if res["ok"]:
            rows.append(
                {
                    "instructor_id": inst["id"],
                    "name": inst["name"],
                    "status": inst["instructor_status"],
                    "hourly_rate_paise": res["hourly_rate_paise"],
                    "total_minutes": res["total_minutes"],
                    "hours": res["hours"],
                    "completed_lessons": res["completed_lessons"],
                    "payout_paise": res["payout_paise"],
                    "missing_rate": False,
                }
            )
        else:
            rows.append(
                {
                    "instructor_id": inst["id"],
                    "name": inst["name"],
                    "status": inst["instructor_status"],
                    "hourly_rate_paise": None,
                    "total_minutes": 0,
                    "hours": 0.0,
                    "completed_lessons": 0,
                    "payout_paise": None,
                    "missing_rate": True,
                }
            )
    return rows


VEHICLE_CATEGORY_LABELS = {
    "car": "Car",
    "scooter_gearless": "Gearless Scooter",
    "bike_geared": "Geared Bike (<150 cc)",
}


def get_vehicle_papers(conn, today=None, window_days=None):
    """List vehicles with insurance/service dates and 14-day warning flags (REQ-VEH-01, D-18, D-69)."""
    ref = date.fromisoformat(today) if today else date.fromisoformat(today_ist())
    win = config.REMINDER_WINDOW_DAYS if window_days is None else int(window_days)
    latest_policies = {}
    for pol in conn.execute(
        "SELECT * FROM insurance_policies ORDER BY renewal_date DESC, id DESC"
    ).fetchall():
        vid = pol["vehicle_id"]
        if vid not in latest_policies:
            latest_policies[vid] = dict(pol)

    rows = conn.execute("SELECT * FROM vehicles ORDER BY id").fetchall()
    items = []
    for r in rows:
        item = dict(r)
        pol = latest_policies.get(item["id"])
        effective_ins = item["insurance_expiry"]
        if pol is not None and (not effective_ins or pol["renewal_date"] > effective_ins):
            effective_ins = pol["renewal_date"]
        item["latest_policy"] = pol
        item["effective_insurance_expiry"] = effective_ins
        ins_days = None
        ins_flag = False
        if effective_ins:
            ins_days = (date.fromisoformat(effective_ins) - ref).days
            ins_flag = ins_days <= win
        svc_days = None
        svc_flag = False
        if item["next_service_date"]:
            svc_days = (date.fromisoformat(item["next_service_date"]) - ref).days
            svc_flag = svc_days <= win
        item["insurance_days_left"] = ins_days
        item["insurance_flagged"] = ins_flag
        item["service_days_left"] = svc_days
        item["service_flagged"] = svc_flag
        item["flagged"] = ins_flag or svc_flag
        item["status_label"] = "Active" if item["status"] == "active" else "Maintenance"
        item["category_label"] = VEHICLE_CATEGORY_LABELS.get(item["vehicle_type"], item["vehicle_type"])
        item["maintenance_reason_label"] = MAINTENANCE_REASON_LABELS.get(item.get("maintenance_reason"))
        items.append(item)
    return items


def update_vehicle_papers(conn, actor_id, vehicle_id, insurance_expiry=None, next_service_date=None, clock=None):
    """Update vehicle insurance and service dates and log activity."""
    vehicle = conn.execute("SELECT id, label FROM vehicles WHERE id = ?", (vehicle_id,)).fetchone()
    if vehicle is None:
        return {"ok": False, "status": 404, "error": "Vehicle not found"}
    ins_val = (insurance_expiry or "").strip() or None
    svc_val = (next_service_date or "").strip() or None
    if ins_val is not None:
        ins_val, ins_err = _validate_iso_date(ins_val, "insurance expiry date")
        if ins_err:
            return {"ok": False, "status": 400, "error": ins_err}
    if svc_val is not None:
        svc_val, svc_err = _validate_iso_date(svc_val, "next service date")
        if svc_err:
            return {"ok": False, "status": 400, "error": svc_err}
    try:
        conn.execute(
            "UPDATE vehicles SET insurance_expiry = ?, next_service_date = ? WHERE id = ?",
            (ins_val, svc_val, vehicle_id),
        )
        log_activity(
            conn,
            actor_id,
            "update_vehicle_papers",
            f"vehicle_id={vehicle_id} ins={ins_val or 'none'} svc={svc_val or 'none'}",
            clock=clock,
        )
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    return {"ok": True, "status": 200}


def get_reminders(conn, today=None, window_days=None):
    """Return in-app reminders for tomorrow's lessons, expiring LLs, and vehicle papers (D-18, D-28)."""
    ref = date.fromisoformat(today) if today else date.fromisoformat(today_ist())
    win = config.REMINDER_WINDOW_DAYS if window_days is None else int(window_days)
    tomorrow_str = (ref + timedelta(days=1)).isoformat()

    lessons_tomorrow = [
        dict(r)
        for r in conn.execute(
            """
            SELECT les.*, lu.name AS learner_name, iu.name AS instructor_name, v.label AS vehicle_label
            FROM lessons les
            JOIN learners l ON l.id = les.learner_id
            JOIN users lu ON lu.id = l.user_id
            JOIN users iu ON iu.id = les.instructor_id
            JOIN vehicles v ON v.id = les.vehicle_id
            WHERE les.lesson_date = ? AND les.status = 'booked'
            ORDER BY les.start_time, les.id
            """,
            (tomorrow_str,),
        ).fetchall()
    ]

    learners_with_ll = conn.execute(
        """
        SELECT l.id, l.ll_number, l.ll_issue_date, l.stage, u.name AS learner_name
        FROM learners l
        JOIN users u ON u.id = l.user_id
        WHERE l.ll_issue_date IS NOT NULL AND l.stage != 'passed'
        ORDER BY l.ll_issue_date
        """
    ).fetchall()
    expiring_licences = []
    for row in learners_with_ll:
        st = ll_expiry_status(row["ll_issue_date"], today=ref.isoformat())
        if st["days_remaining"] <= win:
            expiring_licences.append(
                {
                    "learner_id": row["id"],
                    "learner_name": row["learner_name"],
                    "ll_number": row["ll_number"] or "N/A",
                    "expiry_date": st["expiry_date"],
                    "days_remaining": st["days_remaining"],
                }
            )

    vehicle_alerts = [v for v in get_vehicle_papers(conn, today=ref.isoformat(), window_days=win) if v["flagged"]]

    return {
        "today": ref.isoformat(),
        "tomorrow": tomorrow_str,
        "window_days": win,
        "lessons_tomorrow": lessons_tomorrow,
        "expiring_licences": expiring_licences,
        "vehicle_alerts": vehicle_alerts,
    }


def register_pending_user(conn, name, phone, password, role, gender=None, clock=None):
    """Self-register a pending learner or parent account (D-32, REQ-REG-01)."""
    name = (name or "").strip()
    phone = (phone or "").strip()
    password = password or ""
    role = (role or "").strip()
    gender_val, gender_ok = _normalise_gender(gender)

    if role not in ("learner", "parent"):
        return {"ok": False, "status": 409, "error": "Self-registration is allowed only for learner or parent"}
    if not name or not phone or not password:
        return {"ok": False, "status": 409, "error": "Name, phone, and password are required"}
    if not gender_ok:
        return {"ok": False, "status": 400, "error": "Gender must be male, female, or other"}

    existing = conn.execute("SELECT id FROM users WHERE phone = ?", (phone,)).fetchone()
    if existing is not None:
        return {"ok": False, "status": 409, "error": "Phone number is already registered"}

    try:
        cursor = conn.execute(
            """
            INSERT INTO users (name, phone, password_hash, role, gender, approval_status)
            VALUES (?, ?, ?, ?, ?, 'pending')
            """,
            (name, phone, generate_password_hash(password), role, gender_val),
        )
        user_id = cursor.lastrowid
        log_activity(conn, user_id, "register_user", f"user_id={user_id} role={role} status=pending", clock=clock)
        conn.commit()
    except sqlite3.IntegrityError:
        conn.rollback()
        return {"ok": False, "status": 409, "error": "Phone number is already registered"}
    except Exception:
        conn.rollback()
        raise

    user = dict(
        conn.execute(
            "SELECT id, name, phone, role, approval_status FROM users WHERE id = ?",
            (user_id,),
        ).fetchone()
    )
    return {"ok": True, "status": 200, "user": user}


def required_registration_items(course_name):
    """Return required (docs, signature_required, consent_required) per D-49."""
    if course_name in ("Car Learner", "Car + Licence"):
        return ("id_proof", "address_proof", "photo"), True, True
    if course_name == "Two-Wheeler":
        return (), True, True
    if course_name == "Refresher":
        return ("id_proof",), False, True
    return (), False, True


def register_applicant(
    conn,
    name,
    phone,
    password,
    role,
    gender=None,
    course_id=None,
    pickup_address=None,
    guardian_name=None,
    guardian_phone=None,
    preferred_vehicle_type=None,
    prefer_female_instructor=False,
    has_existing_ll=False,
    ll_number=None,
    ll_issue_date=None,
    consent_accepted=False,
    uploaded_docs=None,
    signature_data=None,
    uploads_dir=None,
    clock=None,
):
    """Transactional self-registration for learners/parents with D-49 validation and audit logs."""
    name = (name or "").strip()
    phone = (phone or "").strip()
    password = password or ""
    role = (role or "").strip()
    gender_val, gender_ok = _normalise_gender(gender)
    has_ll_flag = _as_flag(has_existing_ll)

    if role not in ("learner", "parent"):
        return {"ok": False, "status": 409, "error": "Self-registration is allowed only for learner or parent"}
    if not name or not phone or not password:
        return {"ok": False, "status": 409, "error": "Name, phone, and password are required"}
    if not gender_ok:
        return {"ok": False, "status": 400, "error": "Gender must be male, female, or other"}

    existing = conn.execute("SELECT id FROM users WHERE phone = ?", (phone,)).fetchone()
    if existing is not None:
        return {"ok": False, "status": 409, "error": "Phone number is already registered"}

    selected_course = None
    if role == "learner" and course_id not in (None, ""):
        try:
            cid = int(course_id)
        except (TypeError, ValueError):
            return {"ok": False, "status": 409, "error": "Invalid course selected"}
        selected_course = conn.execute("SELECT * FROM courses WHERE id = ?", (cid,)).fetchone()
        if selected_course is None:
            return {"ok": False, "status": 404, "error": "Selected course not found"}

        pv = (preferred_vehicle_type or "").strip().lower() or None
        if pv is not None and pv not in VALID_VEHICLE_TYPES:
            return {"ok": False, "status": 400, "error": "Preferred vehicle type must be car, scooter_gearless, or bike_geared"}
        if selected_course["name"] == "Two-Wheeler":
            if pv not in ("scooter_gearless", "bike_geared"):
                return {"ok": False, "status": 400, "error": "For Two-Wheeler, please choose scooter_gearless or bike_geared"}
        elif selected_course["vehicle_type"] is not None and pv is not None and pv != selected_course["vehicle_type"]:
            return {"ok": False, "status": 400, "error": "Selected vehicle type does not match the chosen course"}

        ll_num = (ll_number or "").strip() or None
        ll_date = (ll_issue_date or "").strip() or None
        if has_ll_flag:
            if not ll_num:
                return {"ok": False, "status": 400, "error": "LL number and issue date are required when you have an existing LL"}
            if not ll_date:
                return {"ok": False, "status": 400, "error": "LL issue date is required when you have an existing LL"}

        req_docs, req_sig, req_consent = required_registration_items(selected_course["name"])
        doc_labels = {"id_proof": "ID proof", "address_proof": "address proof", "photo": "photo"}
        docs_map = uploaded_docs or {}
        missing = []
        for field in req_docs:
            if field not in docs_map:
                missing.append(doc_labels[field])
        sig_str = (signature_data or "").strip()
        if req_sig and not sig_str:
            missing.append("drawn signature")
        if req_consent and not consent_accepted:
            missing.append("consent confirmation")
        if missing:
            return {
                "ok": False,
                "status": 409,
                "error": f"Missing required items for {selected_course['name']}: {', '.join(missing)}.",
            }
        if sig_str and not sig_str.startswith("data:image/png;base64,"):
            return {"ok": False, "status": 409, "error": "Invalid PNG signature data"}
        for field_key, (label, fname, fbytes) in docs_map.items():
            safe_chk, ext_chk = _safe_filename(fname)
            if safe_chk is None or not _valid_upload_magic(ext_chk, fbytes):
                return {"ok": False, "status": 400, "error": f"{label} must be a valid PDF, JPG, or PNG file"}

    now_str = now_ist(clock).replace(microsecond=0).isoformat()
    learner_id = None
    written_files = []
    try:
        u_cur = conn.execute(
            """
            INSERT INTO users (name, phone, password_hash, role, gender, approval_status)
            VALUES (?, ?, ?, ?, ?, 'pending')
            """,
            (name, phone, generate_password_hash(password), role, gender_val),
        )
        user_id = u_cur.lastrowid

        if role == "learner" and selected_course is not None:
            pv = (preferred_vehicle_type or "").strip().lower() or selected_course["vehicle_type"]
            pickup = (pickup_address or "").strip() or None
            g_name = (guardian_name or "").strip() or None
            g_phone = (guardian_phone or "").strip() or None
            ll_num = (ll_number or "").strip() or None if has_ll_flag else None
            ll_date = (ll_issue_date or "").strip() or None if has_ll_flag else None
            stage = "ll_issued" if has_ll_flag else "enrolled"

            l_cur = conn.execute(
                """
                INSERT INTO learners (
                    user_id, learner_code, access_code, application_no, course_id, stage, prefer_female_instructor,
                    total_lessons, remaining_lessons, ll_number, ll_issue_date,
                    pickup_address, guardian_name, guardian_phone,
                    preferred_vehicle_type, has_existing_ll,
                    consent_accepted, consent_accepted_at, enrolment_locked
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    user_id,
                    utils.generate_learner_code(conn),
                    utils.generate_access_code(),
                    utils.generate_application_no(conn, year=today_ist(clock)[:4]),
                    selected_course["id"],
                    stage,
                    1 if prefer_female_instructor else 0,
                    selected_course["total_lessons"],
                    selected_course["total_lessons"],
                    ll_num,
                    ll_date,
                    pickup,
                    g_name,
                    g_phone,
                    pv,
                    has_ll_flag,
                    1 if consent_accepted else 0,
                    now_str if consent_accepted else None,
                    1 if consent_accepted else 0,
                ),
            )
            learner_id = l_cur.lastrowid

            root = Path(uploads_dir) if uploads_dir is not None else Path(config.UPLOADS_DIR)
            folder = root / str(learner_id)
            for label, fname, fbytes in (uploaded_docs or {}).values():
                safe_name, _ = _safe_filename(fname)
                if safe_name is None:
                    raise ValueError(f"Invalid file type for {label}")
                folder.mkdir(parents=True, exist_ok=True)
                target = folder / safe_name
                target.write_bytes(fbytes)
                written_files.append(target)
                conn.execute(
                    """
                    INSERT INTO learner_documents (learner_id, doc_type, file_path, uploaded_at)
                    VALUES (?, ?, ?, ?)
                    """,
                    (learner_id, label, f"{learner_id}/{safe_name}", now_str),
                )

            sig_str = (signature_data or "").strip()
            if sig_str:
                try:
                    raw_sig = base64.b64decode(sig_str.split(",", 1)[1], validate=True)
                except Exception:
                    conn.rollback()
                    for wf in written_files:
                        if wf.exists():
                            wf.unlink()
                    return {"ok": False, "status": 400, "error": "Corrupt base64 signature data"}
                if not raw_sig.startswith(PNG_MAGIC) or len(raw_sig) > config.MAX_UPLOAD_BYTES:
                    conn.rollback()
                    for wf in written_files:
                        if wf.exists():
                            wf.unlink()
                    return {"ok": False, "status": 409, "error": "Signature must be a valid PNG under 5 MB"}
                folder.mkdir(parents=True, exist_ok=True)
                sig_name = f"signature-{now_ist(clock).strftime('%Y%m%d-%H%M%S')}-{uuid4().hex[:6]}.png"
                sig_target = folder / sig_name
                sig_target.write_bytes(raw_sig)
                written_files.append(sig_target)
                conn.execute(
                    "UPDATE learners SET signature_path = ? WHERE id = ?",
                    (f"{learner_id}/{sig_name}", learner_id),
                )

            log_activity(
                conn,
                user_id,
                "register_learner",
                f"user_id={user_id} learner_id={learner_id} course_id={selected_course['id']} locked=1",
                clock=clock,
            )
        else:
            log_activity(conn, user_id, "register_user", f"user_id={user_id} role={role} status=pending", clock=clock)

        conn.commit()
    except sqlite3.IntegrityError:
        conn.rollback()
        for wf in written_files:
            if wf.exists():
                wf.unlink()
        return {"ok": False, "status": 409, "error": "Phone number is already registered"}
    except Exception:
        conn.rollback()
        for wf in written_files:
            if wf.exists():
                wf.unlink()
        raise

    user = dict(
        conn.execute(
            "SELECT id, name, phone, role, approval_status FROM users WHERE id = ?",
            (user_id,),
        ).fetchone()
    )
    result = {"ok": True, "status": 200, "user": user}
    if learner_id is not None:
        result["learner_id"] = learner_id
    return result


def assign_learner_instructor(conn, actor_id, learner_id, instructor_id, clock=None):
    """Assign an instructor to a learner (D-50), respecting gender preference and categories."""
    learner = conn.execute("SELECT * FROM learners WHERE id = ?", (learner_id,)).fetchone()
    if learner is None:
        return {"ok": False, "status": 404, "error": "Learner not found"}
    inst, inst_err = _get_active_instructor(conn, int(instructor_id))
    if inst_err:
        return inst_err
    if learner["prefer_female_instructor"] and inst["gender"] != "female":
        return {"ok": False, "status": 409, "error": "Female instructor required for this learner"}
    req_cats = _learner_required_categories(conn, learner)
    if not any(_instructor_teaches_category(conn, inst["id"], c) for c in req_cats):
        return {"ok": False, "status": 409, "error": "Instructor does not teach the learner's vehicle category"}

    try:
        conn.execute(
            "UPDATE learners SET assigned_instructor_id = ? WHERE id = ?",
            (inst["id"], learner_id),
        )
        log_activity(
            conn,
            actor_id,
            "assign_instructor",
            f"learner_id={learner_id} instructor_id={inst['id']}",
            clock=clock,
        )
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    return {"ok": True, "status": 200, "learner_id": learner_id, "assigned_instructor_id": inst["id"]}


def _is_instructor_on_approved_leave(conn, instructor_id, on_date):
    """Return True when instructor has an approved leave covering on_date."""
    row = conn.execute(
        """
        SELECT 1 FROM instructor_leaves
        WHERE instructor_id = ? AND status = 'approved'
          AND start_date <= ? AND end_date >= ?
        """,
        (instructor_id, on_date, on_date),
    ).fetchone()
    return row is not None


def choose_balanced_instructor(conn, learner_id, on_date=None, seed=42, clock=None):
    """Pick an active, qualified, non-on-leave instructor with lowest load (D-70), breaking ties with Random(seed)."""
    learner = conn.execute("SELECT * FROM learners WHERE id = ?", (learner_id,)).fetchone()
    if learner is None:
        return None, {"ok": False, "status": 404, "error": "Learner not found"}

    check_date = on_date or today_ist(clock)
    req_cats = _learner_required_categories(conn, learner)
    rows = conn.execute(
        """
        SELECT u.id, u.name, u.gender
        FROM users u
        JOIN instructors i ON i.user_id = u.id
        WHERE u.role = 'instructor' AND u.approval_status = 'approved' AND i.status = 'active'
        ORDER BY u.id
        """
    ).fetchall()

    candidates = []
    for r in rows:
        iid = r["id"]
        if learner["prefer_female_instructor"] and r["gender"] != "female":
            continue
        if not any(_instructor_teaches_category(conn, iid, c) for c in req_cats):
            continue
        if _is_instructor_on_approved_leave(conn, iid, check_date):
            continue
        learner_load = conn.execute(
            """
            SELECT COUNT(*) FROM learners l
            JOIN users u ON u.id = l.user_id
            WHERE l.assigned_instructor_id = ? AND u.approval_status = 'approved'
            """,
            (iid,),
        ).fetchone()[0]
        lesson_load = conn.execute(
            "SELECT COUNT(*) FROM lessons WHERE instructor_id = ? AND status = 'booked'",
            (iid,),
        ).fetchone()[0]
        candidates.append({"id": iid, "name": r["name"], "gender": r["gender"], "load": int(learner_load) + int(lesson_load)})

    if not candidates:
        return None, {
            "ok": False,
            "status": 409,
            "error": "No qualified active instructor is available for this learner's category and preferences",
        }

    min_load = min(c["load"] for c in candidates)
    tied = sorted((c for c in candidates if c["load"] == min_load), key=lambda c: c["id"])
    chosen = random.Random(seed).choice(tied)
    return chosen, None


def review_registration(
    conn,
    actor_id,
    user_id,
    decision,
    docs_verified=False,
    ll_verified=False,
    assigned_instructor_id=None,
    seed=42,
    clock=None,
):
    """Approve or reject a pending user registration (D-32, D-50, D-70, REQ-REG-02, REQ-ASG-01)."""
    if decision not in ("approved", "rejected"):
        return {"ok": False, "status": 409, "error": "Decision must be approved or rejected"}
    user = conn.execute("SELECT id, name, phone, role, approval_status FROM users WHERE id = ?", (user_id,)).fetchone()
    if user is None:
        return {"ok": False, "status": 404, "error": "User not found"}
    if user["approval_status"] != "pending":
        return {"ok": False, "status": 409, "error": "Only pending registrations can be reviewed"}

    learner = None
    if user["role"] == "learner":
        learner = conn.execute("SELECT * FROM learners WHERE user_id = ? ORDER BY id LIMIT 1", (user_id,)).fetchone()

    inst_id = None
    if decision == "approved" and learner is not None:
        if not docs_verified:
            return {"ok": False, "status": 409, "error": "Documents must be verified before approval"}
        approval_date = today_ist(clock)
        if assigned_instructor_id not in (None, ""):
            inst, inst_err = _get_active_instructor(conn, int(assigned_instructor_id))
            if inst_err:
                return inst_err
            if learner["prefer_female_instructor"] and inst["gender"] != "female":
                return {"ok": False, "status": 409, "error": "Female instructor required for this learner"}
            req_cats = _learner_required_categories(conn, learner)
            if not any(_instructor_teaches_category(conn, inst["id"], c) for c in req_cats):
                return {"ok": False, "status": 409, "error": "Instructor does not teach the learner's vehicle category"}
            if _is_instructor_on_approved_leave(conn, inst["id"], approval_date):
                return {"ok": False, "status": 409, "error": "Selected instructor is on approved leave"}
            inst_id = inst["id"]
        else:
            chosen, assign_err = choose_balanced_instructor(conn, learner["id"], on_date=approval_date, seed=seed, clock=clock)
            if assign_err:
                return assign_err
            inst_id = chosen["id"]

    action = "approve_registration" if decision == "approved" else "reject_registration"
    try:
        conn.execute("UPDATE users SET approval_status = ? WHERE id = ?", (decision, user_id))
        if learner is not None and decision == "approved":
            conn.execute(
                """
                UPDATE learners
                SET docs_verified = ?, ll_verified = ?, assigned_instructor_id = COALESCE(?, assigned_instructor_id)
                WHERE id = ?
                """,
                (1 if docs_verified else 0, 1 if ll_verified else 0, inst_id, learner["id"]),
            )
        log_activity(
            conn,
            actor_id,
            action,
            f"user_id={user_id} role={user['role']} decision={decision} docs_verified={bool(docs_verified)} ll_verified={bool(ll_verified)} assigned_instructor_id={inst_id or 'none'}",
            clock=clock,
        )
        conn.commit()
    except Exception:
        conn.rollback()
        raise

    updated = dict(
        conn.execute(
            "SELECT id, name, phone, role, approval_status FROM users WHERE id = ?",
            (user_id,),
        ).fetchone()
    )
    res = {"ok": True, "status": 200, "user": updated}
    if learner is not None and decision == "approved":
        res["assigned_instructor_id"] = inst_id
    return res


def get_instructor_session_card(conn, instructor_id, clock=None):
    """Return current active lesson and next upcoming lesson for an instructor (D-33, REQ-SESS-01)."""
    cur = now_ist(clock)
    today_str = cur.date().isoformat()
    now_hhmm = cur.strftime("%H:%M")

    current_row = conn.execute(
        """
        SELECT les.*, lu.name AS learner_name, v.label AS vehicle_label
        FROM lessons les
        JOIN learners l ON l.id = les.learner_id
        JOIN users lu ON lu.id = l.user_id
        JOIN vehicles v ON v.id = les.vehicle_id
        WHERE les.instructor_id = ? AND les.lesson_date = ?
          AND les.status = 'booked'
          AND les.start_time <= ? AND ? < les.end_time
        ORDER BY les.start_time, les.id
        LIMIT 1
        """,
        (instructor_id, today_str, now_hhmm, now_hhmm),
    ).fetchone()

    next_row = conn.execute(
        """
        SELECT les.*, lu.name AS learner_name, v.label AS vehicle_label
        FROM lessons les
        JOIN learners l ON l.id = les.learner_id
        JOIN users lu ON lu.id = l.user_id
        JOIN vehicles v ON v.id = les.vehicle_id
        WHERE les.instructor_id = ? AND les.status = 'booked'
          AND (
            (les.lesson_date = ? AND les.start_time > ?)
            OR les.lesson_date > ?
          )
        ORDER BY les.lesson_date, les.start_time, les.id
        LIMIT 1
        """,
        (instructor_id, today_str, now_hhmm, today_str),
    ).fetchone()

    return {
        "today": today_str,
        "now_time": now_hhmm,
        "current_lesson": dict(current_row) if current_row else None,
        "next_lesson": dict(next_row) if next_row else None,
    }


def get_learner_timeline(conn, learner_id):
    """Return course lesson_plans with current lesson marked, plus learner's lessons and assessments (D-39, D-40)."""
    learner = conn.execute(
        """
        SELECT l.*, u.name, u.phone, c.name AS course_name, c.lesson_minutes
        FROM learners l
        JOIN users u ON u.id = l.user_id
        JOIN courses c ON c.id = l.course_id
        WHERE l.id = ?
        """,
        (learner_id,),
    ).fetchone()
    if learner is None:
        return None

    plans = [
        dict(r)
        for r in conn.execute(
            "SELECT * FROM lesson_plans WHERE course_id = ? ORDER BY lesson_no",
            (learner["course_id"],),
        ).fetchall()
    ]
    completed_count = conn.execute(
        "SELECT COUNT(*) FROM lessons WHERE learner_id = ? AND status = 'completed'",
        (learner_id,),
    ).fetchone()[0]

    current_no = min(completed_count + 1, len(plans)) if plans else None
    for p in plans:
        if p["lesson_type"] == "topic":
            p["timeline_state"] = "topic"
        elif p["lesson_no"] <= completed_count:
            p["timeline_state"] = "completed"
        elif p["lesson_no"] == current_no:
            p["timeline_state"] = "current"
        else:
            p["timeline_state"] = "upcoming"

    lessons = [
        dict(r)
        for r in conn.execute(
            """
            SELECT les.*, iu.name AS instructor_name, v.label AS vehicle_label
            FROM lessons les
            JOIN users iu ON iu.id = les.instructor_id
            JOIN vehicles v ON v.id = les.vehicle_id
            WHERE les.learner_id = ?
            ORDER BY les.lesson_date DESC, les.start_time DESC, les.id DESC
            """,
            (learner_id,),
        ).fetchall()
    ]

    assessments = [
        dict(r)
        for r in conn.execute(
            """
            SELECT ar.*, les.lesson_date, les.start_time
            FROM assessment_requests ar
            LEFT JOIN lessons les ON les.id = ar.lesson_id
            WHERE ar.learner_id = ?
            ORDER BY ar.id DESC
            """,
            (learner_id,),
        ).fetchall()
    ]

    return {
        "learner": dict(learner),
        "plans": plans,
        "completed_count": completed_count,
        "current_lesson_no": current_no,
        "lessons": lessons,
        "assessments": assessments,
    }


def create_assessment_request(conn, actor_id, learner_id, lesson_id=None, note="", clock=None):
    """Create an open assessment request for a learner and log activity (D-40, REQ-LES-02)."""
    learner = conn.execute("SELECT id FROM learners WHERE id = ?", (learner_id,)).fetchone()
    if learner is None:
        return {"ok": False, "status": 404, "error": "Learner not found"}
    lid_val = int(lesson_id) if lesson_id not in (None, "") else None
    if lid_val is not None:
        les = conn.execute("SELECT learner_id FROM lessons WHERE id = ?", (lid_val,)).fetchone()
        if les is None:
            return {"ok": False, "status": 404, "error": "Lesson not found"}
        if les["learner_id"] != learner_id:
            return {"ok": False, "status": 403, "error": "Lesson does not belong to learner"}

    note_text = (note or "").strip()
    now_str = now_ist(clock).replace(microsecond=0).isoformat()
    try:
        cur = conn.execute(
            """
            INSERT INTO assessment_requests (learner_id, lesson_id, note, status, created_at)
            VALUES (?, ?, ?, 'open', ?)
            """,
            (learner_id, lid_val, note_text, now_str),
        )
        req_id = cur.lastrowid
        log_activity(
            conn,
            actor_id,
            "request_assessment",
            f"assessment_id={req_id} learner_id={learner_id} lesson_id={lid_val or 'none'}",
            clock=clock,
        )
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    row = dict(conn.execute("SELECT * FROM assessment_requests WHERE id = ?", (req_id,)).fetchone())
    return {"ok": True, "status": 200, "assessment": row}


def close_assessment_request(conn, actor_id, request_id, office_note="", clock=None):
    """Close an open assessment request with an office note and log activity (D-40, REQ-LES-02)."""
    row = conn.execute("SELECT * FROM assessment_requests WHERE id = ?", (request_id,)).fetchone()
    if row is None:
        return {"ok": False, "status": 404, "error": "Assessment request not found"}
    if row["status"] != "open":
        return {"ok": False, "status": 409, "error": "Assessment request is already closed"}

    note_text = (office_note or "").strip()
    now_str = now_ist(clock).replace(microsecond=0).isoformat()
    try:
        conn.execute(
            "UPDATE assessment_requests SET status = 'closed', office_note = ?, closed_at = ? WHERE id = ?",
            (note_text, now_str, request_id),
        )
        log_activity(
            conn,
            actor_id,
            "close_assessment",
            f"assessment_id={request_id} learner_id={row['learner_id']}",
            clock=clock,
        )
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    updated = dict(conn.execute("SELECT * FROM assessment_requests WHERE id = ?", (request_id,)).fetchone())
    return {"ok": True, "status": 200, "assessment": updated}


def search_learners(conn, query=""):
    """Search learners by name, phone, 4-digit learner_code, or application_no using parameterized LIKE."""
    clean = (query or "").strip()
    if not clean:
        rows = conn.execute(
            """
            SELECT l.*, u.name, u.phone, u.approval_status,
                   c.name AS course_name, c.lesson_minutes, c.vehicle_type
            FROM learners l
            JOIN users u ON u.id = l.user_id
            JOIN courses c ON c.id = l.course_id
            ORDER BY l.id
            """
        ).fetchall()
        return [dict(r) for r in rows]

    like = f"%{clean}%"
    rows = conn.execute(
        """
        SELECT l.*, u.name, u.phone, u.approval_status,
               c.name AS course_name, c.lesson_minutes, c.vehicle_type
        FROM learners l
        JOIN users u ON u.id = l.user_id
        JOIN courses c ON c.id = l.course_id
        WHERE u.name LIKE ?
           OR u.phone LIKE ?
           OR l.learner_code LIKE ?
           OR l.application_no LIKE ?
        ORDER BY l.id
        """,
        (like, like, like, like),
    ).fetchall()
    return [dict(r) for r in rows]


PARENT_LOOKUP_GENERIC_ERROR = "We could not match those details. Please check your learner code and access code."
PARENT_LOOKUP_MAX_FAILURES = 5
PARENT_LOOKUP_LOCK_MINUTES = 15


def lookup_parent_progress(conn, learner_code, access_code, clock=None):
    """Read-only parent lookup by 4-digit learner_code + 6-digit access_code with 15-min lockout (D-66)."""
    l_code = (learner_code or "").strip()
    a_code = (access_code or "").strip()
    now_dt = now_ist(clock)
    now_iso = now_dt.replace(microsecond=0).isoformat()

    is_4digit = bool(re.fullmatch(r"\d{4}", l_code))
    is_6digit = bool(re.fullmatch(r"\d{6}", a_code))

    attempt = None
    if is_4digit:
        attempt = conn.execute(
            "SELECT learner_code, failed_count, locked_until FROM parent_lookup_attempts WHERE learner_code = ?",
            (l_code,),
        ).fetchone()
        if attempt is not None and attempt["locked_until"]:
            locked_dt = datetime.fromisoformat(attempt["locked_until"])
            if locked_dt.tzinfo is None:
                locked_dt = locked_dt.replace(tzinfo=IST)
            if now_dt < locked_dt:
                return {"ok": False, "status": 400, "locked": True, "error": PARENT_LOOKUP_GENERIC_ERROR}

    row = None
    if is_4digit and is_6digit:
        row = conn.execute(
            """
            SELECT l.id, l.learner_code, l.access_code, l.course_id, l.stage,
                   l.total_lessons, l.remaining_lessons,
                   u.name AS learner_name, u.approval_status, c.name AS course_name
            FROM learners l
            JOIN users u ON u.id = l.user_id
            JOIN courses c ON c.id = l.course_id
            WHERE l.learner_code = ? AND u.approval_status = 'approved'
            """,
            (l_code,),
        ).fetchone()

    matched = (
        is_4digit
        and is_6digit
        and row is not None
        and row["access_code"] is not None
        and hmac.compare_digest(row["access_code"], a_code)
    )
    if not matched:
        if is_4digit:
            prev_count = 0
            if attempt is not None:
                if attempt["locked_until"]:
                    locked_dt = datetime.fromisoformat(attempt["locked_until"])
                    if locked_dt.tzinfo is None:
                        locked_dt = locked_dt.replace(tzinfo=IST)
                    if now_dt < locked_dt:
                        prev_count = attempt["failed_count"]
                    else:
                        prev_count = 0
                else:
                    prev_count = attempt["failed_count"]
            new_count = prev_count + 1
            locked_until = (
                (now_dt + timedelta(minutes=PARENT_LOOKUP_LOCK_MINUTES)).replace(microsecond=0).isoformat()
                if new_count >= PARENT_LOOKUP_MAX_FAILURES
                else None
            )
            conn.execute(
                """
                INSERT INTO parent_lookup_attempts (learner_code, failed_count, locked_until, updated_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(learner_code) DO UPDATE SET
                    failed_count = excluded.failed_count,
                    locked_until = excluded.locked_until,
                    updated_at = excluded.updated_at
                """,
                (l_code, new_count, locked_until, now_iso),
            )
            conn.commit()
        return {"ok": False, "status": 400, "error": PARENT_LOOKUP_GENERIC_ERROR}

    if attempt is not None:
        conn.execute("DELETE FROM parent_lookup_attempts WHERE learner_code = ?", (l_code,))
        conn.commit()

    timeline_data = get_learner_timeline(conn, row["id"]) or {"plans": []}
    timeline = [
        {
            "lesson_no": p["lesson_no"],
            "lesson_type": p["lesson_type"],
            "title": p["title"],
            "goals": p["goals"],
            "timeline_state": p["timeline_state"],
        }
        for p in timeline_data["plans"]
    ]

    lesson_rows = conn.execute(
        """
        SELECT id, lesson_date, start_time, end_time, lesson_type, status, skill_notes
        FROM lessons
        WHERE learner_id = ?
        ORDER BY lesson_date DESC, start_time DESC, id DESC
        """,
        (row["id"],),
    ).fetchall()
    lessons = []
    for les in lesson_rows:
        lessons.append(
            {
                "lesson_date": les["lesson_date"],
                "start_time": les["start_time"],
                "end_time": les["end_time"],
                "lesson_type": les["lesson_type"],
                "status": les["status"],
                "skill_notes": les["skill_notes"],
                "ratings": get_lesson_ratings(conn, les["id"]),
            }
        )

    completed_count = conn.execute(
        "SELECT COUNT(*) FROM lessons WHERE learner_id = ? AND status = 'completed'",
        (row["id"],),
    ).fetchone()[0]
    first_name = (row["learner_name"] or "").strip().split()[0] if (row["learner_name"] or "").strip() else ""

    return {
        "ok": True,
        "status": 200,
        "projection": {
            "first_name": first_name,
            "course_name": row["course_name"],
            "stage": row["stage"],
            "total_lessons": row["total_lessons"],
            "remaining_lessons": row["remaining_lessons"],
            "completed_count": completed_count,
            "timeline": timeline,
            "lessons": lessons,
        },
    }


def update_course_fee(conn, actor_id, course_id, fee_paise, extra_lesson_rate_paise=None, clock=None):
    """Update a course fee in integer paise and log activity."""
    course = conn.execute("SELECT * FROM courses WHERE id = ?", (course_id,)).fetchone()
    if course is None:
        return {"ok": False, "status": 404, "error": "Course not found"}
    try:
        fee_val = int(fee_paise)
        extra_val = int(extra_lesson_rate_paise) if extra_lesson_rate_paise is not None else course["extra_lesson_rate_paise"]
    except (TypeError, ValueError):
        return {"ok": False, "status": 400, "error": "Course fee must be a whole number"}
    if fee_val < 0 or extra_val < 0:
        return {"ok": False, "status": 400, "error": "Course fee cannot be negative"}

    try:
        conn.execute(
            "UPDATE courses SET fee_paise = ?, extra_lesson_rate_paise = ? WHERE id = ?",
            (fee_val, extra_val, course_id),
        )
        log_activity(
            conn,
            actor_id,
            "update_course",
            f"course_id={course_id} fee_paise={fee_val} extra_paise={extra_val}",
            clock=clock,
        )
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    return {"ok": True, "status": 200}


def apply_instructor_leave(conn, actor_id, instructor_id, start_date, end_date, reason, clock=None):
    """Submit a pending leave request for an active instructor (D-67, REQ-LEV-01)."""
    inst, inst_err = _get_active_instructor(conn, instructor_id)
    if inst_err:
        return inst_err
    s_date, s_err = _validate_iso_date(start_date, "start date")
    if s_err:
        return {"ok": False, "status": 400, "error": s_err}
    e_date, e_err = _validate_iso_date(end_date, "end date")
    if e_err:
        return {"ok": False, "status": 400, "error": e_err}
    if e_date < s_date:
        return {"ok": False, "status": 400, "error": "End date cannot be before start date"}
    clean_reason = (reason or "").strip()
    if not clean_reason:
        return {"ok": False, "status": 400, "error": "Leave reason is required"}

    overlap = conn.execute(
        """
        SELECT id FROM instructor_leaves
        WHERE instructor_id = ? AND status IN ('pending', 'approved')
          AND start_date <= ? AND end_date >= ?
        """,
        (instructor_id, e_date, s_date),
    ).fetchone()
    if overlap is not None:
        return {"ok": False, "status": 409, "error": "Instructor already has a pending or approved leave on those dates"}

    now_str = now_ist(clock).replace(microsecond=0).isoformat()
    try:
        cursor = conn.execute(
            """
            INSERT INTO instructor_leaves (instructor_id, start_date, end_date, reason, status, created_at)
            VALUES (?, ?, ?, ?, 'pending', ?)
            """,
            (instructor_id, s_date, e_date, clean_reason, now_str),
        )
        leave_id = cursor.lastrowid
        log_activity(
            conn,
            actor_id,
            "apply_leave",
            f"leave_id={leave_id} instructor_id={instructor_id} {s_date}..{e_date}",
            clock=clock,
        )
        conn.commit()
    except Exception:
        conn.rollback()
        raise

    leave = dict(conn.execute("SELECT * FROM instructor_leaves WHERE id = ?", (leave_id,)).fetchone())
    return {"ok": True, "status": 200, "leave": leave}


def _next_working_day_after_leave(conn, instructor_id, lesson_date_str, leave_end_str):
    """Return first date after leave_end_str (and lesson_date_str) where instructor is not on approved leave."""
    cur = max(date.fromisoformat(lesson_date_str), date.fromisoformat(leave_end_str)) + timedelta(days=1)
    while _is_instructor_on_approved_leave(conn, instructor_id, cur.isoformat()):
        cur += timedelta(days=1)
    return cur.isoformat()


def _can_instructor_take_lesson_slot(conn, instructor_id, learner_id, vehicle_id, on_date, start_time, end_time, lesson_id):
    """Return True if target slot has valid hours, no lunch, no leave, no block, and no instructor/vehicle/learner overlap."""
    if not _check_operating_hours(start_time, end_time) or _overlaps_fixed_lunch(start_time, end_time):
        return False
    if _is_instructor_on_approved_leave(conn, instructor_id, on_date):
        return False
    if _has_block_overlap(conn, instructor_id, on_date, start_time, end_time):
        return False
    if _has_overlap(conn, "instructor_id", instructor_id, on_date, start_time, end_time, exclude_lesson_id=lesson_id):
        return False
    if _has_overlap(conn, "vehicle_id", vehicle_id, on_date, start_time, end_time, exclude_lesson_id=lesson_id):
        return False
    if _has_overlap(conn, "learner_id", learner_id, on_date, start_time, end_time, exclude_lesson_id=lesson_id):
        return False
    return True


def review_instructor_leave(conn, actor_id, leave_id, decision, clock=None):
    """Approve or reject instructor leave in one transaction with cascading reschedule (D-67, REQ-LEV-01)."""
    clean_dec = (decision or "").strip().lower()
    if clean_dec not in ("approved", "rejected"):
        return {"ok": False, "status": 400, "error": "Decision must be approved or rejected"}

    leave = conn.execute("SELECT * FROM instructor_leaves WHERE id = ?", (leave_id,)).fetchone()
    if leave is None:
        return {"ok": False, "status": 404, "error": "Leave request not found"}
    if leave["status"] != "pending":
        return {"ok": False, "status": 409, "error": "Leave request has already been reviewed"}

    now_str = now_ist(clock).replace(microsecond=0).isoformat()
    rescheduled = []
    needs_reschedule = []

    try:
        conn.execute(
            """
            UPDATE instructor_leaves
            SET status = ?, reviewed_by = ?, reviewed_at = ?
            WHERE id = ?
            """,
            (clean_dec, actor_id, now_str, leave_id),
        )

        if clean_dec == "approved":
            affected = conn.execute(
                """
                SELECT les.*, l.prefer_female_instructor, v.vehicle_type, v.status AS vehicle_status
                FROM lessons les
                JOIN learners l ON l.id = les.learner_id
                JOIN vehicles v ON v.id = les.vehicle_id
                WHERE les.instructor_id = ? AND les.status = 'booked'
                  AND les.lesson_date >= ? AND les.lesson_date <= ?
                ORDER BY les.lesson_date, les.start_time, les.id
                """,
                (leave["instructor_id"], leave["start_date"], leave["end_date"]),
            ).fetchall()

            qual_rows = conn.execute(
                """
                SELECT u.id, u.gender
                FROM users u
                JOIN instructors i ON i.user_id = u.id
                WHERE u.role = 'instructor' AND u.approval_status = 'approved'
                  AND i.status = 'active' AND u.id != ?
                ORDER BY u.id
                """,
                (leave["instructor_id"],),
            ).fetchall()

            for les in affected:
                next_day = _next_working_day_after_leave(
                    conn, leave["instructor_id"], les["lesson_date"], leave["end_date"]
                )
                if (
                    les["vehicle_status"] == "active"
                    and _can_instructor_take_lesson_slot(
                        conn,
                        leave["instructor_id"],
                        les["learner_id"],
                        les["vehicle_id"],
                        next_day,
                        les["start_time"],
                        les["end_time"],
                        les["id"],
                    )
                ):
                    conn.execute(
                        "UPDATE lessons SET lesson_date = ? WHERE id = ?",
                        (next_day, les["id"]),
                    )
                    rescheduled.append({"lesson_id": les["id"], "mode": "next_day", "lesson_date": next_day})
                    continue

                backup_inst_id = None
                for cand in qual_rows:
                    cid = cand["id"]
                    if les["prefer_female_instructor"] and cand["gender"] != "female":
                        continue
                    if not _instructor_teaches_category(conn, cid, les["vehicle_type"]):
                        continue
                    if _can_instructor_take_lesson_slot(
                        conn,
                        cid,
                        les["learner_id"],
                        les["vehicle_id"],
                        les["lesson_date"],
                        les["start_time"],
                        les["end_time"],
                        les["id"],
                    ):
                        backup_inst_id = cid
                        break

                if backup_inst_id is not None:
                    conn.execute(
                        "UPDATE lessons SET instructor_id = ? WHERE id = ?",
                        (backup_inst_id, les["id"]),
                    )
                    rescheduled.append({"lesson_id": les["id"], "mode": "reassigned_instructor", "instructor_id": backup_inst_id})
                else:
                    conn.execute(
                        "UPDATE lessons SET status = 'needs_reschedule' WHERE id = ?",
                        (les["id"],),
                    )
                    needs_reschedule.append(les["id"])

            log_activity(
                conn,
                actor_id,
                "approve_leave",
                f"leave_id={leave_id} instructor_id={leave['instructor_id']} moved={len(rescheduled)} needs_reschedule={len(needs_reschedule)}",
                clock=clock,
            )
        else:
            log_activity(
                conn,
                actor_id,
                "reject_leave",
                f"leave_id={leave_id} instructor_id={leave['instructor_id']}",
                clock=clock,
            )
        conn.commit()
    except Exception:
        conn.rollback()
        raise

    updated_leave = dict(conn.execute("SELECT * FROM instructor_leaves WHERE id = ?", (leave_id,)).fetchone())
    return {
        "ok": True,
        "status": 200,
        "leave": updated_leave,
        "rescheduled": rescheduled,
        "needs_reschedule": needs_reschedule,
    }


def get_office_income_report(conn, date_from=None, date_to=None, method=None):
    """Read-only office income report with date range, payment method, and daily cash register summary (D-73)."""
    clean_from = None
    if date_from not in (None, ""):
        clean_from, f_err = _validate_iso_date(date_from, "from date")
        if f_err:
            return {"ok": False, "status": 400, "error": f_err}
    clean_to = None
    if date_to not in (None, ""):
        clean_to, t_err = _validate_iso_date(date_to, "to date")
        if t_err:
            return {"ok": False, "status": 400, "error": t_err}
    if clean_from and clean_to and clean_to < clean_from:
        return {"ok": False, "status": 400, "error": "To date cannot be before from date"}

    clean_method = (method or "").strip().lower() or None
    if clean_method == "all":
        clean_method = None
    if clean_method is not None and clean_method not in METHOD_LABELS:
        return {"ok": False, "status": 400, "error": "Invalid payment method filter"}

    rows = conn.execute(
        """
        SELECT p.*, l.learner_code, u.name AS learner_name, c.name AS course_name, ru.name AS recorded_by_name
        FROM payments p
        JOIN learners l ON l.id = p.learner_id
        JOIN users u ON u.id = l.user_id
        JOIN courses c ON c.id = l.course_id
        JOIN users ru ON ru.id = p.recorded_by
        WHERE (? IS NULL OR p.paid_at >= ?)
          AND (? IS NULL OR p.paid_at <= ?)
          AND (? IS NULL OR p.method = ?)
        ORDER BY p.paid_at DESC, p.id DESC
        """,
        (clean_from, clean_from, clean_to, clean_to, clean_method, clean_method),
    ).fetchall()

    payments = []
    daily_cash_map = {}
    total_school = 0
    total_gst = 0
    total_govt = 0
    total_paid = 0
    cash_count = 0
    cash_total = 0

    for row in rows:
        item = dict(row)
        item["method_label"] = METHOD_LABELS.get(item["method"], item["method"])
        payments.append(item)
        total_school += int(item["school_fee_paise"])
        total_gst += int(item["gst_amount_paise"])
        total_govt += int(item["govt_rto_fee_paise"])
        total_paid += int(item["amount_paid_paise"])
        if item["method"] == "cash":
            cash_count += 1
            cash_total += int(item["amount_paid_paise"])
            day = item["paid_at"]
            entry = daily_cash_map.setdefault(day, {"paid_at": day, "count": 0, "total_paise": 0})
            entry["count"] += 1
            entry["total_paise"] += int(item["amount_paid_paise"])

    daily_cash = sorted(daily_cash_map.values(), key=lambda d: d["paid_at"], reverse=True)
    return {
        "ok": True,
        "status": 200,
        "filters": {"date_from": clean_from or "", "date_to": clean_to or "", "method": clean_method or ""},
        "payments": payments,
        "daily_cash": daily_cash,
        "summary": {
            "receipt_count": len(payments),
            "total_school_paise": total_school,
            "total_gst_paise": total_gst,
            "total_govt_paise": total_govt,
            "total_paid_paise": total_paid,
            "cash_count": cash_count,
            "cash_total_paise": cash_total,
        },
    }


def list_needs_reschedule_lessons(conn):
    """Return lessons with status 'needs_reschedule' for the office reschedule queue (D-67)."""
    rows = conn.execute(
        """
        SELECT les.*, lu.name AS learner_name, l.learner_code, l.prefer_female_instructor,
               l.preferred_vehicle_type, c.name AS course_name, c.lesson_minutes,
               c.vehicle_type AS course_vehicle_type,
               iu.name AS instructor_name, v.label AS vehicle_label, v.vehicle_type AS vehicle_type
        FROM lessons les
        JOIN learners l ON l.id = les.learner_id
        JOIN users lu ON lu.id = l.user_id
        JOIN courses c ON c.id = l.course_id
        JOIN users iu ON iu.id = les.instructor_id
        JOIN vehicles v ON v.id = les.vehicle_id
        WHERE les.status = 'needs_reschedule'
        ORDER BY les.lesson_date, les.start_time, les.id
        """
    ).fetchall()
    return [dict(r) for r in rows]


def rebook_reschedule_lesson(conn, actor_id, lesson_id, instructor_id, vehicle_id, lesson_date, start_time, clock=None):
    """Rebook a 'needs_reschedule' lesson using all standard booking rules (D-67)."""
    clean_date, date_err = _validate_iso_date(lesson_date, "lesson date")
    if date_err:
        return {"ok": False, "status": 400, "error": date_err}

    lesson = conn.execute("SELECT * FROM lessons WHERE id = ?", (lesson_id,)).fetchone()
    if lesson is None:
        return {"ok": False, "status": 404, "error": "Lesson not found"}
    if lesson["status"] != "needs_reschedule":
        return {"ok": False, "status": 409, "error": "Only needs_reschedule lessons can be rebooked from this queue"}

    learner = conn.execute(
        """
        SELECT l.*, c.lesson_minutes, c.vehicle_type AS course_vehicle_type, c.name AS course_name
        FROM learners l
        JOIN courses c ON c.id = l.course_id
        WHERE l.id = ?
        """,
        (lesson["learner_id"],),
    ).fetchone()
    instructor, inst_err = _get_active_instructor(conn, instructor_id)
    if inst_err:
        return inst_err
    if learner["prefer_female_instructor"] and instructor["gender"] != "female":
        return {"ok": False, "status": 409, "error": "Female instructor required for this learner"}

    vehicle = conn.execute("SELECT id, vehicle_type, status FROM vehicles WHERE id = ?", (vehicle_id,)).fetchone()
    if vehicle is None or vehicle["status"] != "active":
        return {"ok": False, "status": 409, "error": "Vehicle is not available"}
    allowed_types = _allowed_vehicle_types_for_learner(
        learner["course_name"], learner["course_vehicle_type"], learner["preferred_vehicle_type"]
    )
    if vehicle["vehicle_type"] not in allowed_types:
        return {"ok": False, "status": 409, "error": "Vehicle type does not match course or chosen category"}
    if not _instructor_teaches_category(conn, instructor_id, vehicle["vehicle_type"]):
        return {"ok": False, "status": 409, "error": "Instructor does not teach this vehicle category"}

    end_time, time_err = _validate_time_range(start_time, learner["lesson_minutes"])
    if time_err:
        return {"ok": False, "status": 400, "error": time_err}
    if not _check_operating_hours(start_time, end_time):
        return {
            "ok": False,
            "status": 409,
            "error": f"Lesson must be within {config.OPERATING_START} to {config.OPERATING_END}",
        }
    if _overlaps_fixed_lunch(start_time, end_time):
        return {
            "ok": False,
            "status": 409,
            "error": f"Lesson cannot overlap lunch break ({config.LUNCH_START} to {config.LUNCH_END})",
        }
    if _is_instructor_on_approved_leave(conn, instructor_id, clean_date):
        return {"ok": False, "status": 409, "error": "Instructor is on approved leave on this date"}
    if _has_block_overlap(conn, instructor_id, clean_date, start_time, end_time):
        return {"ok": False, "status": 409, "error": "Instructor is blocked in this slot"}
    if _has_overlap(conn, "instructor_id", instructor_id, clean_date, start_time, end_time, exclude_lesson_id=lesson_id):
        return {"ok": False, "status": 409, "error": "Instructor already booked in this slot"}
    if _has_overlap(conn, "vehicle_id", vehicle_id, clean_date, start_time, end_time, exclude_lesson_id=lesson_id):
        return {"ok": False, "status": 409, "error": "Vehicle already booked in this slot"}
    if _has_overlap(conn, "learner_id", lesson["learner_id"], clean_date, start_time, end_time, exclude_lesson_id=lesson_id):
        return {"ok": False, "status": 409, "error": "Learner already booked in this slot"}

    try:
        conn.execute(
            """
            UPDATE lessons
            SET instructor_id = ?, vehicle_id = ?, lesson_date = ?, start_time = ?, end_time = ?, status = 'booked'
            WHERE id = ?
            """,
            (instructor_id, vehicle_id, clean_date, start_time, end_time, lesson_id),
        )
        log_activity(
            conn,
            actor_id,
            "rebook_reschedule",
            f"lesson_id={lesson_id} instructor_id={instructor_id} vehicle_id={vehicle_id} {clean_date} {start_time}-{end_time}",
            clock=clock,
        )
        conn.commit()
    except Exception:
        conn.rollback()
        raise

    updated = dict(conn.execute("SELECT * FROM lessons WHERE id = ?", (lesson_id,)).fetchone())
    return {"ok": True, "status": 200, "lesson": updated}


def list_instructor_leaves(conn, instructor_id):
    """List all leave requests submitted by an instructor ordered newest first (D-67)."""
    rows = conn.execute(
        """
        SELECT il.*, ru.name AS reviewed_by_name
        FROM instructor_leaves il
        LEFT JOIN users ru ON ru.id = il.reviewed_by
        WHERE il.instructor_id = ?
        ORDER BY il.id DESC
        """,
        (instructor_id,),
    ).fetchall()
    return [dict(r) for r in rows]


def is_learner_assigned_to_instructor(conn, learner_id, instructor_id):
    """Return True if learner is assigned to or has had a lesson with instructor_id (D-71)."""
    row = conn.execute("SELECT assigned_instructor_id FROM learners WHERE id = ?", (learner_id,)).fetchone()
    if row is None:
        return False
    if row["assigned_instructor_id"] == instructor_id:
        return True
    taught = conn.execute(
        "SELECT 1 FROM lessons WHERE learner_id = ? AND instructor_id = ? LIMIT 1",
        (learner_id, instructor_id),
    ).fetchone()
    return taught is not None


def search_learners_for_instructor(conn, instructor_id, query=""):
    """Search all learners by name without exposing PII (phone, address, guardian phone, LL) (D-71)."""
    clean = (query or "").strip()
    base_sql = """
        SELECT l.id, u.name, c.name AS course_name, l.stage, l.assigned_instructor_id
        FROM learners l
        JOIN users u ON u.id = l.user_id
        JOIN courses c ON c.id = l.course_id
    """
    if clean:
        rows = conn.execute(base_sql + " WHERE u.name LIKE ? ORDER BY u.name, l.id", (f"%{clean}%",)).fetchall()
    else:
        rows = conn.execute(base_sql + " ORDER BY u.name, l.id").fetchall()

    taught_ids = {
        r["learner_id"]
        for r in conn.execute(
            "SELECT DISTINCT learner_id FROM lessons WHERE instructor_id = ?",
            (instructor_id,),
        ).fetchall()
    }
    results = []
    for r in rows:
        is_assigned = (r["assigned_instructor_id"] == instructor_id) or (r["id"] in taught_ids)
        results.append(
            {
                "id": r["id"],
                "name": r["name"],
                "course_name": r["course_name"],
                "stage": r["stage"],
                "is_assigned": is_assigned,
            }
        )
    return results


def get_instructor_learner_view(conn, instructor_id, learner_id):
    """PII-safe learner timeline + notes + ratings view for instructors (D-71)."""
    row = conn.execute(
        """
        SELECT l.id, u.name, c.name AS course_name, c.id AS course_id, l.stage
        FROM learners l
        JOIN users u ON u.id = l.user_id
        JOIN courses c ON c.id = l.course_id
        WHERE l.id = ?
        """,
        (learner_id,),
    ).fetchone()
    if row is None:
        return None

    is_assigned = is_learner_assigned_to_instructor(conn, learner_id, instructor_id)
    plans = [
        dict(r)
        for r in conn.execute(
            "SELECT lesson_no, lesson_type, title, goals, status FROM lesson_plans WHERE course_id = ? ORDER BY lesson_no",
            (row["course_id"],),
        ).fetchall()
    ]
    completed_count = conn.execute(
        "SELECT COUNT(*) FROM lessons WHERE learner_id = ? AND status = 'completed'",
        (learner_id,),
    ).fetchone()[0]
    current_no = min(completed_count + 1, len(plans)) if plans else None
    for p in plans:
        if p["lesson_type"] == "topic":
            p["timeline_state"] = "topic"
        elif p["lesson_no"] <= completed_count:
            p["timeline_state"] = "completed"
        elif p["lesson_no"] == current_no:
            p["timeline_state"] = "current"
        else:
            p["timeline_state"] = "upcoming"

    lessons = []
    for r in conn.execute(
        """
        SELECT les.id, les.lesson_date, les.start_time, les.end_time, les.lesson_type,
               les.status, les.skill_notes, les.instructor_id,
               iu.name AS instructor_name, v.label AS vehicle_label
        FROM lessons les
        JOIN users iu ON iu.id = les.instructor_id
        JOIN vehicles v ON v.id = les.vehicle_id
        WHERE les.learner_id = ?
        ORDER BY les.lesson_date DESC, les.start_time DESC, les.id DESC
        """,
        (learner_id,),
    ).fetchall():
        item = dict(r)
        item["ratings"] = get_lesson_ratings(conn, item["id"])
        item["can_edit"] = is_assigned and item["instructor_id"] == instructor_id and item["status"] == "completed"
        lessons.append(item)

    return {
        "learner": {
            "id": row["id"],
            "name": row["name"],
            "course_name": row["course_name"],
            "stage": row["stage"],
            "is_assigned": is_assigned,
        },
        "plans": plans,
        "completed_count": completed_count,
        "current_lesson_no": current_no,
        "lessons": lessons,
    }


def get_learner_account_overview(conn, learner_id):
    """Return learner account section: learner_code, access_code, instructor, timeline, payment history (D-74)."""
    row = conn.execute(
        """
        SELECT l.id, l.learner_code, l.access_code, l.stage, l.remaining_lessons,
               l.preferred_vehicle_type, l.assigned_instructor_id,
               u.name, u.phone,
               c.name AS course_name, c.lesson_minutes,
               iu.name AS instructor_name, iu.phone AS instructor_phone
        FROM learners l
        JOIN users u ON u.id = l.user_id
        JOIN courses c ON c.id = l.course_id
        LEFT JOIN users iu ON iu.id = l.assigned_instructor_id
        WHERE l.id = ?
        """,
        (learner_id,),
    ).fetchone()
    if row is None:
        return None
    timeline = get_learner_timeline(conn, learner_id)
    payment_history = get_learner_payment_history(conn, learner_id)
    return {
        "learner": dict(row),
        "timeline": timeline,
        "payment_history": payment_history,
    }


def add_vehicle_fuel_log(conn, actor_id, vehicle_id, log_date, litres, amount_paise, odometer=None, clock=None):
    """Record a vehicle fuel log in integer paise and write activity_logs (D-69, REQ-VEH-03)."""
    vehicle = conn.execute("SELECT id, label FROM vehicles WHERE id = ?", (vehicle_id,)).fetchone()
    if vehicle is None:
        return {"ok": False, "status": 404, "error": "Vehicle not found"}
    clean_date, date_err = _validate_iso_date(log_date, "fuel log date")
    if date_err:
        return {"ok": False, "status": 400, "error": date_err}
    clean_litres = (str(litres or "")).strip()
    if not clean_litres:
        return {"ok": False, "status": 400, "error": "Fuel litres is required"}
    try:
        dec_litres = Decimal(clean_litres)
    except (InvalidOperation, ValueError):
        return {"ok": False, "status": 400, "error": "Fuel litres must be a valid number"}
    if not dec_litres.is_finite() or dec_litres <= 0:
        return {"ok": False, "status": 400, "error": "Fuel litres must be positive"}
    if not isinstance(amount_paise, int) or isinstance(amount_paise, bool) or amount_paise <= 0:
        return {"ok": False, "status": 400, "error": "Fuel amount must be positive"}
    odo_val = None
    if odometer not in (None, ""):
        try:
            odo_val = int(odometer)
        except (TypeError, ValueError):
            return {"ok": False, "status": 400, "error": "Odometer must be an integer"}
        if odo_val < 0:
            return {"ok": False, "status": 400, "error": "Odometer cannot be negative"}

    now_str = now_ist(clock).replace(microsecond=0).isoformat()
    try:
        cur = conn.execute(
            """
            INSERT INTO vehicle_fuel_log (vehicle_id, log_date, litres, amount_paise, odometer, recorded_by, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (vehicle_id, clean_date, clean_litres, amount_paise, odo_val, actor_id, now_str),
        )
        log_id = cur.lastrowid
        log_activity(
            conn,
            actor_id,
            "add_vehicle_fuel",
            f"fuel_id={log_id} vehicle_id={vehicle_id} amount_paise={amount_paise} litres={clean_litres}",
            clock=clock,
        )
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    row = dict(conn.execute("SELECT * FROM vehicle_fuel_log WHERE id = ?", (log_id,)).fetchone())
    return {"ok": True, "status": 200, "fuel_log": row}


def add_vehicle_expense(conn, actor_id, vehicle_id, expense_date, category, amount_paise, note="", clock=None):
    """Record a vehicle expense in integer paise and write activity_logs (D-69, REQ-VEH-03)."""
    vehicle = conn.execute("SELECT id, label FROM vehicles WHERE id = ?", (vehicle_id,)).fetchone()
    if vehicle is None:
        return {"ok": False, "status": 404, "error": "Vehicle not found"}
    clean_date, date_err = _validate_iso_date(expense_date, "expense date")
    if date_err:
        return {"ok": False, "status": 400, "error": date_err}
    clean_cat = (category or "").strip()
    if not clean_cat:
        return {"ok": False, "status": 400, "error": "Expense category is required"}
    if not isinstance(amount_paise, int) or isinstance(amount_paise, bool) or amount_paise <= 0:
        return {"ok": False, "status": 400, "error": "Expense amount must be positive"}
    clean_note = (note or "").strip() or None

    now_str = now_ist(clock).replace(microsecond=0).isoformat()
    try:
        cur = conn.execute(
            """
            INSERT INTO vehicle_expenses (vehicle_id, expense_date, category, amount_paise, note, recorded_by, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (vehicle_id, clean_date, clean_cat, amount_paise, clean_note, actor_id, now_str),
        )
        exp_id = cur.lastrowid
        log_activity(
            conn,
            actor_id,
            "add_vehicle_expense",
            f"expense_id={exp_id} vehicle_id={vehicle_id} amount_paise={amount_paise} category={clean_cat}",
            clock=clock,
        )
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    row = dict(conn.execute("SELECT * FROM vehicle_expenses WHERE id = ?", (exp_id,)).fetchone())
    return {"ok": True, "status": 200, "expense": row}


def add_insurance_policy(conn, actor_id, vehicle_id, provider, policy_no, start_date, renewal_date, premium_paise, clock=None):
    """Record an annual vehicle insurance policy in integer paise and write activity_logs (D-69, REQ-VEH-04)."""
    vehicle = conn.execute("SELECT id, label, insurance_expiry FROM vehicles WHERE id = ?", (vehicle_id,)).fetchone()
    if vehicle is None:
        return {"ok": False, "status": 404, "error": "Vehicle not found"}
    clean_provider = (provider or "").strip()
    clean_policy = (policy_no or "").strip()
    if not clean_provider:
        return {"ok": False, "status": 400, "error": "Insurance provider is required"}
    if not clean_policy:
        return {"ok": False, "status": 400, "error": "Policy number is required"}
    s_date, s_err = _validate_iso_date(start_date, "start date")
    if s_err:
        return {"ok": False, "status": 400, "error": s_err}
    r_date, r_err = _validate_iso_date(renewal_date, "renewal date")
    if r_err:
        return {"ok": False, "status": 400, "error": r_err}
    if r_date <= s_date:
        return {"ok": False, "status": 400, "error": "Renewal date must be after start date"}
    if not isinstance(premium_paise, int) or isinstance(premium_paise, bool) or premium_paise <= 0:
        return {"ok": False, "status": 400, "error": "Premium amount must be positive"}

    dup = conn.execute("SELECT id FROM insurance_policies WHERE policy_no = ?", (clean_policy,)).fetchone()
    if dup is not None:
        return {"ok": False, "status": 409, "error": "Policy number already exists"}

    now_str = now_ist(clock).replace(microsecond=0).isoformat()
    try:
        cur = conn.execute(
            """
            INSERT INTO insurance_policies (
                vehicle_id, provider, policy_no, start_date, renewal_date, premium_paise, recorded_by, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (vehicle_id, clean_provider, clean_policy, s_date, r_date, premium_paise, actor_id, now_str),
        )
        pol_id = cur.lastrowid
        if not vehicle["insurance_expiry"] or r_date > vehicle["insurance_expiry"]:
            conn.execute("UPDATE vehicles SET insurance_expiry = ? WHERE id = ?", (r_date, vehicle_id))
        log_activity(
            conn,
            actor_id,
            "add_insurance_policy",
            f"policy_id={pol_id} vehicle_id={vehicle_id} policy_no={clean_policy} premium_paise={premium_paise}",
            clock=clock,
        )
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    row = dict(conn.execute("SELECT * FROM insurance_policies WHERE id = ?", (pol_id,)).fetchone())
    return {"ok": True, "status": 200, "policy": row}


def get_vehicle_logs_summary(conn):
    """Return recent fuel logs, expenses, and insurance policies for the vehicles screen."""
    fuel_logs = [
        dict(r)
        for r in conn.execute(
            """
            SELECT f.*, v.label AS vehicle_label
            FROM vehicle_fuel_log f
            JOIN vehicles v ON v.id = f.vehicle_id
            ORDER BY f.log_date DESC, f.id DESC
            LIMIT 30
            """
        ).fetchall()
    ]
    expenses = [
        dict(r)
        for r in conn.execute(
            """
            SELECT e.*, v.label AS vehicle_label
            FROM vehicle_expenses e
            JOIN vehicles v ON v.id = e.vehicle_id
            ORDER BY e.expense_date DESC, e.id DESC
            LIMIT 30
            """
        ).fetchall()
    ]
    policies = [
        dict(r)
        for r in conn.execute(
            """
            SELECT ip.*, v.label AS vehicle_label
            FROM insurance_policies ip
            JOIN vehicles v ON v.id = ip.vehicle_id
            ORDER BY ip.renewal_date ASC, ip.id DESC
            LIMIT 30
            """
        ).fetchall()
    ]
    return {"fuel_logs": fuel_logs, "expenses": expenses, "policies": policies}


def get_vehicle_costs_summary(conn, d_from, d_to):
    """Aggregate completed lesson cost + fuel + expenses + insurance per vehicle in integer paise (D-69)."""
    by_vehicle = {}

    def _ensure(vid, label, vtype):
        if vid not in by_vehicle:
            by_vehicle[vid] = {
                "vehicle_id": vid,
                "label": label,
                "vehicle_type": vtype,
                "category_label": VEHICLE_CATEGORY_LABELS.get(vtype, vtype),
                "total_minutes": 0,
                "hours": 0,
                "lesson_cost_paise": 0,
                "fuel_paise": 0,
                "expense_paise": 0,
                "insurance_paise": 0,
                "total_cost_paise": 0,
                "missing_rate_lessons": 0,
            }
        return by_vehicle[vid]

    lesson_rows = conn.execute(
        """
        SELECT v.id AS vehicle_id, v.label, v.vehicle_type, les.start_time, les.end_time, i.hourly_rate_paise
        FROM lessons les
        JOIN vehicles v ON v.id = les.vehicle_id
        JOIN instructors i ON i.user_id = les.instructor_id
        WHERE les.status = 'completed'
          AND les.lesson_date >= ? AND les.lesson_date <= ?
        ORDER BY v.id, les.id
        """,
        (d_from, d_to),
    ).fetchall()
    for row in lesson_rows:
        entry = _ensure(row["vehicle_id"], row["label"], row["vehicle_type"])
        dur_min = _to_minutes(row["end_time"]) - _to_minutes(row["start_time"])
        entry["total_minutes"] += dur_min
        if row["hourly_rate_paise"] is None:
            entry["missing_rate_lessons"] += 1
        else:
            entry["lesson_cost_paise"] += (dur_min * int(row["hourly_rate_paise"]) + 30) // 60

    for row in conn.execute(
        """
        SELECT v.id AS vehicle_id, v.label, v.vehicle_type, COALESCE(SUM(f.amount_paise), 0) AS total_paise
        FROM vehicle_fuel_log f
        JOIN vehicles v ON v.id = f.vehicle_id
        WHERE f.log_date >= ? AND f.log_date <= ?
        GROUP BY v.id, v.label, v.vehicle_type
        """,
        (d_from, d_to),
    ).fetchall():
        entry = _ensure(row["vehicle_id"], row["label"], row["vehicle_type"])
        entry["fuel_paise"] += int(row["total_paise"] or 0)

    for row in conn.execute(
        """
        SELECT v.id AS vehicle_id, v.label, v.vehicle_type, COALESCE(SUM(e.amount_paise), 0) AS total_paise
        FROM vehicle_expenses e
        JOIN vehicles v ON v.id = e.vehicle_id
        WHERE e.expense_date >= ? AND e.expense_date <= ?
        GROUP BY v.id, v.label, v.vehicle_type
        """,
        (d_from, d_to),
    ).fetchall():
        entry = _ensure(row["vehicle_id"], row["label"], row["vehicle_type"])
        entry["expense_paise"] += int(row["total_paise"] or 0)

    for row in conn.execute(
        """
        SELECT v.id AS vehicle_id, v.label, v.vehicle_type, COALESCE(SUM(ip.premium_paise), 0) AS total_paise
        FROM insurance_policies ip
        JOIN vehicles v ON v.id = ip.vehicle_id
        WHERE ip.start_date >= ? AND ip.start_date <= ?
        GROUP BY v.id, v.label, v.vehicle_type
        """,
        (d_from, d_to),
    ).fetchall():
        entry = _ensure(row["vehicle_id"], row["label"], row["vehicle_type"])
        entry["insurance_paise"] += int(row["total_paise"] or 0)

    results = []
    for vid in sorted(by_vehicle):
        entry = by_vehicle[vid]
        entry["hours"] = round(entry["total_minutes"] / 60, 2)
        entry["total_cost_paise"] = (
            entry["lesson_cost_paise"]
            + entry["fuel_paise"]
            + entry["expense_paise"]
            + entry["insurance_paise"]
        )
        results.append(entry)
    return results


