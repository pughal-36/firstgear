"""Deterministic bulk learner seeder (D-70, D-75, REQ-SEED-06).

All names, phones, addresses, licence numbers, and plates are fictional demo data.
Run after seed.py:
    python seed_bulk.py --count 200
"""
import argparse
import random
from collections import defaultdict
from datetime import date, timedelta
from pathlib import Path

from werkzeug.security import generate_password_hash

import config
import db
import rules

# Fictional Indian demo names (marked demo per D-75).
FEMALE_FIRST_NAMES = [
    "Aarohi", "Aditi", "Ananya", "Bhavna", "Deepika", "Divya", "Gauri", "Isha",
    "Janhavi", "Kajal", "Kiran", "Komal", "Meera", "Nandini", "Neha", "Pallavi",
    "Pooja", "Prachi", "Radhika", "Rashi", "Rhea", "Ritu", "Roshni", "Sakshi",
    "Shruti", "Simran", "Snehal", "Sonia", "Swati", "Tanvi", "Vaishali", "Vidya",
]
MALE_FIRST_NAMES = [
    "Aarav", "Aditya", "Akash", "Amit", "Aniket", "Ashish", "Chetan", "Darshan",
    "Gaurav", "Harsh", "Karan", "Kunal", "Manish", "Mayur", "Nikhil", "Omkar",
    "Pranav", "Prashant", "Rahul", "Rohan", "Sachin", "Sameer", "Sanket", "Shubham",
    "Siddharth", "Suraj", "Swapnil", "Tejas", "Tushar", "Varun", "Vishal", "Yash",
]
SURNAMES = [
    "Apte", "Bhosale", "Choudhary", "Desai", "Deshmukh", "Gadgil", "Gaikwad", "Gokhale",
    "Gupta", "Iyer", "Jadhav", "Joshi", "Kale", "Kamble", "Kapoor", "Kulkarni",
    "Mahajan", "More", "Naik", "Patil", "Pawar", "Rane", "Rao", "Sawant", "Shinde",
]
DEMO_STREETS = [
    "Demo MG Road", "Demo Baner Lane 3", "Demo Kothrud Cross", "Demo Shivaji Nagar",
    "Demo Wakad Main", "Demo Viman Nagar", "Demo Hadapsar Park", "Demo Aundh Sector 2",
]
SKILL_NOTES_POOL = [
    "Smooth clutch control and steady mirror checks.",
    "Good lane discipline; practiced gentle braking.",
    "Improved steering alignment on turns.",
    "Practiced hill start rollback control.",
    "Confident reverse parking entry; keep checking blind spots.",
    "Consistent speed control through junctions.",
    "Good signal timing before changing lanes.",
    "Steady balance and calm control in slow traffic.",
]

# Reserved fake phone blocks (strictly disjoint from 9000000001, 9000000002, 9300000001, 9100000001..9100000010).
LEARNER_PHONE_BASE = 9899000000
GUARDIAN_PHONE_BASE = 9898000000


def _to_min(hhmm):
    h, m = (int(x) for x in hhmm.split(":"))
    return h * 60 + m


def _to_hhmm(minutes):
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def _overlaps(s1, e1, s2, e2):
    return s1 < e2 and s2 < e1


def _build_valid_start_minutes(duration_min):
    op_start = _to_min(config.OPERATING_START)
    op_end = _to_min(config.OPERATING_END)
    lunch_start = _to_min(config.LUNCH_START)
    lunch_end = _to_min(config.LUNCH_END)
    starts = []
    cur = op_start
    while cur + duration_min <= op_end:
        if not _overlaps(cur, cur + duration_min, lunch_start, lunch_end):
            starts.append(cur)
        cur += config.SLOT_STEP_MINUTES
    return starts


def _course_quotas(count):
    c_car = round(count * 0.40)
    c_lic = round(count * 0.25)
    c_tw = round(count * 0.25)
    c_ref = count - (c_car + c_lic + c_tw)
    items = (
        ["Car Learner"] * c_car
        + ["Car + Licence"] * c_lic
        + ["Two-Wheeler"] * c_tw
        + ["Refresher"] * max(0, c_ref)
    )
    while len(items) < count:
        items.append("Car Learner")
    return items[:count]


