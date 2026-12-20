"""Shared test fixture helpers so schema changes stay isolated from individual test files."""
from datetime import date, timedelta

import db
import rules
import seed
import seed_demo


def init_demo_db(db_path):
    """Seed a temporary database with demo data and return a connection."""
    seed_demo.seed_multi_actor_db(db_path)
    return db.get_db(db_path)


def init_base_db(db_path):
    """Seed a temporary database with base data and return a connection."""
    seed.seed_db(db_path)
    return db.get_db(db_path)


def login_as(client, phone, password=None):
    """Log in via POST /login with the given phone."""
    import config

    return client.post(
        "/login",
        data={"phone": phone, "password": password if password is not None else config.DEMO_PASSWORD},
    )


def get_first_instructor_id(conn, shift_date=None):
    """Return an instructor user ID available for tests."""
    row = conn.execute(
        "SELECT id FROM users WHERE role = 'instructor' AND approval_status = 'approved' ORDER BY id LIMIT 1"
    ).fetchone()
    return row["id"] if row else None


def get_first_vehicle_id(conn, vehicle_type="car"):
    """Return an active vehicle ID of the requested type."""
    row = conn.execute(
        "SELECT id FROM vehicles WHERE vehicle_type = ? AND status = 'active' ORDER BY id LIMIT 1",
        (vehicle_type,),
    ).fetchone()
    return row["id"] if row else None


def future_weekday(days_ahead=3, ref_date=None):
    """Return an ISO date string at least days_ahead in the future."""
    base = date.fromisoformat(ref_date) if ref_date else date.fromisoformat(rules.today_ist())
    return (base + timedelta(days=days_ahead)).isoformat()


def seed_legacy_demo_db(db_path):
    """Legacy OPEN-* demo scenario fixture for pre-Stage-5 UI/retention tests."""
    import config

    seed_demo.seed_multi_actor_db(db_path)
    conn = db.get_db(db_path)
    try:
        demo_date = config.DEMO_DATE
        demo_dt = date.fromisoformat(demo_date)
        user_by_phone = {r["phone"]: r["id"] for r in conn.execute("SELECT id, phone FROM users").fetchall()}
        learner_by_phone = {
            r["phone"]: r["id"]
            for r in conn.execute(
                "SELECT l.id, u.phone FROM learners l JOIN users u ON u.id = l.user_id"
            ).fetchall()
        }
        veh_by_label = {r["label"]: r["id"] for r in conn.execute("SELECT id, label FROM vehicles").fetchall()}
        staff_id = user_by_phone["OPEN-STAFF-1"]
        inst1_id = user_by_phone["OPEN-INST-01"]
        car7_id = veh_by_label["Car 07"]
        car1_id = veh_by_label["Car 01"]

        # Book a lesson on Car 07 on DEMO_DATE + a completed lesson for OPEN-LEARNER-01 + lunch block
        rules.book_lesson(conn, staff_id, learner_by_phone["OPEN-LEARNER-01"], inst1_id, car7_id, demo_date, "07:00", "driving")
        comp = rules.book_lesson(conn, staff_id, learner_by_phone["OPEN-LEARNER-01"], inst1_id, car1_id, demo_date, "09:00", "driving")
        if comp["ok"]:
            rules.complete_lesson(conn, inst1_id, comp["lesson"]["id"])
            rules.save_skill_notes(conn, inst1_id, comp["lesson"]["id"], "Demo note: smooth shifts (OPEN)")
        rules.add_instructor_block(conn, staff_id, inst1_id, demo_date, "11:00", "lunch")
        rules.record_payment(conn, staff_id, learner_by_phone["OPEN-LEARNER-01"], 100000, 0, 100000, "cash", demo_date)
        rules.register_pending_user(conn, "Pending Learner (OPEN)", "OPEN-PENDING-01", config.DEMO_PASSWORD, "learner")
        conn.execute(
            "UPDATE learners SET stage = 'll_issued', ll_number = 'OPEN-LL-DEMO-03', ll_issue_date = ? WHERE id = ?",
            ((demo_dt - timedelta(days=170)).isoformat(), learner_by_phone["OPEN-LEARNER-03"]),
        )
        conn.commit()
    finally:
        conn.close()
