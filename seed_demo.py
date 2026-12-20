"""Demo scenario seeder built on top of base seed.py (D-30, REQ-SEED-03)."""
from datetime import date, timedelta
from pathlib import Path

from werkzeug.security import generate_password_hash

import config
import db
import rules
import seed
import utils


def _add_roster(conn, password_hash):
    """Add extra instructors (02..10) and test learners (01..04) with zero lessons."""
    users = []
    for i in range(1, 5):
        users.append((f"Learner {i:02d} (OPEN)", f"OPEN-LEARNER-{i:02d}", password_hash, "learner", None, "approved"))
    for i in range(2, 11):
        gender = "female" if i <= 4 else "male"
        users.append((f"Instructor {i:02d} (OPEN)", f"OPEN-INST-{i:02d}", password_hash, "instructor", gender, "approved"))
    conn.executemany(
        """
        INSERT OR IGNORE INTO users (name, phone, password_hash, role, gender, approval_status)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        users,
    )

    course_ids = {r["name"]: r["id"] for r in conn.execute("SELECT id, name FROM courses").fetchall()}
    user_by_phone = {r["phone"]: r["id"] for r in conn.execute("SELECT id, phone FROM users").fetchall()}

    today_str = rules.today_ist()
    for i in range(2, 11):
        iid = user_by_phone[f"OPEN-INST-{i:02d}"]
        conn.execute(
            """
            INSERT OR IGNORE INTO instructors (user_id, licence_no, joined_on, status, hourly_rate_paise)
            VALUES (?, ?, ?, 'active', NULL)
            """,
            (iid, f"OPEN-LIC-{i:02d}", today_str),
        )
        conn.executemany(
            "INSERT OR IGNORE INTO instructor_categories (instructor_id, vehicle_type) VALUES (?, ?)",
            [(iid, "car"), (iid, "scooter_gearless"), (iid, "bike_geared")],
        )

    inst1_id = user_by_phone["OPEN-INST-01"]
    extra_learners = [
        (user_by_phone["OPEN-LEARNER-01"], course_ids["Car Learner"], "enrolled", 0, 20, 20, inst1_id, "car"),
        (user_by_phone["OPEN-LEARNER-02"], course_ids["Car + Licence"], "enrolled", 1, 20, 0, inst1_id, "car"),
        (user_by_phone["OPEN-LEARNER-03"], course_ids["Two-Wheeler"], "docs_collected", 0, 10, 10, inst1_id, "scooter_gearless"),
        (user_by_phone["OPEN-LEARNER-04"], course_ids["Refresher"], "enrolled", 0, None, None, inst1_id, None),
    ]
    for uid, cid, stage, pref, tot, rem, assigned_inst, pref_vtype in extra_learners:
        exists = conn.execute("SELECT id FROM learners WHERE user_id = ?", (uid,)).fetchone()
        if exists is None:
            conn.execute(
                """
                INSERT INTO learners (
                    user_id, learner_code, access_code, application_no, course_id, stage, prefer_female_instructor,
                    total_lessons, remaining_lessons, has_existing_ll, assigned_instructor_id, preferred_vehicle_type
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?)
                """,
                (
                    uid,
                    utils.generate_learner_code(conn),
                    utils.generate_access_code(),
                    utils.generate_application_no(conn),
                    cid,
                    stage,
                    pref,
                    tot,
                    rem,
                    assigned_inst,
                    pref_vtype,
                ),
            )

def _seed_legacy_base(conn, password_hash):
    """Self-contained legacy OPEN-* base fixtures for existing unit tests."""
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
    course_ids = {r["name"]: r["id"] for r in conn.execute("SELECT id, name FROM courses").fetchall()}
    seed._seed_lesson_plans(conn, course_ids)

    base_users = [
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
        base_users,
    )
    inst1_id = conn.execute("SELECT id FROM users WHERE phone = 'OPEN-INST-01'").fetchone()["id"]
    conn.execute(
        """
        INSERT OR IGNORE INTO instructors (user_id, licence_no, joined_on, status, hourly_rate_paise)
        VALUES (?, 'OPEN-LIC-01', ?, 'active', NULL)
        """,
        (inst1_id, rules.today_ist()),
    )
    conn.executemany(
        "INSERT OR IGNORE INTO instructor_categories (instructor_id, vehicle_type) VALUES (?, ?)",
        [(inst1_id, "car"), (inst1_id, "scooter_gearless"), (inst1_id, "bike_geared")],
    )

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


def seed_multi_actor_db(db_path=None):
    """Build legacy OPEN-* 10-instructor / 4-learner roster with NO demo lessons/payments for unit tests."""
    target = Path(db_path) if db_path is not None else db.DATABASE
    if target.exists():
        target.unlink()
    db.init_db(target)
    conn = db.get_db(target)
    try:
        pw_hash = generate_password_hash(config.DEMO_PASSWORD)
        _seed_legacy_base(conn, pw_hash)
        _add_roster(conn, pw_hash)
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def seed_demo_db(db_path=None):
    """Rebuild base seed and populate DEMO_DATE rush, lunch block, parent link, and Car 07 setup."""
    target = Path(db_path) if db_path is not None else db.DATABASE
    seed_multi_actor_db(target)
    conn = db.get_db(target)
    try:
        password_hash = generate_password_hash(config.DEMO_PASSWORD)
        demo_date = config.DEMO_DATE
        demo_dt = date.fromisoformat(demo_date)
        tomorrow = (demo_dt + timedelta(days=1)).isoformat()

        course_ids = {r["name"]: r["id"] for r in conn.execute("SELECT id, name FROM courses").fetchall()}

        # Add demo rush learners 05..20
        rush_users = [
            (f"Demo Learner {i:02d} (OPEN)", f"OPEN-LEARNER-{i:02d}", password_hash, "learner", None, "approved")
            for i in range(5, 21)
        ]
        conn.executemany(
            """
            INSERT OR IGNORE INTO users (name, phone, password_hash, role, gender, approval_status)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            rush_users,
        )
        user_by_phone = {r["phone"]: r["id"] for r in conn.execute("SELECT id, phone FROM users").fetchall()}

        for i in range(5, 21):
            c_name = "Car Learner" if i <= 16 else "Two-Wheeler"
            count = 20 if i <= 16 else 10
            pref_vtype = "car" if i <= 16 else ("scooter_gearless" if i <= 18 else "bike_geared")
            uid = user_by_phone[f"OPEN-LEARNER-{i:02d}"]
            inst_num = ((i - 5) % 10) + 1
            assigned_inst = user_by_phone[f"OPEN-INST-{inst_num:02d}"]
            if conn.execute("SELECT id FROM learners WHERE user_id = ?", (uid,)).fetchone() is None:
                conn.execute(
                    """
                    INSERT INTO learners (
                        user_id, learner_code, access_code, application_no, course_id, stage, prefer_female_instructor,
                        total_lessons, remaining_lessons, has_existing_ll, assigned_instructor_id, preferred_vehicle_type
                    )
                    VALUES (?, ?, ?, ?, ?, 'enrolled', 0, ?, ?, 0, ?, ?)
                    """,
                    (
                        uid,
                        utils.generate_learner_code(conn),
                        utils.generate_access_code(),
                        utils.generate_application_no(conn),
                        course_ids[c_name],
                        count,
                        count,
                        assigned_inst,
                        pref_vtype,
                    ),
                )

        learner_by_phone = {
            r["phone"]: r["id"]
            for r in conn.execute(
                "SELECT l.id, u.phone FROM learners l JOIN users u ON u.id = l.user_id"
            ).fetchall()
        }
        vehicle_by_label = {r["label"]: r["id"] for r in conn.execute("SELECT id, label FROM vehicles").fetchall()}
        staff_id = user_by_phone["OPEN-STAFF-1"]

        # D-35 / REQ-SEED-05: OPEN-PARENT-1 has NO linked learner until staff link one.

        # Vehicle papers alerts within 14-day window (D-18)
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

        # Learner 03 expiring LL within 14 days
        ll_issue = (demo_dt - timedelta(days=170)).isoformat()
        conn.execute(
            "UPDATE learners SET stage = 'll_issued', ll_number = 'OPEN-LL-DEMO-03', ll_issue_date = ? WHERE id = ?",
            (ll_issue, learner_by_phone["OPEN-LEARNER-03"]),
        )
        conn.commit()

        # 7 AM rush Wave 1: 10 learners at 07:00 across instructors 1..10 and Car 01..10 (includes Car 07)
        for idx in range(1, 11):
            res = rules.book_lesson(
                conn,
                staff_id,
                learner_by_phone[f"OPEN-LEARNER-{idx + 4:02d}"],
                user_by_phone[f"OPEN-INST-{idx:02d}"],
                vehicle_by_label[f"Car {idx:02d}"],
                demo_date,
                "07:00",
                "driving",
            )
            if not res["ok"]:
                raise RuntimeError(f"Demo 07:00 booking failed for idx={idx}: {res}")

        # Wave 2: 6 more learners at 07:45 (16 distinct learners in 7 AM rush; 2nd lesson on Car 07)
        wave2 = [
            (15, 1, "Car 07"),
            (16, 2, "Car 08"),
            (17, 3, "Scooter 01"),
            (18, 4, "Scooter 02"),
            (19, 5, "Bike 01"),
            (20, 6, "Bike 02"),
        ]
        for l_num, inst_num, veh_label in wave2:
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

        # Lesson tomorrow for reminders page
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

        # Completed lesson + skill note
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

        # Sample enquiries
        enq1 = rules.create_enquiry(conn, staff_id, "Demo Enquiry 01 (OPEN)", "OPEN-ENQ-DEMO-1", "WhatsApp", "Car Learner")
        rules.update_enquiry_status(conn, staff_id, enq1["enquiry"]["id"], "enrolled")
        rules.create_enquiry(conn, staff_id, "Demo Enquiry 02 (OPEN)", "OPEN-ENQ-DEMO-2", "walk-in", "Two-Wheeler")

        # Sample cash receipt in integer paise (₹1000 GST-inclusive school + ₹500 govt RTO = ₹1500 paid)
        rules.record_payment(
            conn, staff_id, learner_by_phone["OPEN-LEARNER-01"], 100000, 50000, 150000, "cash", demo_date
        )

        # One pending self-registration for office approval queue demo
        rules.register_pending_user(conn, "Pending Learner (OPEN)", "OPEN-PENDING-01", config.DEMO_PASSWORD, "learner")
    finally:
        conn.close()


if __name__ == "__main__":
    seed_demo_db()
    print(f"Demo scenario database rebuilt at {db.DATABASE} for DEMO_DATE={config.DEMO_DATE}")
