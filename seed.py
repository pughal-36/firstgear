from datetime import date, timedelta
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


# Fictional demo staff and instructors (D-65, D-75). All names, phones, and licence numbers are demo data.
DEMO_OWNER = ("Rajesh Kulkarni", "9000000001", "male")
DEMO_STAFF = ("Sneha Joshi", "9000000002", "female")
DEMO_PARENT = ("Meenakshi Deshmukh", "9300000001", "female")

DEMO_INSTRUCTORS = [
    # 6 car-only instructors
    ("Kavita Nair", "9100000001", "female", "DEMO-MH12-INST-01", 42000, ("car",)),
    ("Arjun Deshpande", "9100000002", "male", "DEMO-MH12-INST-02", 40000, ("car",)),
    ("Sandeep Verma", "9100000003", "male", "DEMO-MH12-INST-03", 40000, ("car",)),
    ("Mahesh Patwardhan", "9100000004", "male", "DEMO-MH12-INST-04", 38000, ("car",)),
    ("Deepak Chavan", "9100000005", "male", "DEMO-MH12-INST-05", 40000, ("car",)),
    ("Nitin Gawande", "9100000006", "male", "DEMO-MH12-INST-06", 38000, ("car",)),
    # 2 two-wheeler-only instructors
    ("Priya Sharma", "9100000007", "female", "DEMO-MH12-INST-07", 35000, ("scooter_gearless", "bike_geared")),
    ("Ramesh Jadhav", "9100000008", "male", "DEMO-MH12-INST-08", 35000, ("scooter_gearless", "bike_geared")),
    # 2 all-category instructors
    ("Anjali Mehta", "9100000009", "female", "DEMO-MH12-INST-09", 45000, ("car", "scooter_gearless", "bike_geared")),
    ("Vikram Salunkhe", "9100000010", "male", "DEMO-MH12-INST-10", 45000, ("car", "scooter_gearless", "bike_geared")),
]


