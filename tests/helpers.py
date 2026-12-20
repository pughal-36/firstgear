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
