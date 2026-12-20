from pathlib import Path

from werkzeug.security import generate_password_hash

import config
import db
import rules

# Draft lesson plans (D-39, owner to confirm).
TWO_WHEELER_PLANS = [
    (1, "driving", "Controls, mirrors, starting and stopping", "mount, stand, throttle, brake"),
    (2, "driving", "Straight-line riding and braking", "smooth throttle, stopping distance"),
    (3, "driving", "Slow-speed control and balance", "slalom, balance at low speed"),
    (4, "driving", "Turning and lane position", "lean control, lane keeping"),
    (5, "driving", "Emergency braking", "front and rear brake use"),
    (6, "theory", "Road signs and junctions (road signs class)", "signs, right of way"),
    (7, "driving", "Traffic lights and stop lines", "signal discipline"),
    (8, "driving", "Roundabouts", "entry, circulation, exit"),
    (9, "driving", "Riding in traffic", "mirror checks, gaps, overtaking"),
    (10, "driving", "Final practice and office review", "full route, office assessment"),
]

CAR_PLANS = [
    (1, "driving", "Controls, mirrors, seating", "pedals, mirrors, safety checks"),
    (2, "simulator", "Clutch and gear basics (S)", "biting point, gear selection"),
    (3, "driving", "Moving off and stopping", "smooth start, stop at line"),
    (4, "driving", "Steering and lane keeping", "hand position, lane centre"),
    (5, "driving", "Gear changes in traffic", "upshift and downshift timing"),
    (6, "simulator", "Junctions and right of way (S)", "look, judge, proceed"),
    (7, "driving", "Roundabouts", "lane choice, signals"),
    (8, "driving", "Signals and lane discipline", "indicator use, lane changes"),
    (9, "simulator", "Emergency stops (S)", "controlled braking"),
    (10, "driving", "Overtaking and speed control", "speed limits, safe overtakes"),
    (11, "driving", "Parallel parking", "positioning, reference points"),
    (12, "driving", "Reverse parking and hill start", "reverse control, hill start basics"),
    (13, "driving", "Hill start and clutch control", "rollback prevention, clutch feel"),
    (14, "simulator", "Town driving (S)", "traffic flow, pedestrians"),
    (15, "driving", "Lane changes and highways", "mirror and blind-spot checks"),
    (16, "driving", "Independent route", "navigating without instructor prompts"),
    (17, "driving", "Parking and manoeuvres", "bay parking, exit planning"),
    (18, "driving", "Mock test route", "full test-style drive"),
    (19, "driving", "Weak-area practice", "targeted repeat of weakest skills"),
    (20, "driving", "Final review and office assessment", "readiness for RTO test"),
]

REFRESHER_TOPICS = [
    (1, "topic", "Confidence on roads", "topic: build road confidence"),
    (2, "topic", "City traffic", "topic: urban traffic navigation"),
    (3, "topic", "Parking", "topic: bay and parallel parking"),
    (4, "topic", "Highways", "topic: highway entry and cruising"),
    (5, "topic", "Mock test", "topic: mock test-style run"),
]