def _seed_courses(conn):
    # D-48 / D-52 / D-63: fixed course fees in integer paise (GST-inclusive at 18%).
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
    # D-35 / D-75: Fictional Indian demo staff, parent, and 10 instructors (no learner logins in base seed).
    users = [
        (DEMO_OWNER[0], DEMO_OWNER[1], password_hash, "owner", DEMO_OWNER[2], "approved"),
        (DEMO_STAFF[0], DEMO_STAFF[1], password_hash, "office_staff", DEMO_STAFF[2], "approved"),
        (DEMO_PARENT[0], DEMO_PARENT[1], password_hash, "parent", DEMO_PARENT[2], "approved"),
    ]
    for name, phone, gender, _lic, _rate, _cats in DEMO_INSTRUCTORS:
        users.append((name, phone, password_hash, "instructor", gender, "approved"))
    conn.executemany(
        """
        INSERT INTO users (name, phone, password_hash, role, gender, approval_status)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        users,
    )
    rows = conn.execute("SELECT id, phone FROM users").fetchall()
    user_by_phone = {row["phone"]: row["id"] for row in rows}
    joined_on = rules.today_ist()
    for _name, phone, _gender, lic_no, rate_paise, cats in DEMO_INSTRUCTORS:
        inst_id = user_by_phone[phone]
        conn.execute(
            """
            INSERT OR IGNORE INTO instructors (user_id, licence_no, joined_on, status, hourly_rate_paise)
            VALUES (?, ?, ?, 'active', ?)
            """,
            (inst_id, lic_no, joined_on, rate_paise),
        )
        conn.executemany(
            "INSERT OR IGNORE INTO instructor_categories (instructor_id, vehicle_type) VALUES (?, ?)",
            [(inst_id, cat) for cat in cats],
        )
    return user_by_phone


# Fictional demo fleet with confirmed Indian vehicle models and demo MH12 FG plates (D-68, D-75).
DEMO_FLEET = [
    # 12 cars
    ("Maruti Suzuki Swift", "car", "MH12 FG 0001", 850000),
    ("Maruti Suzuki Alto K10", "car", "MH12 FG 0002", 650000),
    ("Maruti Suzuki WagonR", "car", "MH12 FG 0003", 700000),
    ("Maruti Suzuki Baleno", "car", "MH12 FG 0004", 900000),
    ("Maruti Suzuki Dzire", "car", "MH12 FG 0005", 880000),
    ("Maruti Suzuki Celerio", "car", "MH12 FG 0006", 680000),
    ("Hyundai Grand i10 Nios", "car", "MH12 FG 0007", 780000),
    ("Hyundai i20", "car", "MH12 FG 0008", 920000),
    ("Hyundai Aura", "car", "MH12 FG 0009", 820000),
    ("Tata Tiago", "car", "MH12 FG 0010", 720000),
    ("Tata Punch", "car", "MH12 FG 0011", 860000),
    ("Tata Altroz", "car", "MH12 FG 0012", 950000),
    # 2 gearless scooters
    ("Honda Activa", "scooter_gearless", "MH12 FG 0013", 180000),
    ("TVS Jupiter", "scooter_gearless", "MH12 FG 0014", 175000),
    # 4 geared bikes under 150 cc
    ("Hero Passion Pro", "bike_geared", "MH12 FG 0015", 160000),
    ("Hero Splendor Plus", "bike_geared", "MH12 FG 0016", 150000),
    ("Bajaj Platina", "bike_geared", "MH12 FG 0017", 155000),
    ("TVS Star City Plus", "bike_geared", "MH12 FG 0018", 165000),
]


def _seed_vehicles(conn, owner_id):
    demo_dt = date.fromisoformat(config.DEMO_DATE)
    now_str = rules.now_ist().replace(microsecond=0).isoformat()
    vehicles = []
    for idx, (label, vtype, plate, _premium) in enumerate(DEMO_FLEET, start=1):
        # Keep staggered annual renewal dates; mark vehicle #3 due soon for reminders demo
        ins_start = (demo_dt - timedelta(days=355 if idx == 3 else 180 - (idx * 5))).isoformat()
        ins_renewal = (date.fromisoformat(ins_start) + timedelta(days=365)).isoformat()
        next_svc = (demo_dt + timedelta(days=7 if idx == 7 else 30 + (idx * 3))).isoformat()
        vehicles.append((label, vtype, plate, "active", ins_renewal, next_svc))

    conn.executemany(
        """
        INSERT INTO vehicles (label, vehicle_type, reg_no, status, insurance_expiry, next_service_date)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        vehicles,
    )

    veh_rows = conn.execute("SELECT id, label, vehicle_type, reg_no, insurance_expiry FROM vehicles ORDER BY id").fetchall()
    premium_by_plate = {plate: prem for _label, _vtype, plate, prem in DEMO_FLEET}
    providers = ("Demo Bharatiya General", "Demo Sahyadri Assurance", "Demo Deccan Insurance")
    expense_cats = ("Servicing", "Washing & Care", "Tyre & Brakes")

    policies = []
    fuel_logs = []
    expenses = []
    for idx, v in enumerate(veh_rows, start=1):
        renewal_str = v["insurance_expiry"]
        start_str = (date.fromisoformat(renewal_str) - timedelta(days=365)).isoformat()
        policies.append(
            (
                v["id"],
                providers[(idx - 1) % len(providers)],
                f"DEMO-POL-FG-{idx:04d}",
                start_str,
                renewal_str,
                premium_by_plate[v["reg_no"]],
                owner_id,
                now_str,
            )
        )
        is_car = v["vehicle_type"] == "car"
        base_odo = 12000 + idx * 1100 if is_car else 4500 + idx * 350
        for f_off, litres, amt in ((21, "20.0" if is_car else "4.5", 210000 if is_car else 48000), (7, "18.5" if is_car else "4.0", 195000 if is_car else 42000)):
            fuel_logs.append(
                (
                    v["id"],
                    (demo_dt - timedelta(days=f_off)).isoformat(),
                    litres,
                    amt,
                    base_odo + (300 if f_off == 7 else 0),
                    owner_id,
                    now_str,
                )
            )
        expenses.append(
            (
                v["id"],
                (demo_dt - timedelta(days=14 + idx)).isoformat(),
                expense_cats[(idx - 1) % len(expense_cats)],
                120000 if is_car else 45000,
                "Routine demo maintenance entry",
                owner_id,
                now_str,
            )
        )

    conn.executemany(
        """
        INSERT INTO insurance_policies (
            vehicle_id, provider, policy_no, start_date, renewal_date, premium_paise, recorded_by, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        policies,
    )
    conn.executemany(
        """
        INSERT INTO vehicle_fuel_log (vehicle_id, log_date, litres, amount_paise, odometer, recorded_by, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        fuel_logs,
    )
    conn.executemany(
        """
        INSERT INTO vehicle_expenses (vehicle_id, expense_date, category, amount_paise, note, recorded_by, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        expenses,
    )


def seed_db(db_path=None):
    """Rebuild DB with base everyday data only (D-30, D-35, D-39, REQ-SEED-04, REQ-SEED-05).

    Loads 4 courses, 55 draft lesson_plans, 4 demo login accounts, and 18 vehicles.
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
        _seed_vehicles(conn, user_by_phone[DEMO_OWNER[1]])
        conn.execute(
            "INSERT INTO activity_logs (actor_id, action, details, created_at) VALUES (?, ?, ?, ?)",
            (
                user_by_phone[DEMO_OWNER[1]],
                "seed_database",
                "Rebuilt base database (4 courses, 55 draft plans, 10 named instructors, 18 vehicles, 0 learners)",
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