def _stage_quotas(count):
    stages = [
        ("enrolled", round(count * 0.20)),
        ("docs_collected", round(count * 0.15)),
        ("ll_issued", round(count * 0.25)),
        ("ready_for_test", round(count * 0.15)),
        ("passed", round(count * 0.20)),
    ]
    out = []
    for st, n in stages:
        out.extend([st] * n)
    while len(out) < count:
        out.append("failed")
    return out[:count]


def seed_bulk_db(db_path=None, count=200, seed_num=42, clock=None):
    """Populate count fictional Indian learners with realistic history on top of seed.py (idempotent)."""
    if count <= 0:
        return {"inserted": 0, "skipped": True}

    target = Path(db_path) if db_path is not None else db.DATABASE
    if not target.exists():
        raise FileNotFoundError(f"Database not found at {target}. Run seed.py first.")

    rng = random.Random(seed_num)
    demo_date_str = config.DEMO_DATE
    demo_dt = date.fromisoformat(demo_date_str)
    now_str = rules.now_ist(clock).replace(microsecond=0).isoformat()

    conn = db.get_db(target)
    try:
        # Idempotency check: if first reserved bulk phone already exists, skip safely.
        first_phone = str(LEARNER_PHONE_BASE + 1)
        if conn.execute("SELECT 1 FROM users WHERE phone = ?", (first_phone,)).fetchone() is not None:
            return {"inserted": 0, "skipped": True}

        staff_row = conn.execute("SELECT id FROM users WHERE role = 'office_staff' ORDER BY id LIMIT 1").fetchone()
        if staff_row is None:
            raise RuntimeError("No office_staff account found. Run seed.py first.")
        staff_id = staff_row["id"]

        course_rows = {
            r["name"]: dict(r)
            for r in conn.execute("SELECT * FROM courses").fetchall()
        }
        vehicles_by_type = defaultdict(list)
        for v in conn.execute("SELECT id, vehicle_type FROM vehicles WHERE status = 'active' ORDER BY id").fetchall():
            vehicles_by_type[v["vehicle_type"]].append(v["id"])

        inst_cats = {}
        for r in conn.execute("SELECT instructor_id, vehicle_type FROM instructor_categories").fetchall():
            inst_cats.setdefault(r["instructor_id"], set()).add(r["vehicle_type"])

        # Pre-seed occupancy maps from any existing active lessons/blocks/leaves
        inst_busy = defaultdict(list)
        veh_busy = defaultdict(list)
        learner_busy = defaultdict(list)
        for les in conn.execute(
            """
            SELECT learner_id, instructor_id, vehicle_id, lesson_date, start_time, end_time
            FROM lessons
            WHERE status IN ('booked', 'completed', 'cancelled_late', 'reassigned')
            """
        ).fetchall():
            span = (_to_min(les["start_time"]), _to_min(les["end_time"]))
            inst_busy[(les["instructor_id"], les["lesson_date"])].append(span)
            veh_busy[(les["vehicle_id"], les["lesson_date"])].append(span)
            learner_busy[(les["learner_id"], les["lesson_date"])].append(span)
        for blk in conn.execute(
            "SELECT instructor_id, block_date, start_time, end_time FROM instructor_blocks"
        ).fetchall():
            inst_busy[(blk["instructor_id"], blk["block_date"])].append(
                (_to_min(blk["start_time"]), _to_min(blk["end_time"]))
            )
        approved_leaves = defaultdict(list)
        for lv in conn.execute(
            "SELECT instructor_id, start_date, end_date FROM instructor_leaves WHERE status = 'approved'"
        ).fetchall():
            approved_leaves[lv["instructor_id"]].append((lv["start_date"], lv["end_date"]))

        def _is_on_leave(iid, d_str):
            return any(s <= d_str <= e for s, e in approved_leaves.get(iid, ()))

        def _slot_free(busy_list, s_min, e_min):
            return all(not _overlaps(s_min, e_min, bs, be) for bs, be in busy_list)

        valid_starts_by_dur = {
            30: _build_valid_start_minutes(30),
            45: _build_valid_start_minutes(45),
            60: _build_valid_start_minutes(60),
        }
        rush_start = _to_min("07:00")
        rush_end = _to_min("09:00")

        # Unique 4-digit learner codes & 6-digit access codes
        existing_lc = {r["learner_code"] for r in conn.execute("SELECT learner_code FROM learners").fetchall()}
        existing_ac = {r["access_code"] for r in conn.execute("SELECT access_code FROM learners").fetchall()}
        existing_app_no = {
            r["application_no"] for r in conn.execute("SELECT application_no FROM learners").fetchall()
        }

        def _next_learner_code():
            while True:
                c = f"{rng.randint(1000, 9999)}"
                if c not in existing_lc:
                    existing_lc.add(c)
                    return c

        def _next_access_code():
            while True:
                c = f"{rng.randint(100000, 999999)}"
                if c not in existing_ac:
                    existing_ac.add(c)
                    return c

        # Hash demo password once for fast bulk insertion
        pw_hash = generate_password_hash(config.DEMO_PASSWORD)

        course_list = _course_quotas(count)
        rng.shuffle(course_list)
        stage_list = _stage_quotas(count)
        rng.shuffle(stage_list)

        # Spread preference indices deterministically (~15% female preference)
        female_pref_count = round(count * 0.15)
        female_pref_indices = set(rng.sample(range(count), k=female_pref_count))

        past_days = [(demo_dt - timedelta(days=d)).isoformat() for d in range(42, 0, -1)]
        future_days = [(demo_dt + timedelta(days=d)).isoformat() for d in range(0, 15)]
        receipt_seq = defaultdict(int)
        for r in conn.execute("SELECT receipt_no FROM payments").fetchall():
            parts = r["receipt_no"].split("-")
            if len(parts) == 3 and parts[2].isdigit():
                receipt_seq[parts[1]] = max(receipt_seq[parts[1]], int(parts[2]))

        def _next_receipt(paid_at_str):
            d_key = paid_at_str.replace("-", "")
            receipt_seq[d_key] += 1
            return f"FG-{d_key}-{receipt_seq[d_key]:04d}"

        for idx in range(count):
            c_name = course_list[idx]
            course = course_rows[c_name]
            stage = stage_list[idx]
            prefer_female = 1 if idx in female_pref_indices else 0
            gender = "female" if (prefer_female or rng.random() < 0.45) else "male"
            first = rng.choice(FEMALE_FIRST_NAMES if gender == "female" else MALE_FIRST_NAMES)
            last = rng.choice(SURNAMES)
            full_name = f"{first} {last}"
            phone = str(LEARNER_PHONE_BASE + idx + 1)

            if c_name == "Two-Wheeler":
                pref_vtype = rng.choice(("scooter_gearless", "bike_geared"))
            elif c_name == "Refresher":
                pref_vtype = None
            else:
                pref_vtype = "car"

            # LL and test dates consistent with 30-day & 180-day rules
            ll_number = None
            ll_issue_date = None
            test_date = None
            docs_verified = 1 if stage != "enrolled" else rng.choice((0, 1))
            ll_verified = 0
            if stage in ("ll_issued", "ready_for_test", "passed", "failed"):
                if stage == "ll_issued":
                    ll_age = rng.randint(10, 150)
                elif stage == "ready_for_test":
                    ll_age = rng.randint(35, 140)
                    t_offset = rng.randint(30, min(ll_age, 120))
                    ll_issue_dt = demo_dt - timedelta(days=ll_age)
                    test_date = (ll_issue_dt + timedelta(days=t_offset)).isoformat()
                else:
                    ll_age = rng.randint(45, 160)
                    t_offset = rng.randint(30, ll_age)
                    ll_issue_dt = demo_dt - timedelta(days=ll_age)
                    test_date = (ll_issue_dt + timedelta(days=t_offset)).isoformat()
                ll_issue_date = (demo_dt - timedelta(days=ll_age)).isoformat()
                ll_number = f"DEMO-LL-{idx + 1:04d}"
                ll_verified = 1

            pickup_address = f"{rng.randint(1, 99)}, {rng.choice(DEMO_STREETS)}"
            guardian_name = None
            guardian_phone = None
            if rng.random() < 0.45:
                guardian_name = f"{rng.choice(MALE_FIRST_NAMES + FEMALE_FIRST_NAMES)} {last}"
                guardian_phone = str(GUARDIAN_PHONE_BASE + idx + 1)

            total_lessons = course["total_lessons"]
            remaining_lessons = total_lessons  # adjusted after allocating lessons

            u_cur = conn.execute(
                """
                INSERT INTO users (name, phone, password_hash, role, gender, approval_status)
                VALUES (?, ?, ?, 'learner', ?, 'approved')
                """,
                (full_name, phone, pw_hash, gender),
            )
            user_id = u_cur.lastrowid

            app_no = f"FG-{demo_date_str[:4]}-{idx + 1:04d}"
            while app_no in existing_app_no:
                app_no = f"FG-{demo_date_str[:4]}-{rng.randint(1000, 9999)}"
            existing_app_no.add(app_no)

            l_cur = conn.execute(
                """
                INSERT INTO learners (
                    user_id, learner_code, access_code, application_no, course_id, stage,
                    prefer_female_instructor, total_lessons, remaining_lessons,
                    has_existing_ll, ll_number, ll_issue_date, test_date,
                    pickup_address, guardian_name, guardian_phone,
                    docs_verified, ll_verified, assigned_instructor_id, preferred_vehicle_type
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    user_id,
                    _next_learner_code(),
                    _next_access_code(),
                    app_no,
                    course["id"],
                    stage,
                    prefer_female,
                    total_lessons,
                    remaining_lessons,
                    ll_number,
                    ll_issue_date,
                    test_date,
                    pickup_address,
                    guardian_name,
                    guardian_phone,
                    docs_verified,
                    ll_verified,
                    None,
                    pref_vtype,
                ),
            )
            learner_id = l_cur.lastrowid

            chosen_inst, assign_err = rules.choose_balanced_instructor(
                conn,
                learner_id,
                on_date=demo_date_str,
                seed=seed_num + idx,
                clock=clock,
            )
            if assign_err is not None or chosen_inst is None:
                raise RuntimeError(f"Could not assign instructor for idx={idx}: {assign_err}")
            assigned_inst_id = chosen_inst["id"]
            conn.execute(
                "UPDATE learners SET assigned_instructor_id = ? WHERE id = ?",
                (assigned_inst_id, learner_id),
            )

            # Plan lessons consistent with stage
            if c_name == "Refresher":
                n_comp = rng.randint(1, 3)
                n_book = rng.randint(0, 1)
            elif stage == "passed":
                n_comp = rng.randint(6, 10) if total_lessons == 10 else rng.randint(8, 12)
                n_book = 0
            elif stage == "failed":
                n_comp = rng.randint(4, 7)
                n_book = rng.randint(1, 2)
            elif stage == "ready_for_test":
                n_comp = rng.randint(4, 6)
                n_book = rng.randint(1, 2)
            elif stage == "ll_issued":
                n_comp = rng.randint(2, 4)
                n_book = rng.randint(1, 2)
            else:
                n_comp = rng.randint(0, 2)
                n_book = rng.randint(0, 2)

            dur = course["lesson_minutes"]
            valid_starts = valid_starts_by_dur[dur]
            sim_count = 0
            consumed = 0
            candidate_vtypes = (
                sorted(inst_cats.get(assigned_inst_id, set()))
                if c_name == "Refresher"
                else [pref_vtype]
            )
            # Only pick vehicle types taught by assigned instructor
            allowed_vtypes = sorted(vt for vt in candidate_vtypes if vt in inst_cats.get(assigned_inst_id, set()))
            if not allowed_vtypes:
                allowed_vtypes = sorted(inst_cats[assigned_inst_id])

            def _try_place(target_days, target_status):
                nonlocal sim_count, consumed
                vtype = rng.choice(allowed_vtypes)
                v_pool = list(vehicles_by_type[vtype])
                rng.shuffle(v_pool)
                for _attempt in range(25):
                    d_str = rng.choice(target_days)
                    if _is_on_leave(assigned_inst_id, d_str):
                        continue
                    s_min = rng.choice(valid_starts)
                    e_min = s_min + dur
                    # Keep DEMO_DATE 07:00-09:00 and 11:00-12:00 free for seed_demo.py
                    if d_str == demo_date_str and (
                        _overlaps(s_min, e_min, rush_start, rush_end)
                        or _overlaps(s_min, e_min, _to_min("11:00"), _to_min("12:00"))
                    ):
                        continue
                    if not _slot_free(inst_busy[(assigned_inst_id, d_str)], s_min, e_min):
                        continue
                    if not _slot_free(learner_busy[(learner_id, d_str)], s_min, e_min):
                        continue
                    chosen_vid = None
                    for vid in v_pool:
                        if _slot_free(veh_busy[(vid, d_str)], s_min, e_min):
                            chosen_vid = vid
                            break
                    if chosen_vid is None:
                        continue

                    if c_name == "Refresher":
                        l_type = "refresher"
                    elif c_name in ("Car Learner", "Car + Licence") and sim_count < 4 and rng.random() < 0.25:
                        l_type = "simulator"
                        sim_count += 1
                    else:
                        l_type = "driving"

                    notes_val = rng.choice(SKILL_NOTES_POOL) if target_status == "completed" else None
                    les_cur = conn.execute(
                        """
                        INSERT INTO lessons (
                            learner_id, instructor_id, vehicle_id, lesson_type,
                            lesson_date, start_time, end_time, status, is_extra, skill_notes
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0, ?)
                        """,
                        (
                            learner_id,
                            assigned_inst_id,
                            chosen_vid,
                            l_type,
                            d_str,
                            _to_hhmm(s_min),
                            _to_hhmm(e_min),
                            target_status,
                            notes_val,
                        ),
                    )
                    les_id = les_cur.lastrowid
                    inst_busy[(assigned_inst_id, d_str)].append((s_min, e_min))
                    veh_busy[(chosen_vid, d_str)].append((s_min, e_min))
                    learner_busy[(learner_id, d_str)].append((s_min, e_min))
                    consumed += 1

                    if target_status == "completed":
                        base_skill = rng.randint(2, 4) if stage in ("enrolled", "docs_collected", "ll_issued") else rng.randint(3, 5)
                        for skill in rules.SKILL_LIST:
                            rating = max(1, min(5, base_skill + rng.choice((-1, 0, 1))))
                            conn.execute(
                                "INSERT INTO lesson_ratings (lesson_id, skill, rating) VALUES (?, ?, ?)",
                                (les_id, skill, rating),
                            )
                    return True
                return False

            for _ in range(n_comp):
                _try_place(past_days, "completed")
            for _ in range(n_book):
                _try_place(future_days, "booked")

            if total_lessons is not None:
                rem = total_lessons - consumed
                conn.execute("UPDATE learners SET remaining_lessons = ? WHERE id = ?", (rem, learner_id))

            # GST-inclusive payments per D-63 & D-77
            totals = rules._compute_learner_due_and_paid(conn, learner_id)
            due = totals["total_due_paise"]
            pay_roll = rng.random()
            if due > 0 and pay_roll < 0.80:
                if pay_roll < 0.45:
                    # Full payment (one installment)
                    portion = due
                else:
                    # Partial payment (40%-70% rounded to whole rupees)
                    portion = (due * rng.randint(40, 70) // 100 // 100) * 100
                    if portion <= 0:
                        portion = min(due, 10000)
                bill = rules.compute_bill(portion, 0)
                base_p = bill["school_fee_paise"]
                gst_p = bill["gst_amount_paise"]
                paid_at = rng.choice(past_days)
                method = rng.choice(("cash", "card", "upi"))
                conn.execute(
                    """
                    INSERT INTO payments (
                        learner_id, receipt_no, school_fee_paise, gst_amount_paise,
                        govt_rto_fee_paise, amount_paid_paise, method, recorded_by, paid_at
                    ) VALUES (?, ?, ?, ?, 0, ?, ?, ?, ?)
                    """,
                    (learner_id, _next_receipt(paid_at), base_p, gst_p, base_p + gst_p, method, staff_id, paid_at),
                )

            if (idx + 1) % 50 == 0:
                conn.commit()

        conn.execute(
            "INSERT INTO activity_logs (actor_id, action, details, created_at) VALUES (?, ?, ?, ?)",
            (staff_id, "seed_bulk", f"Inserted {count} fictional demo learners (seed={seed_num})", now_str),
        )
        conn.commit()
        return {"inserted": count, "skipped": False}
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Seed fictional bulk learners into FirstGear DB.")
    parser.add_argument("--count", type=int, default=200, help="Number of fictional learners to seed (default: 200)")
    parser.add_argument("--db", type=str, default=None, help="Optional database path")
    args = parser.parse_args()
    result = seed_bulk_db(db_path=args.db, count=args.count)
    print(f"Bulk seed complete: {result}")
