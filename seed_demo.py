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


JUDGE_LEARNER_PHONE = "9899000900"
JUDGE_LEARNER_CODE = "7777"
JUDGE_ACCESS_CODE = "246810"
BREAKDOWN_VEHICLE_LABEL = "Hyundai Grand i10 Nios"


def seed_demo_db(db_path=None):
    """Layer Round 2 demo scenario on top of seed.py + seed_bulk.py (D-29, D-59, D-75, REQ-SEED-03)."""
    target = Path(db_path) if db_path is not None else db.DATABASE
    if not target.exists():
        seed.seed_db(target)

    conn = db.get_db(target)
    try:
        learner_cnt = conn.execute("SELECT COUNT(*) FROM learners").fetchone()[0]
    finally:
        conn.close()
    if learner_cnt == 0:
        import seed_bulk

        seed_bulk.seed_bulk_db(target, count=200)

    conn = db.get_db(target)
    try:
        # Idempotency check: skip if judges' demo learner already exists.
        if conn.execute("SELECT 1 FROM users WHERE phone = ?", (JUDGE_LEARNER_PHONE,)).fetchone() is not None:
            return {"skipped": True}

        demo_date = config.DEMO_DATE
        demo_dt = date.fromisoformat(demo_date)
        tomorrow = (demo_dt + timedelta(days=1)).isoformat()
        staff_id = conn.execute("SELECT id FROM users WHERE role = 'office_staff' ORDER BY id LIMIT 1").fetchone()["id"]
        parent_id = conn.execute("SELECT id FROM users WHERE role = 'parent' ORDER BY id LIMIT 1").fetchone()["id"]
        inst_rows = conn.execute(
            """
            SELECT u.id, u.name, u.phone
            FROM instructors i
            JOIN users u ON u.id = i.user_id
            WHERE i.status = 'active'
            ORDER BY u.id
            """
        ).fetchall()
        inst_by_phone = {r["phone"]: r["id"] for r in inst_rows}
        kavita_id = inst_by_phone.get(config.DEMO_ACCOUNTS["instructor"], inst_rows[0]["id"])
        car_course_id = conn.execute("SELECT id FROM courses WHERE name = 'Car Learner'").fetchone()["id"]

        # Create judges' demo learner (D-59) with predictable learner_code + access_code
        pw_hash = generate_password_hash(config.DEMO_PASSWORD)
        u_cur = conn.execute(
            """
            INSERT INTO users (name, phone, password_hash, role, gender, approval_status)
            VALUES (?, ?, ?, 'learner', 'male', 'approved')
            """,
            ("Rohan Kulkarni", JUDGE_LEARNER_PHONE, pw_hash),
        )
        judge_uid = u_cur.lastrowid

        l_code = JUDGE_LEARNER_CODE
        if conn.execute("SELECT 1 FROM learners WHERE learner_code = ?", (l_code,)).fetchone() is not None:
            l_code = utils.generate_learner_code(conn)
        a_code = JUDGE_ACCESS_CODE
        if conn.execute("SELECT 1 FROM learners WHERE access_code = ?", (a_code,)).fetchone() is not None:
            a_code = utils.generate_access_code()

        ll_issue = (demo_dt - timedelta(days=45)).isoformat()
        l_cur = conn.execute(
            """
            INSERT INTO learners (
                user_id, learner_code, access_code, application_no, course_id, stage,
                prefer_female_instructor, total_lessons, remaining_lessons,
                has_existing_ll, ll_number, ll_issue_date, pickup_address,
                guardian_name, guardian_phone, docs_verified, ll_verified,
                assigned_instructor_id, preferred_vehicle_type
            ) VALUES (?, ?, ?, ?, ?, 'll_issued', 0, 20, 20, 0, 'DEMO-LL-JUDGE-01', ?, '12 Demo Karve Road', 'Meenakshi Deshmukh', ?, 1, 1, ?, 'car')
            """,
            (judge_uid, l_code, a_code, utils.generate_application_no(conn), car_course_id, ll_issue, config.DEMO_ACCOUNTS["parent"], kavita_id),
        )
        judge_lid = l_cur.lastrowid

        # Link demo parent to judges' demo learner
        conn.execute(
            "INSERT OR IGNORE INTO guardians (parent_user_id, learner_id) VALUES (?, ?)",
            (parent_id, judge_lid),
        )
        conn.commit()

        # Give judges' demo learner 4 completed lessons with notes + ratings before DEMO_DATE
        car_vehicles = conn.execute(
            "SELECT id, label FROM vehicles WHERE vehicle_type = 'car' AND status = 'active' ORDER BY id"
        ).fetchall()
        tw_vehicles = conn.execute(
            "SELECT id, label, vehicle_type FROM vehicles WHERE vehicle_type IN ('scooter_gearless', 'bike_geared') AND status = 'active' ORDER BY id"
        ).fetchall()
        bd_veh = next((v for v in car_vehicles if v["label"] == BREAKDOWN_VEHICLE_LABEL), car_vehicles[0])
        car1_id = car_vehicles[0]["id"]

        hist_notes = [
            "Mirror checks and seating posture mastered.",
            "Smooth biting point and gear transitions on simulator.",
            "Steady lane keeping and turn signals in light traffic.",
            "Good parallel parking alignment and brake control.",
        ]
        completed_placed = 0
        for d_off in range(14, 0, -1):
            if completed_placed >= 4:
                break
            d_str = (demo_dt - timedelta(days=d_off)).isoformat()
            for t_str in ("15:00", "14:00", "13:15", "10:00", "09:00", "07:00"):
                res = rules.book_lesson(conn, staff_id, judge_lid, kavita_id, car1_id, d_str, t_str, "driving")
                if res["ok"]:
                    les_id = res["lesson"]["id"]
                    rules.complete_lesson(conn, kavita_id, les_id)
                    rules.save_skill_notes(
                        conn,
                        kavita_id,
                        les_id,
                        hist_notes[completed_placed],
                        ratings={
                            "steering": 3 + (completed_placed >= 2),
                            "reverse parking": 3 + (completed_placed >= 3),
                            "hill start": 3 + (completed_placed >= 2),
                            "clutch": 3 + (completed_placed >= 1),
                            "brake": 4,
                        },
                    )
                    completed_placed += 1
                    break

        # Partial GST-inclusive payment for judges' demo learner (₹3000.00)
        rules.record_payment(conn, staff_id, judge_lid, 300000, 0, 300000, "upi", demo_date)

        # Build 7 AM rush on DEMO_DATE (at least 15 distinct learners; 07:00-09:00 left free by seed_bulk.py)
        inst_cats = {}
        for r in conn.execute("SELECT instructor_id, vehicle_type FROM instructor_categories").fetchall():
            inst_cats.setdefault(r["instructor_id"], set()).add(r["vehicle_type"])

        car_insts = [r["id"] for r in inst_rows if "car" in inst_cats.get(r["id"], set())]
        tw_insts = [r["id"] for r in inst_rows if "scooter_gearless" in inst_cats.get(r["id"], set()) and r["id"] not in car_insts]

        # Collect distinct bulk learners with remaining_lessons > 0 grouped by assigned instructor
        bulk_car_by_inst = {}
        for r in conn.execute(
            """
            SELECT l.id, l.assigned_instructor_id FROM learners l
            JOIN courses c ON c.id = l.course_id
            WHERE l.id != ? AND c.vehicle_type = 'car' AND l.remaining_lessons > 0
            ORDER BY l.id
            """,
            (judge_lid,),
        ).fetchall():
            bulk_car_by_inst.setdefault(r["assigned_instructor_id"], []).append(r["id"])

        bulk_tw_by_inst = {}
        for r in conn.execute(
            """
            SELECT l.id, l.assigned_instructor_id, l.preferred_vehicle_type FROM learners l
            JOIN courses c ON c.id = l.course_id
            WHERE l.id != ? AND c.name = 'Two-Wheeler' AND l.remaining_lessons > 0
            ORDER BY l.id
            """,
            (judge_lid,),
        ).fetchall():
            bulk_tw_by_inst.setdefault(r["assigned_instructor_id"], []).append((r["id"], r["preferred_vehicle_type"]))

        rush_booked_learners = set()

        def _pick_car_learner(iid):
            pool = bulk_car_by_inst.get(iid, [])
            while pool:
                cand = pool.pop(0)
                if cand not in rush_booked_learners:
                    return cand
            return None

        def _pick_tw_learner(iid):
            pool = bulk_tw_by_inst.get(iid, [])
            while pool:
                cand, vtype = pool.pop(0)
                if cand not in rush_booked_learners:
                    return cand, vtype
            return None, None

        # Wave 1 at 07:00: 8 car lessons (includes bd_veh!) + 2 two-wheeler lessons
        w1_cars = [bd_veh["id"]] + [v["id"] for v in car_vehicles if v["id"] != bd_veh["id"]]
        for i, iid in enumerate(car_insts[:8]):
            lid = judge_lid if i == 0 else _pick_car_learner(iid)
            if lid is None:
                continue
            res = rules.book_lesson(conn, staff_id, lid, iid, w1_cars[i], demo_date, "07:00", "driving")
            if res["ok"]:
                rush_booked_learners.add(lid)

        for iid in tw_insts[:2]:
            lid, p_vtype = _pick_tw_learner(iid)
            if lid is None:
                continue
            veh_match = next((v["id"] for v in tw_vehicles if v["vehicle_type"] == p_vtype), tw_vehicles[0]["id"])
            res = rules.book_lesson(conn, staff_id, lid, iid, veh_match, demo_date, "07:00", "driving")
            if res["ok"]:
                rush_booked_learners.add(lid)

        # Wave 2 at 07:45 (6 cars, including 2nd lesson on bd_veh!) and 07:30 (2 two-wheelers)
        w2_car_vehs = [bd_veh["id"], w1_cars[1], w1_cars[2], w1_cars[3], w1_cars[4], w1_cars[5]]
        for i, vid in enumerate(w2_car_vehs):
            iid = car_insts[(i + 1) % len(car_insts)]
            lid = _pick_car_learner(iid)
            if lid is None:
                continue
            res = rules.book_lesson(conn, staff_id, lid, iid, vid, demo_date, "07:45", "driving")
            if res["ok"]:
                rush_booked_learners.add(lid)

        for iid in tw_insts[:2]:
            lid, p_vtype = _pick_tw_learner(iid)
            if lid is None:
                continue
            veh_match = next((v["id"] for v in tw_vehicles if v["vehicle_type"] == p_vtype), tw_vehicles[0]["id"])
            res = rules.book_lesson(conn, staff_id, lid, iid, veh_match, demo_date, "07:30", "driving")
            if res["ok"]:
                rush_booked_learners.add(lid)

        # Tomorrow lesson for judges' demo learner (reminders page)
        for t_str in ("09:00", "10:00", "14:00", "15:00"):
            if rules.book_lesson(conn, staff_id, judge_lid, kavita_id, car1_id, tomorrow, t_str, "driving")["ok"]:
                break

        # 1 lunch block on Kavita Nair (11:00-12:00) on DEMO_DATE
        rules.add_instructor_block(conn, staff_id, kavita_id, demo_date, "11:00", "lunch")

        # 2 sample enquiries + 1 pending self-registration
        enq1 = rules.create_enquiry(conn, staff_id, "Siddharth Joshi", "9897000001", "WhatsApp", "Car Learner")
        if enq1["ok"]:
            rules.update_enquiry_status(conn, staff_id, enq1["enquiry"]["id"], "enrolled")
        rules.create_enquiry(conn, staff_id, "Meera Nair", "9897000002", "walk-in", "Two-Wheeler")
        rules.register_pending_user(conn, "Pooja Sawant", "9899000999", config.DEMO_PASSWORD, "learner")

        return {
            "skipped": False,
            "rush_learners": len(rush_booked_learners),
            "judge_learner_code": l_code,
            "judge_access_code": a_code,
            "breakdown_vehicle": bd_veh["label"],
        }
    finally:
        conn.close()


if __name__ == "__main__":
    seed_demo_db()
    print(f"Demo scenario database rebuilt at {db.DATABASE} for DEMO_DATE={config.DEMO_DATE}")
