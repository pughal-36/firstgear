from datetime import date, timedelta
from pathlib import Path

from werkzeug.security import generate_password_hash

import config
import db
import rules


def _seed_courses(conn):
    # Course fees marked OPEN are stored as 0 placeholders until owner confirms.
    # D-11 (To confirm): Refresher per-lesson fee 700.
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


def _seed_users(conn, password_hash, include_demo=False):
    # All names, phones, and hourly rates are OPEN placeholders (D-29).
    users = [
        ("Owner (OPEN)", "OPEN-OWNER-1", password_hash, "owner", None, None),
        ("Office Staff (OPEN)", "OPEN-STAFF-1", password_hash, "office_staff", None, None),
        ("Parent (OPEN)", "OPEN-PARENT-1", password_hash, "parent", None, None),
        ("Learner 01 (OPEN)", "OPEN-LEARNER-01", password_hash, "learner", None, None),
        ("Learner 02 (OPEN)", "OPEN-LEARNER-02", password_hash, "learner", None, None),
        ("Learner 03 (OPEN)", "OPEN-LEARNER-03", password_hash, "learner", None, None),
        ("Learner 04 (OPEN)", "OPEN-LEARNER-04", password_hash, "learner", None, None),
    ]
    if include_demo:
        for i in range(5, 21):
            users.append(
                (f"Demo Learner {i:02d} (OPEN)", f"OPEN-LEARNER-{i:02d}", password_hash, "learner", None, None)
            )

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


