from datetime import date, datetime
from pathlib import Path

from werkzeug.security import generate_password_hash

import config
import db


def _seed_courses(conn):
    # Course fees marked OPEN are stored as 0 placeholders until owner confirms.
    # D-11 (To confirm): Refresher per-lesson fee 700.
    # D-12 (To confirm): Car + Licence total_lessons = 20.
    courses = [
        ("Car Learner", 0, 20, 45, "car", config.EXTRA_LESSON_RATE),
        ("Car + Licence", 0, 20, 45, "car", config.EXTRA_LESSON_RATE),
        ("Scooter Learner", 0, 20, 30, "scooter", config.EXTRA_LESSON_RATE),
        ("Refresher", 700, None, 60, None, config.EXTRA_LESSON_RATE),
    ]
    conn.executemany(
        """
        INSERT INTO courses (name, fee, total_lessons, lesson_minutes, vehicle_type, extra_lesson_rate)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        courses,
    )
    rows = conn.execute("SELECT id, name FROM courses").fetchall()
    return {row["name"]: row["id"] for row in rows}


def _seed_users(conn, password_hash):
    # All names, phones, and hourly rates are OPEN placeholders.
    users = [
        ("Owner (OPEN)", "OPEN-OWNER-1", password_hash, "owner", None, None),
        ("Office Staff (OPEN)", "OPEN-STAFF-1", password_hash, "office_staff", None, None),
        ("Parent (OPEN)", "OPEN-PARENT-1", password_hash, "parent", None, None),
        ("Learner 01 (OPEN)", "OPEN-LEARNER-01", password_hash, "learner", None, None),
        ("Learner 02 (OPEN)", "OPEN-LEARNER-02", password_hash, "learner", None, None),
        ("Learner 03 (OPEN)", "OPEN-LEARNER-03", password_hash, "learner", None, None),
        ("Learner 04 (OPEN)", "OPEN-LEARNER-04", password_hash, "learner", None, None),
    ]
    for i in range(1, 11):
        gender = "female" if i <= 4 else "male"
        users.append(
            (f"Instructor {i:02d} (OPEN)", f"OPEN-INST-{i:02d}", password_hash, "instructor", gender, None)
        )

    conn.executemany(
        """
        INSERT INTO users (name, phone, password_hash, role, gender, hourly_rate)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        users,
    )
    rows = conn.execute("SELECT id, phone, role FROM users").fetchall()
    by_phone = {row["phone"]: row["id"] for row in rows}
    instructors = [row["id"] for row in rows if row["role"] == "instructor"]
    return by_phone, instructors


def _seed_learners(conn, course_ids, user_by_phone):
    learners = [
        (user_by_phone["OPEN-LEARNER-01"], course_ids["Car Learner"], "enrolled", 0, 20, 20),
        (user_by_phone["OPEN-LEARNER-02"], course_ids["Car + Licence"], "enrolled", 1, 20, 0),
        (user_by_phone["OPEN-LEARNER-03"], course_ids["Scooter Learner"], "docs_collected", 0, 20, 20),
        (user_by_phone["OPEN-LEARNER-04"], course_ids["Refresher"], "enrolled", 0, None, None),
    ]
    conn.executemany(
        """
        INSERT INTO learners (user_id, course_id, stage, prefer_female_instructor, total_lessons, remaining_lessons)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        learners,
    )


def _seed_vehicles(conn):
    # 12 dual-control cars and 6 scooters; reg_no and dates are OPEN placeholders.
    vehicles = []
    for i in range(1, 13):
        vehicles.append((f"Car {i:02d}", "car", f"OPEN-CAR-{i:02d}", "active", None, None))
    for i in range(1, 7):
        vehicles.append((f"Scooter {i:02d}", "scooter", f"OPEN-SCOOTER-{i:02d}", "active", None, None))

    conn.executemany(
        """
        INSERT INTO vehicles (label, vehicle_type, reg_no, status, insurance_expiry, next_service_date)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        vehicles,
    )


def _seed_shifts(conn, instructor_ids):
    today = date.today().isoformat()
    shifts = []
    for idx, instructor_id in enumerate(instructor_ids):
        shift = "morning" if idx % 2 == 0 else "evening"
        shifts.append((instructor_id, today, shift))
    conn.executemany(
        """
        INSERT INTO instructor_shifts (instructor_id, shift_date, shift)
        VALUES (?, ?, ?)
        """,
        shifts,
    )


def seed_db(db_path=None):
    """Rebuild the database from schema.sql and populate OPEN-marked demo data."""
    target = Path(db_path) if db_path is not None else db.DATABASE
    if target.exists():
        target.unlink()

    db.init_db(target)
    conn = db.get_db(target)
    try:
        password_hash = generate_password_hash(config.DEMO_PASSWORD)
        course_ids = _seed_courses(conn)
        user_by_phone, instructor_ids = _seed_users(conn, password_hash)
        _seed_learners(conn, course_ids, user_by_phone)
        _seed_vehicles(conn)
        _seed_shifts(conn, instructor_ids)
        conn.execute(
            "INSERT INTO activity_logs (actor_id, action, details, created_at) VALUES (?, ?, ?, ?)",
            (
                user_by_phone["OPEN-OWNER-1"],
                "seed_database",
                "Rebuilt database with OPEN placeholder demo data",
                datetime.now().isoformat(timespec="seconds"),
            ),
        )
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


if __name__ == "__main__":
    seed_db()
    print(f"Database rebuilt at {db.DATABASE}")
