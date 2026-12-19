from datetime import datetime, timedelta

import config


def _to_minutes(hhmm):
    hour, minute = hhmm.split(":")
    return int(hour) * 60 + int(minute)


def compute_end_time(start_time, duration_minutes):
    """Add duration_minutes to an HH:MM 24-hour string."""
    start_dt = datetime.strptime(start_time, "%H:%M")
    return (start_dt + timedelta(minutes=duration_minutes)).strftime("%H:%M")


def log_activity(conn, actor_id, action, details):
    """Write an audit row inside the caller's active transaction."""
    conn.execute(
        "INSERT INTO activity_logs (actor_id, action, details, created_at) VALUES (?, ?, ?, ?)",
        (actor_id, action, details, datetime.now().isoformat(timespec="seconds")),
    )


def slots_overlap(start_a, end_a, start_b, end_b):
    """Return True when [start_a, end_a) overlaps [start_b, end_b)."""
    return start_a < end_b and end_a > start_b


def list_available_instructors(conn, female_only=False):
    """Return instructors, optionally restricted to gender = 'female'."""
    if female_only:
        rows = conn.execute(
            "SELECT id, name, phone, gender FROM users WHERE role = 'instructor' AND gender = 'female' ORDER BY id"
        ).fetchall()
    else:
        rows = conn.execute(
            "SELECT id, name, phone, gender FROM users WHERE role = 'instructor' ORDER BY id"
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


def _check_instructor_shift(conn, instructor_id, lesson_date, start_time, end_time):
    shifts = conn.execute(
        "SELECT shift FROM instructor_shifts WHERE instructor_id = ? AND shift_date = ?",
        (instructor_id, lesson_date),
    ).fetchall()
    if not shifts:
        return False
    s_min = _to_minutes(start_time)
    e_min = _to_minutes(end_time)
    for row in shifts:
        win_start, win_end = config.SHIFT_WINDOWS[row["shift"]]
        if s_min >= _to_minutes(win_start) and e_min <= _to_minutes(win_end):
            return True
    return False


def _has_overlap(conn, column, entity_id, lesson_date, start_time, end_time, exclude_lesson_id=None):
    # Only 'cancelled' frees the slot; 'cancelled_late', 'booked', 'completed', 'reassigned' block it.
    if exclude_lesson_id is not None:
        rows = conn.execute(
            f"""
            SELECT id FROM lessons
            WHERE {column} = ? AND lesson_date = ? AND status != 'cancelled'
              AND id != ? AND start_time < ? AND end_time > ?
            """,
            (entity_id, lesson_date, exclude_lesson_id, end_time, start_time),
        ).fetchall()
    else:
        rows = conn.execute(
            f"""
            SELECT id FROM lessons
            WHERE {column} = ? AND lesson_date = ? AND status != 'cancelled'
              AND start_time < ? AND end_time > ?
            """,
            (entity_id, lesson_date, end_time, start_time),
        ).fetchall()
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
):
    """Book a single lesson in one transaction with hour, shift, gender, and overlap checks."""
    learner = conn.execute(
        """
        SELECT l.*, c.lesson_minutes, c.vehicle_type AS course_vehicle_type,
               c.extra_lesson_rate, c.name AS course_name
        FROM learners l
        JOIN courses c ON c.id = l.course_id
        WHERE l.id = ?
        """,
        (learner_id,),
    ).fetchone()
    if learner is None:
        return {"ok": False, "status": 404, "error": "Learner not found"}

    instructor = conn.execute(
        "SELECT id, role, gender FROM users WHERE id = ? AND role = 'instructor'",
        (instructor_id,),
    ).fetchone()
    if instructor is None:
        return {"ok": False, "status": 404, "error": "Instructor not found"}

    if (prefer_female_only or learner["prefer_female_instructor"]) and instructor["gender"] != "female":
        return {"ok": False, "status": 409, "error": "Female instructor required for this booking"}

    vehicle = conn.execute(
        "SELECT id, vehicle_type, status FROM vehicles WHERE id = ?",
        (vehicle_id,),
    ).fetchone()
    if vehicle is None or vehicle["status"] != "active":
        return {"ok": False, "status": 409, "error": "Vehicle is not available"}

    if learner["course_vehicle_type"] is not None and vehicle["vehicle_type"] != learner["course_vehicle_type"]:
        return {"ok": False, "status": 409, "error": "Vehicle type does not match course"}

    end_time = compute_end_time(start_time, learner["lesson_minutes"])
    if not _check_operating_hours(start_time, end_time):
        return {"ok": False, "status": 409, "error": "Lesson must be within 06:00 to 20:00"}

    if not _check_instructor_shift(conn, instructor_id, lesson_date, start_time, end_time):
        return {"ok": False, "status": 409, "error": "Lesson is outside instructor shift"}

    try:
        if _has_overlap(conn, "instructor_id", instructor_id, lesson_date, start_time, end_time):
            return {"ok": False, "status": 409, "error": "Instructor already booked in this slot"}
        if _has_overlap(conn, "vehicle_id", vehicle_id, lesson_date, start_time, end_time):
            return {"ok": False, "status": 409, "error": "Vehicle already booked in this slot"}

        cursor = conn.execute(
            """
            INSERT INTO lessons (
                learner_id, instructor_id, vehicle_id, lesson_type,
                lesson_date, start_time, end_time, status, is_extra
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, 'booked', 0)
            """,
            (learner_id, instructor_id, vehicle_id, lesson_type, lesson_date, start_time, end_time),
        )
        lesson_id = cursor.lastrowid
        log_activity(
            conn,
            actor_id,
            "book_lesson",
            f"lesson_id={lesson_id} learner_id={learner_id} instructor_id={instructor_id} vehicle_id={vehicle_id} {lesson_date} {start_time}-{end_time}",
        )
        conn.commit()
    except Exception:
        conn.rollback()
        raise

    lesson = dict(conn.execute("SELECT * FROM lessons WHERE id = ?", (lesson_id,)).fetchone())
    return {"ok": True, "status": 200, "lesson": lesson}
