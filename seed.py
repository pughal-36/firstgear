from datetime import date
from pathlib import Path

from werkzeug.security import generate_password_hash

import config
import db
import rules


def _seed_courses(conn):
    # Course fees marked OPEN are stored as 0 paise placeholders until owner confirms.
    # D-11 (To confirm): Refresher per-lesson fee ₹700.00 (70000 paise).
    # D-12 (To confirm): Car + Licence total_lessons = 20.
    courses = [
        ("Car Learner", 0, 20, 45, "car", config.EXTRA_LESSON_RATE_PAISE),
        ("Car + Licence", 0, 20, 45, "car", config.EXTRA_LESSON_RATE_PAISE),
        ("Scooter Learner", 0, 20, 30, "scooter", config.EXTRA_LESSON_RATE_PAISE),
        ("Refresher", 70000, None, 60, None, config.EXTRA_LESSON_RATE_PAISE),
    ]
    conn.executemany(
        """
        INSERT INTO courses (name, fee_paise, total_lessons, lesson_minutes, vehicle_type, extra_lesson_rate_paise)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        courses,
    )
    rows = conn.execute("SELECT id, name FROM courses").fetchall()
    return {row["name"]: row["id"] for row in rows}


def _seed_base_users(conn, password_hash):
    # D-30: base seed contains 5 demo login accounts (all OPEN placeholders, approved).
    users = [
        ("Owner (OPEN)", "OPEN-OWNER-1", password_hash, "owner", None, None, "approved"),
        ("Office Staff (OPEN)", "OPEN-STAFF-1", password_hash, "office_staff", None, None, "approved"),
        ("Instructor 01 (OPEN)", "OPEN-INST-01", password_hash, "instructor", "female", None, "approved"),
        ("Learner 01 (OPEN)", "OPEN-LEARNER-01", password_hash, "learner", None, None, "approved"),
        ("Parent (OPEN)", "OPEN-PARENT-1", password_hash, "parent", None, None, "approved"),
    ]
    conn.executemany(
        """
        INSERT INTO users (name, phone, password_hash, role, gender, hourly_rate, approval_status)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        users,
    )
    rows = conn.execute("SELECT id, phone FROM users").fetchall()
    return {row["phone"]: row["id"] for row in rows}


def _seed_base_learner(conn, course_ids, user_by_phone):
    conn.execute(
        """
        INSERT INTO learners (user_id, course_id, stage, prefer_female_instructor, total_lessons, remaining_lessons)
        VALUES (?, ?, 'enrolled', 0, 20, 20)
        """,
        (user_by_phone["OPEN-LEARNER-01"], course_ids["Car Learner"]),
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


def _seed_base_shift(conn, user_by_phone):
    today = date.today().isoformat()
    conn.execute(
        "INSERT OR IGNORE INTO instructor_shifts (instructor_id, shift_date, shift) VALUES (?, ?, 'morning')",
        (user_by_phone["OPEN-INST-01"], today),
    )


def seed_db(db_path=None):
    """Rebuild DB with base everyday data only (D-30, REQ-SEED-04).

    Loads 4 courses, 5 demo login accounts, 18 vehicles, 1 learner, and 1 shift.
    Zero demo lessons, payments, enquiries, blocks, or guardian links.
    """
    target = Path(db_path) if db_path is not None else db.DATABASE
    if target.exists():
        target.unlink()

    db.init_db(target)
    conn = db.get_db(target)
    try:
        password_hash = generate_password_hash(config.DEMO_PASSWORD)
        course_ids = _seed_courses(conn)
        user_by_phone = _seed_base_users(conn, password_hash)
        _seed_base_learner(conn, course_ids, user_by_phone)
        _seed_vehicles(conn)
        _seed_base_shift(conn, user_by_phone)
        conn.execute(
            "INSERT INTO activity_logs (actor_id, action, details, created_at) VALUES (?, ?, ?, ?)",
            (
                user_by_phone["OPEN-OWNER-1"],
                "seed_database",
                "Rebuilt base database (4 courses, 5 demo logins, 18 vehicles, 1 learner)",
                rules.now_ist().replace(microsecond=0).isoformat(),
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
    print(f"Base database rebuilt at {db.DATABASE}")