def _seed_learners(conn, course_ids, user_by_phone, include_demo=False):
    learners = [
        (user_by_phone["OPEN-LEARNER-01"], course_ids["Car Learner"], "enrolled", 0, 20, 20),
        (user_by_phone["OPEN-LEARNER-02"], course_ids["Car + Licence"], "enrolled", 1, 20, 0),
        (user_by_phone["OPEN-LEARNER-03"], course_ids["Scooter Learner"], "docs_collected", 0, 20, 20),
        (user_by_phone["OPEN-LEARNER-04"], course_ids["Refresher"], "enrolled", 0, None, None),
    ]
    if include_demo:
        for i in range(5, 21):
            c_name = "Car Learner" if i <= 16 else "Scooter Learner"
            learners.append(
                (user_by_phone[f"OPEN-LEARNER-{i:02d}"], course_ids[c_name], "enrolled", 0, 20, 20)
            )

    conn.executemany(
        """
        INSERT INTO learners (user_id, course_id, stage, prefer_female_instructor, total_lessons, remaining_lessons)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        learners,
    )
    rows = conn.execute(
        "SELECT l.id, u.phone FROM learners l JOIN users u ON u.id = l.user_id"
    ).fetchall()
    return {row["phone"]: row["id"] for row in rows}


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
    rows = conn.execute("SELECT id, label FROM vehicles").fetchall()
    return {row["label"]: row["id"] for row in rows}


def _seed_shifts(conn, instructor_ids, include_demo=False):
    today = date.today().isoformat()
    demo_date = config.DEMO_DATE
    shifts = []
    for idx, instructor_id in enumerate(instructor_ids):
        shift = "morning" if idx % 2 == 0 else "evening"
        shifts.append((instructor_id, today, shift))
    if include_demo:
        # Ensure all 10 instructors can work morning rush on DEMO_DATE and tomorrow
        tomorrow = (date.fromisoformat(demo_date) + timedelta(days=1)).isoformat()
        for instructor_id in instructor_ids:
            shifts.append((instructor_id, demo_date, "morning"))
            shifts.append((instructor_id, tomorrow, "morning"))
    conn.executemany(
        """
        INSERT OR IGNORE INTO instructor_shifts (instructor_id, shift_date, shift)
        VALUES (?, ?, ?)
        """,
        shifts,
    )


def _seed_demo_scenario(conn, user_by_phone, learner_by_phone, vehicle_by_label):
    """Populate DEMO_DATE 7 AM rush (16 learners), lunch block, parent link, and Car 07 setup (REQ-SEED-03)."""
    demo_date = config.DEMO_DATE
    demo_dt = date.fromisoformat(demo_date)
    tomorrow = (demo_dt + timedelta(days=1)).isoformat()
    staff_id = user_by_phone["OPEN-STAFF-1"]

    # Link OPEN-PARENT-1 to OPEN-LEARNER-01 (D-23)
    rules.link_guardian(conn, staff_id, user_by_phone["OPEN-PARENT-1"], learner_by_phone["OPEN-LEARNER-01"])

    # Set sample vehicle paper alerts (within 14-day window) using placeholders
    due_soon = (demo_dt + timedelta(days=7)).isoformat()
    later = (demo_dt + timedelta(days=45)).isoformat()
    conn.execute(
        "UPDATE vehicles SET insurance_expiry = ?, next_service_date = ? WHERE id = ?",
        (due_soon, later, vehicle_by_label["Car 03"]),
    )
    conn.execute(
        "UPDATE vehicles SET insurance_expiry = ?, next_service_date = ? WHERE id = ?",
        (later, due_soon, vehicle_by_label["Car 07"]),
    )

    # Set OPEN-LEARNER-03 to ll_issued with expiry in 10 days for reminders demo
    ll_issue = (demo_dt - timedelta(days=170)).isoformat()
    conn.execute(
        "UPDATE learners SET stage = 'll_issued', ll_number = 'OPEN-LL-DEMO-03', ll_issue_date = ? WHERE id = ?",
        (ll_issue, learner_by_phone["OPEN-LEARNER-03"]),
    )

    # 10 learners at 07:00 across all 10 instructors (Car 01..Car 10; Car 07 included for breakdown demo!)
    for idx in range(1, 11):
        inst_id = user_by_phone[f"OPEN-INST-{idx:02d}"]
        l_id = learner_by_phone[f"OPEN-LEARNER-{idx + 4:02d}"]
        veh_id = vehicle_by_label[f"Car {idx:02d}"]
        res = rules.book_lesson(conn, staff_id, l_id, inst_id, veh_id, demo_date, "07:00", "driving")
        if not res["ok"]:
            raise RuntimeError(f"Demo 07:00 booking failed for idx={idx}: {res}")

    # 6 more learners at 07:45 (total 16 distinct learners in 7 AM rush!)
    # Includes a second lesson on Car 07 so breakdown reassigns multiple lessons.
    wave2_assignments = [
        (15, 1, "Car 07"),
        (16, 2, "Car 08"),
        (17, 3, "Scooter 01"),
        (18, 4, "Scooter 02"),
        (19, 5, "Scooter 03"),
        (20, 6, "Scooter 04"),
    ]
    for l_num, inst_num, veh_label in wave2_assignments:
        res = rules.book_lesson(
            conn,
            staff_id,
            learner_by_phone[f"OPEN-LEARNER-{l_num:02d}"],
            user_by_phone[f"OPEN-INST-{inst_num:02d}"],
            vehicle_by_label[veh_label],
            demo_date,
            "07:45",
            "driving",
        )
        if not res["ok"]:
            raise RuntimeError(f"Demo 07:45 booking failed for learner={l_num}: {res}")

    # One lesson tomorrow so Reminders page shows tomorrow's lesson
    rules.book_lesson(
        conn,
        staff_id,
        learner_by_phone["OPEN-LEARNER-01"],
        user_by_phone["OPEN-INST-01"],
        vehicle_by_label["Car 01"],
        tomorrow,
        "09:00",
        "driving",
    )

    # Completed lesson with skill note for progress demo
    comp = rules.book_lesson(
        conn,
        staff_id,
        learner_by_phone["OPEN-LEARNER-01"],
        user_by_phone["OPEN-INST-01"],
        vehicle_by_label["Car 01"],
        demo_date,
        "09:00",
        "driving",
    )
    if comp["ok"]:
        rules.complete_lesson(conn, user_by_phone["OPEN-INST-01"], comp["lesson"]["id"])
        rules.save_skill_notes(
            conn,
            user_by_phone["OPEN-INST-01"],
            comp["lesson"]["id"],
            "Demo note: confident mirror checks and smooth gear shifts (OPEN)",
        )

    # 60-minute lunch block on OPEN-INST-01 (11:00-12:00) on DEMO_DATE
    lunch = rules.add_instructor_block(
        conn, staff_id, user_by_phone["OPEN-INST-01"], demo_date, "11:00", "lunch"
    )
    if not lunch["ok"]:
        raise RuntimeError(f"Demo lunch block failed: {lunch}")

    # Sample enquiries (one enrolled, one new)
    enq1 = rules.create_enquiry(conn, staff_id, "Demo Enquiry 01 (OPEN)", "OPEN-ENQ-DEMO-1", "WhatsApp", "Car Learner")
    rules.update_enquiry_status(conn, staff_id, enq1["enquiry"]["id"], "enrolled")
    rules.create_enquiry(conn, staff_id, "Demo Enquiry 02 (OPEN)", "OPEN-ENQ-DEMO-2", "walk-in", "Scooter Learner")

    # Sample cash payment in integer paise (₹1000 school, ₹500 govt RTO, ₹1200 paid)
    rules.record_payment(
        conn, staff_id, learner_by_phone["OPEN-LEARNER-01"], 100000, 50000, 120000, "cash", demo_date
    )


def seed_db(db_path=None, include_demo=False):
    """Rebuild the database from schema.sql and populate OPEN-marked demo data."""
    target = Path(db_path) if db_path is not None else db.DATABASE
    if target.exists():
        target.unlink()

    db.init_db(target)
    conn = db.get_db(target)
    try:
        password_hash = generate_password_hash(config.DEMO_PASSWORD)
        course_ids = _seed_courses(conn)
        user_by_phone, instructor_ids = _seed_users(conn, password_hash, include_demo=include_demo)
        learner_by_phone = _seed_learners(conn, course_ids, user_by_phone, include_demo=include_demo)
        vehicle_by_label = _seed_vehicles(conn)
        _seed_shifts(conn, instructor_ids, include_demo=include_demo)
        if include_demo:
            _seed_demo_scenario(conn, user_by_phone, learner_by_phone, vehicle_by_label)
        conn.execute(
            "INSERT INTO activity_logs (actor_id, action, details, created_at) VALUES (?, ?, ?, ?)",
            (
                user_by_phone["OPEN-OWNER-1"],
                "seed_database",
                f"Rebuilt database with OPEN placeholder data (include_demo={include_demo})",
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
    seed_db(include_demo=True)
    print(f"Demo database rebuilt at {db.DATABASE} for DEMO_DATE={config.DEMO_DATE}")