def _seed_courses(conn):
    # D-48 / D-52: fixed course fees in integer paise (GST exclusive at 18%, D-15 still to confirm).
    courses = [
        ("Car Learner", 750000, 20, 45, "car", config.EXTRA_LESSON_RATE_PAISE),
        ("Car + Licence", 1050000, 20, 45, "car", config.EXTRA_LESSON_RATE_PAISE),
        ("Two-Wheeler", 350000, 10, 30, None, config.EXTRA_LESSON_RATE_PAISE),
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


def _seed_lesson_plans(conn, course_ids):
    rows = []
    for no, ltype, title, goals in TWO_WHEELER_PLANS:
        rows.append((course_ids["Two-Wheeler"], no, ltype, title, goals, "draft"))
    for cname in ("Car Learner", "Car + Licence"):
        for no, ltype, title, goals in CAR_PLANS:
            rows.append((course_ids[cname], no, ltype, title, goals, "draft"))
    for no, ltype, title, goals in REFRESHER_TOPICS:
        rows.append((course_ids["Refresher"], no, ltype, title, goals, "draft"))
    conn.executemany(
        """
        INSERT INTO lesson_plans (course_id, lesson_no, lesson_type, title, goals, status)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        rows,
    )


def _seed_base_users(conn, password_hash):
    # D-35: Demo learner login removed; owner, office_staff, instructor, parent remain.
    users = [
        ("Owner (OPEN)", "OPEN-OWNER-1", password_hash, "owner", None, "approved"),
        ("Office Staff (OPEN)", "OPEN-STAFF-1", password_hash, "office_staff", None, "approved"),
        ("Instructor 01 (OPEN)", "OPEN-INST-01", password_hash, "instructor", "female", "approved"),
        ("Parent (OPEN)", "OPEN-PARENT-1", password_hash, "parent", None, "approved"),
    ]
    conn.executemany(
        """
        INSERT INTO users (name, phone, password_hash, role, gender, approval_status)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        users,
    )
    rows = conn.execute("SELECT id, phone FROM users").fetchall()
    user_by_phone = {row["phone"]: row["id"] for row in rows}
    inst_id = user_by_phone["OPEN-INST-01"]
    conn.execute(
        """
        INSERT OR IGNORE INTO instructors (user_id, licence_no, joined_on, status, hourly_rate_paise)
        VALUES (?, 'OPEN-LIC-01', ?, 'active', NULL)
        """,
        (inst_id, rules.today_ist()),
    )
    conn.executemany(
        "INSERT OR IGNORE INTO instructor_categories (instructor_id, vehicle_type) VALUES (?, ?)",
        [(inst_id, "car"), (inst_id, "scooter_gearless"), (inst_id, "bike_geared")],
    )
    return user_by_phone


def _seed_vehicles(conn):
    vehicles = []
    for i in range(1, 13):
        vehicles.append((f"Car {i:02d}", "car", f"OPEN-CAR-{i:02d}", "active", None, None))
    for i in range(1, 3):
        vehicles.append((f"Scooter {i:02d}", "scooter_gearless", f"OPEN-SCOOTER-{i:02d}", "active", None, None))
    for i in range(1, 5):
        vehicles.append((f"Bike {i:02d}", "bike_geared", f"OPEN-BIKE-{i:02d}", "active", None, None))

    conn.executemany(
        """
        INSERT INTO vehicles (label, vehicle_type, reg_no, status, insurance_expiry, next_service_date)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        vehicles,
    )


def _seed_base_shift(conn, user_by_phone):
    today = rules.today_ist()
    conn.execute(
        "INSERT OR IGNORE INTO instructor_shifts (instructor_id, shift_date, shift) VALUES (?, ?, 'morning')",
        (user_by_phone["OPEN-INST-01"], today),
    )


def seed_db(db_path=None):
    """Rebuild DB with base everyday data only (D-30, D-35, D-39, REQ-SEED-04, REQ-SEED-05).

    Loads 4 courses, 55 draft lesson_plans, 4 demo login accounts, 18 vehicles, and 1 shift.
    Zero learners, zero lessons, zero payments, zero guardians.
    """
    target = Path(db_path) if db_path is not None else db.DATABASE
    if target.exists():
        target.unlink()

    db.init_db(target)
    conn = db.get_db(target)
    try:
        password_hash = generate_password_hash(config.DEMO_PASSWORD)
        course_ids = _seed_courses(conn)
        _seed_lesson_plans(conn, course_ids)
        user_by_phone = _seed_base_users(conn, password_hash)
        _seed_vehicles(conn)
        _seed_base_shift(conn, user_by_phone)
        conn.execute(
            "INSERT INTO activity_logs (actor_id, action, details, created_at) VALUES (?, ?, ?, ?)",
            (
                user_by_phone["OPEN-OWNER-1"],
                "seed_database",
                "Rebuilt base database (4 courses, 55 draft plans, 4 demo logins, 18 vehicles, 0 learners)",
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
