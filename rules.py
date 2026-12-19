from datetime import date, datetime, timedelta

import config


def _to_minutes(hhmm):
    hour, minute = hhmm.split(":")
    return int(hour) * 60 + int(minute)


def compute_end_time(start_time, duration_minutes):
    """Add duration_minutes to an HH:MM 24-hour string."""
    start_dt = datetime.strptime(start_time, "%H:%M")
    return (start_dt + timedelta(minutes=duration_minutes)).strftime("%H:%M")


def log_activity(conn, actor_id, action, details):
    """Write an audit row inside the caller's active transaction."""
    conn.execute(
        "INSERT INTO activity_logs (actor_id, action, details, created_at) VALUES (?, ?, ?, ?)",
        (actor_id, action, details, datetime.now().isoformat(timespec="seconds")),
    )


def slots_overlap(start_a, end_a, start_b, end_b):
    """Return True when [start_a, end_a) overlaps [start_b, end_b)."""
    return start_a < end_b and end_a > start_b


def list_available_instructors(conn, female_only=False):
    """Return instructors, optionally restricted to gender = 'female'."""
    if female_only:
        rows = conn.execute(
            "SELECT id, name, phone, gender FROM users WHERE role = 'instructor' AND gender = 'female' ORDER BY id"
        ).fetchall()
    else:
        rows = conn.execute(
            "SELECT id, name, phone, gender FROM users WHERE role = 'instructor' ORDER BY id"
        ).fetchall()
    return [dict(row) for row in rows]


def _check_operating_hours(start_time, end_time):
    op_start = _to_minutes(config.OPERATING_START)
    op_end = _to_minutes(config.OPERATING_END)
    s_min = _to_minutes(start_time)
    e_min = _to_minutes(end_time)
    if s_min < op_start or e_min > op_end or e_min <= s_min:
        return False
    return True


def _check_instructor_shift(conn, instructor_id, lesson_date, start_time, end_time):
    shifts = conn.execute(
        "SELECT shift FROM instructor_shifts WHERE instructor_id = ? AND shift_date = ?",
        (instructor_id, lesson_date),
    ).fetchall()
    if not shifts:
        return False
    s_min = _to_minutes(start_time)
    e_min = _to_minutes(end_time)
    for row in shifts:
        win_start, win_end = config.SHIFT_WINDOWS[row["shift"]]
        if s_min >= _to_minutes(win_start) and e_min <= _to_minutes(win_end):
            return True
    return False


def _has_overlap(conn, column, entity_id, lesson_date, start_time, end_time, exclude_lesson_id=None):
    # Only 'cancelled' frees the slot; 'cancelled_late', 'booked', 'completed', 'reassigned' block it.
    if exclude_lesson_id is not None:
        rows = conn.execute(
            f"""
            SELECT id FROM lessons
            WHERE {column} = ? AND lesson_date = ? AND status != 'cancelled'
              AND id != ? AND start_time < ? AND end_time > ?
            """,
            (entity_id, lesson_date, exclude_lesson_id, end_time, start_time),
        ).fetchall()
    else:
        rows = conn.execute(
            f"""
            SELECT id FROM lessons
            WHERE {column} = ? AND lesson_date = ? AND status != 'cancelled'
              AND start_time < ? AND end_time > ?
            """,
            (entity_id, lesson_date, end_time, start_time),
        ).fetchall()
    return len(rows) > 0


def book_lesson(
    conn,
    actor_id,
    learner_id,
    instructor_id,
    vehicle_id,
    lesson_date,
    start_time,
    lesson_type="driving",
    prefer_female_only=False,
):
    """Book a single lesson in one transaction with hour, shift, gender, and overlap checks."""
    learner = conn.execute(
        """
        SELECT l.*, c.lesson_minutes, c.vehicle_type AS course_vehicle_type,
               c.extra_lesson_rate, c.name AS course_name
        FROM learners l
        JOIN courses c ON c.id = l.course_id
        WHERE l.id = ?
        """,
        (learner_id,),
    ).fetchone()
    if learner is None:
        return {"ok": False, "status": 404, "error": "Learner not found"}

    instructor = conn.execute(
        "SELECT id, role, gender FROM users WHERE id = ? AND role = 'instructor'",
        (instructor_id,),
    ).fetchone()
    if instructor is None:
        return {"ok": False, "status": 404, "error": "Instructor not found"}

    if (prefer_female_only or learner["prefer_female_instructor"]) and instructor["gender"] != "female":
        return {"ok": False, "status": 409, "error": "Female instructor required for this booking"}

    vehicle = conn.execute(
        "SELECT id, vehicle_type, status FROM vehicles WHERE id = ?",
        (vehicle_id,),
    ).fetchone()
    if vehicle is None or vehicle["status"] != "active":
        return {"ok": False, "status": 409, "error": "Vehicle is not available"}

    if learner["course_vehicle_type"] is not None and vehicle["vehicle_type"] != learner["course_vehicle_type"]:
        return {"ok": False, "status": 409, "error": "Vehicle type does not match course"}

    end_time = compute_end_time(start_time, learner["lesson_minutes"])
    if not _check_operating_hours(start_time, end_time):
        return {"ok": False, "status": 409, "error": "Lesson must be within 06:00 to 20:00"}

    if not _check_instructor_shift(conn, instructor_id, lesson_date, start_time, end_time):
        return {"ok": False, "status": 409, "error": "Lesson is outside instructor shift"}

    try:
        if _has_overlap(conn, "instructor_id", instructor_id, lesson_date, start_time, end_time):
            return {"ok": False, "status": 409, "error": "Instructor already booked in this slot"}
        if _has_overlap(conn, "vehicle_id", vehicle_id, lesson_date, start_time, end_time):
            return {"ok": False, "status": 409, "error": "Vehicle already booked in this slot"}

        is_extra = 0
        extra_fee = 0
        actual_type = lesson_type
        decrement_count = False
        if lesson_type == "extra":
            is_extra = 1
            extra_fee = learner["extra_lesson_rate"]
        elif lesson_type in ("driving", "simulator") and learner["remaining_lessons"] is not None:
            if learner["remaining_lessons"] <= 0:
                actual_type = "extra"
                is_extra = 1
                extra_fee = learner["extra_lesson_rate"]
            else:
                decrement_count = True

        cursor = conn.execute(
            """
            INSERT INTO lessons (
                learner_id, instructor_id, vehicle_id, lesson_type,
                lesson_date, start_time, end_time, status, is_extra
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, 'booked', ?)
            """,
            (learner_id, instructor_id, vehicle_id, actual_type, lesson_date, start_time, end_time, is_extra),
        )
        lesson_id = cursor.lastrowid
        if decrement_count:
            conn.execute(
                "UPDATE learners SET remaining_lessons = remaining_lessons - 1 WHERE id = ?",
                (learner_id,),
            )

        extra_note = f" extra_fee={int(extra_fee)}" if is_extra else ""
        log_activity(
            conn,
            actor_id,
            "book_lesson",
            f"lesson_id={lesson_id} learner_id={learner_id} instructor_id={instructor_id} vehicle_id={vehicle_id} type={actual_type} {lesson_date} {start_time}-{end_time}{extra_note}",
        )
        conn.commit()
    except Exception:
        conn.rollback()
        raise

    lesson = dict(conn.execute("SELECT * FROM lessons WHERE id = ?", (lesson_id,)).fetchone())
    result = {"ok": True, "status": 200, "lesson": lesson}
    if is_extra:
        result["extra_fee"] = extra_fee
    return result


def cancel_lesson(conn, actor_id, lesson_id, now=None):
    """Cancel a booked lesson; >=3h ahead restores count and frees slot, <3h keeps both."""
    current_dt = now if now is not None else datetime.now()
    lesson = conn.execute("SELECT * FROM lessons WHERE id = ?", (lesson_id,)).fetchone()
    if lesson is None:
        return {"ok": False, "status": 404, "error": "Lesson not found"}
    if lesson["status"] != "booked":
        return {"ok": False, "status": 409, "error": "Only booked lessons can be cancelled"}

    start_dt = datetime.strptime(f"{lesson['lesson_date']} {lesson['start_time']}", "%Y-%m-%d %H:%M")
    hours_until = (start_dt - current_dt).total_seconds() / 3600.0
    restore_count = False

    if hours_until >= 3.0:
        new_status = "cancelled"
        if lesson["is_extra"] == 0 and lesson["lesson_type"] in ("driving", "simulator"):
            learner = conn.execute(
                "SELECT remaining_lessons FROM learners WHERE id = ?",
                (lesson["learner_id"],),
            ).fetchone()
            if learner is not None and learner["remaining_lessons"] is not None:
                restore_count = True
    else:
        new_status = "cancelled_late"

    try:
        conn.execute(
            "UPDATE lessons SET status = ? WHERE id = ?",
            (new_status, lesson_id),
        )
        if restore_count:
            conn.execute(
                "UPDATE learners SET remaining_lessons = remaining_lessons + 1 WHERE id = ?",
                (lesson["learner_id"],),
            )
        log_activity(
            conn,
            actor_id,
            "cancel_lesson",
            f"lesson_id={lesson_id} status={new_status} restored={restore_count}",
        )
        conn.commit()
    except Exception:
        conn.rollback()
        raise

    updated = dict(conn.execute("SELECT * FROM lessons WHERE id = ?", (lesson_id,)).fetchone())
    return {"ok": True, "status": 200, "lesson": updated, "restored": restore_count}


def report_vehicle_breakdown(conn, actor_id, vehicle_id, incident_date, incident_time, notes=""):
    """Mark a vehicle out_of_service and reassign its booked lessons for the day atomically."""
    vehicle = conn.execute("SELECT * FROM vehicles WHERE id = ?", (vehicle_id,)).fetchone()
    if vehicle is None:
        return {"ok": False, "status": 404, "error": "Vehicle not found"}

    try:
        conn.execute(
            "UPDATE vehicles SET status = 'out_of_service' WHERE id = ?",
            (vehicle_id,),
        )
        booked_lessons = conn.execute(
            """
            SELECT * FROM lessons
            WHERE vehicle_id = ? AND lesson_date = ? AND status = 'booked'
            ORDER BY start_time, id
            """,
            (vehicle_id, incident_date),
        ).fetchall()

        backup_vehicles = conn.execute(
            """
            SELECT id, label FROM vehicles
            WHERE vehicle_type = ? AND status = 'active' AND id != ?
            ORDER BY id
            """,
            (vehicle["vehicle_type"], vehicle_id),
        ).fetchall()

        reassignments = []
        unmatched = []
        for lesson in booked_lessons:
            chosen_id = None
            for candidate in backup_vehicles:
                if not _has_overlap(
                    conn,
                    "vehicle_id",
                    candidate["id"],
                    incident_date,
                    lesson["start_time"],
                    lesson["end_time"],
                    exclude_lesson_id=lesson["id"],
                ):
                    chosen_id = candidate["id"]
                    break
            if chosen_id is None:
                unmatched.append(
                    {
                        "lesson_id": lesson["id"],
                        "start_time": lesson["start_time"],
                        "end_time": lesson["end_time"],
                    }
                )
            else:
                # D-3: update vehicle_id and keep status 'booked'
                conn.execute(
                    "UPDATE lessons SET vehicle_id = ? WHERE id = ?",
                    (chosen_id, lesson["id"]),
                )
                reassignments.append(
                    {"lesson_id": lesson["id"], "new_vehicle_id": chosen_id}
                )

        if unmatched:
            conn.rollback()
            return {
                "ok": False,
                "status": 409,
                "error": "No free backup vehicle for all affected lessons",
                "unmatched_lessons": unmatched,
            }

        first_lesson_id = reassignments[0]["lesson_id"] if reassignments else None
        first_backup_id = reassignments[0]["new_vehicle_id"] if reassignments else None
        conn.execute(
            """
            INSERT INTO vehicle_incidents (
                vehicle_id, incident_date, incident_time,
                matched_lesson_id, reassigned_to_vehicle_id, notes
            )
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (vehicle_id, incident_date, incident_time, first_lesson_id, first_backup_id, notes),
        )
        log_activity(
            conn,
            actor_id,
            "vehicle_breakdown",
            f"vehicle_id={vehicle_id} date={incident_date} time={incident_time} reassigned={len(reassignments)}",
        )
        conn.commit()
    except Exception:
        conn.rollback()
        raise

    return {
        "ok": True,
        "status": 200,
        "vehicle_id": vehicle_id,
        "reassignments": reassignments,
    }


ALLOWED_STAGE_TRANSITIONS = {
    "enrolled": ("docs_collected",),
    "docs_collected": ("ll_issued",),
    "ll_issued": ("ready_for_test",),
    "ready_for_test": ("passed", "failed"),
    "failed": ("ready_for_test",),
    "passed": (),
}


def advance_rto_stage(conn, actor_id, learner_id, new_stage, ll_number=None, ll_issue_date=None, test_date=None):
    """Advance learner RTO stage following REQ-RTO-01 and D-14 in one transaction."""
    learner = conn.execute("SELECT * FROM learners WHERE id = ?", (learner_id,)).fetchone()
    if learner is None:
        return {"ok": False, "status": 404, "error": "Learner not found"}

    current_stage = learner["stage"]
    allowed = ALLOWED_STAGE_TRANSITIONS.get(current_stage, ())
    if new_stage not in allowed:
        return {
            "ok": False,
            "status": 409,
            "error": f"Invalid stage transition from {current_stage} to {new_stage}",
        }

    try:
        conn.execute(
            """
            UPDATE learners
            SET stage = ?,
                ll_number = COALESCE(?, ll_number),
                ll_issue_date = COALESCE(?, ll_issue_date),
                test_date = COALESCE(?, test_date)
            WHERE id = ?
            """,
            (new_stage, ll_number, ll_issue_date, test_date, learner_id),
        )
        log_activity(
            conn,
            actor_id,
            "rto_stage_change",
            f"learner_id={learner_id} {current_stage}->{new_stage}",
        )
        conn.commit()
    except Exception:
        conn.rollback()
        raise

    updated = dict(conn.execute("SELECT * FROM learners WHERE id = ?", (learner_id,)).fetchone())
    return {"ok": True, "status": 200, "learner": updated}


def ll_test_eligible_date(ll_issue_date_str):
    """Return YYYY-MM-DD equal to ll_issue_date + 30 days."""
    issue = date.fromisoformat(ll_issue_date_str)
    return (issue + timedelta(days=30)).isoformat()


def ll_expiry_date(ll_issue_date_str):
    """Return YYYY-MM-DD equal to ll_issue_date + 180 days."""
    issue = date.fromisoformat(ll_issue_date_str)
    return (issue + timedelta(days=180)).isoformat()


def ll_expiry_status(ll_issue_date_str, today=None):
    """Return expiry date, days remaining, and warning flag (<= 14 days remaining)."""
    current = today if today is not None else date.today()
    if isinstance(current, str):
        current = date.fromisoformat(current)
    expiry = date.fromisoformat(ll_expiry_date(ll_issue_date_str))
    days_remaining = (expiry - current).days
    return {
        "ll_issue_date": ll_issue_date_str,
        "test_eligible_date": ll_test_eligible_date(ll_issue_date_str),
        "expiry_date": expiry.isoformat(),
        "days_remaining": days_remaining,
        "warning": days_remaining <= 14,
    }


def match_and_record_challan(conn, actor_id, vehicle_id, challan_date, challan_time, amount):
    """Match a challan to lessons covering [start_time, end_time) and store the challan."""
    matches = conn.execute(
        """
        SELECT id, learner_id, instructor_id, vehicle_id, lesson_date, start_time, end_time
        FROM lessons
        WHERE vehicle_id = ? AND lesson_date = ?
          AND start_time <= ? AND ? < end_time
          AND status != 'cancelled'
        ORDER BY id
        """,
        (vehicle_id, challan_date, challan_time, challan_time),
    ).fetchall()

    matched_lesson_id = matches[0]["id"] if len(matches) == 1 else None
    if len(matches) == 1:
        match_status = "matched"
        flagged = False
    elif len(matches) == 0:
        match_status = "no match"
        flagged = False
    else:
        match_status = "multiple"
        flagged = True

    try:
        cursor = conn.execute(
            """
            INSERT INTO challans (vehicle_id, challan_date, challan_time, amount, matched_lesson_id)
            VALUES (?, ?, ?, ?, ?)
            """,
            (vehicle_id, challan_date, challan_time, amount, matched_lesson_id),
        )
        challan_id = cursor.lastrowid
        log_activity(
            conn,
            actor_id,
            "record_challan",
            f"challan_id={challan_id} vehicle_id={vehicle_id} {challan_date} {challan_time} status={match_status}",
        )
        conn.commit()
    except Exception:
        conn.rollback()
        raise

    result = {
        "ok": True,
        "status": 200,
        "challan_id": challan_id,
        "match_status": match_status,
        "matched_lesson_id": matched_lesson_id,
        "flagged_for_owner": flagged,
        "matches": [dict(m) for m in matches],
    }
    if len(matches) == 1:
        result["learner_id"] = matches[0]["learner_id"]
        result["instructor_id"] = matches[0]["instructor_id"]
    return result


METHOD_LABELS = {
    "cash": "Cash",
    "card": "Card",
    "upi": "UPI",
    "razorpay": "Razorpay",
}


def compute_bill(school_fee, govt_rto_fee=0.0):
    """Compute GST at config.GST_RATE on school_fee only; govt_rto_fee is never taxed."""
    school_val = round(float(school_fee), 2)
    govt_val = round(float(govt_rto_fee), 2)
    gst_val = round(school_val * config.GST_RATE, 2)
    total_due = round(school_val + gst_val + govt_val, 2)
    return {
        "school_fee": school_val,
        "gst_amount": gst_val,
        "govt_rto_fee": govt_val,
        "total_due": total_due,
    }


def _next_receipt_no(conn, paid_date_str):
    ymd = paid_date_str.replace("-", "")
    prefix = f"FG-{ymd}-"
    row = conn.execute(
        """
        SELECT receipt_no FROM payments
        WHERE receipt_no LIKE ?
        ORDER BY receipt_no DESC
        LIMIT 1
        """,
        (f"{prefix}%",),
    ).fetchone()
    if row is None:
        seq = 1
    else:
        seq = int(row["receipt_no"].split("-")[-1]) + 1
    return f"{prefix}{seq:04d}"


def record_payment(
    conn,
    actor_id,
    learner_id,
    school_fee,
    govt_rto_fee,
    amount_paid,
    method="cash",
    paid_date=None,
):
    """Record a split-fee payment with unique FG-YYYYMMDD-NNNN receipt number atomically."""
    if method == "razorpay" and not config.ONLINE_PAYMENTS_ENABLED:
        return {"ok": False, "status": 409, "error": "Online payments are disabled"}
    if method not in METHOD_LABELS:
        return {"ok": False, "status": 409, "error": "Unsupported payment method"}
    if amount_paid is None or float(amount_paid) <= 0:
        return {"ok": False, "status": 409, "error": "amount_paid must be greater than 0"}

    learner = conn.execute("SELECT id FROM learners WHERE id = ?", (learner_id,)).fetchone()
    if learner is None:
        return {"ok": False, "status": 404, "error": "Learner not found"}

    paid_date_str = paid_date if paid_date is not None else date.today().isoformat()
    bill = compute_bill(school_fee, govt_rto_fee)
    paid_val = round(float(amount_paid), 2)

    try:
        receipt_no = _next_receipt_no(conn, paid_date_str)
        cursor = conn.execute(
            """
            INSERT INTO payments (
                learner_id, receipt_no, school_fee, gst_amount, govt_rto_fee,
                amount_paid, method, recorded_by, paid_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                learner_id,
                receipt_no,
                bill["school_fee"],
                bill["gst_amount"],
                bill["govt_rto_fee"],
                paid_val,
                method,
                actor_id,
                paid_date_str,
            ),
        )
        payment_id = cursor.lastrowid
        log_activity(
            conn,
            actor_id,
            "record_payment",
            f"payment_id={payment_id} receipt_no={receipt_no} learner_id={learner_id} method={method} amount_paid={paid_val}",
        )
        conn.commit()
    except Exception:
        conn.rollback()
        raise

    payment = dict(conn.execute("SELECT * FROM payments WHERE id = ?", (payment_id,)).fetchone())
    payment["method_label"] = METHOD_LABELS.get(payment["method"], payment["method"])
    return {"ok": True, "status": 200, "payment": payment}


def get_learner_payment_history(conn, learner_id):
    """Return a learner's payments with Cash labels plus total due, total paid, and balance."""
    rows = conn.execute(
        "SELECT * FROM payments WHERE learner_id = ? ORDER BY paid_at DESC, id DESC",
        (learner_id,),
    ).fetchall()
    payments = []
    total_due = 0.0
    total_paid = 0.0
    for row in rows:
        item = dict(row)
        item["method_label"] = METHOD_LABELS.get(item["method"], item["method"])
        item["row_total_due"] = round(item["school_fee"] + item["gst_amount"] + item["govt_rto_fee"], 2)
        total_due += item["school_fee"] + item["gst_amount"] + item["govt_rto_fee"]
        total_paid += item["amount_paid"]
        payments.append(item)
    total_due = round(total_due, 2)
    total_paid = round(total_paid, 2)
    return {
        "learner_id": learner_id,
        "payments": payments,
        "total_due": total_due,
        "total_paid": total_paid,
        "balance_due": round(total_due - total_paid, 2),
    }


def calculate_instructor_payout(conn, instructor_id, year_month):
    """Compute payout = completed hours * hourly_rate for YYYY-MM. Missing rate returns 409."""
    instructor = conn.execute(
        "SELECT id, name, hourly_rate FROM users WHERE id = ? AND role = 'instructor'",
        (instructor_id,),
    ).fetchone()
    if instructor is None:
        return {"ok": False, "status": 404, "error": "Instructor not found"}
    if instructor["hourly_rate"] is None:
        return {"ok": False, "status": 409, "error": "Instructor hourly_rate is missing"}

    lessons = conn.execute(
        """
        SELECT start_time, end_time FROM lessons
        WHERE instructor_id = ? AND status = 'completed'
          AND lesson_date LIKE ?
        """,
        (instructor_id, f"{year_month}-%"),
    ).fetchall()
    total_minutes = sum(_to_minutes(row["end_time"]) - _to_minutes(row["start_time"]) for row in lessons)
    hours = round(total_minutes / 60.0, 2)
    payout = round(hours * float(instructor["hourly_rate"]), 2)
    return {
        "ok": True,
        "status": 200,
        "instructor_id": instructor_id,
        "month": year_month,
        "completed_lessons": len(lessons),
        "hours": hours,
        "hourly_rate": float(instructor["hourly_rate"]),
        "payout": payout,
    }


def get_owner_monthly_summary(conn, year_month):
    """Return income per course and completed-lesson cost per car for YYYY-MM."""
    income_rows = conn.execute(
        """
        SELECT c.name AS course_name,
               ROUND(SUM(p.school_fee), 2) AS school_fee,
               ROUND(SUM(p.gst_amount), 2) AS gst_amount,
               ROUND(SUM(p.govt_rto_fee), 2) AS govt_rto_fee,
               ROUND(SUM(p.amount_paid), 2) AS total_paid
        FROM payments p
        JOIN learners l ON l.id = p.learner_id
        JOIN courses c ON c.id = l.course_id
        WHERE p.paid_at LIKE ?
        GROUP BY c.id, c.name
        ORDER BY c.name
        """,
        (f"{year_month}-%",),
    ).fetchall()

    lesson_rows = conn.execute(
        """
        SELECT v.id AS vehicle_id, v.label, les.start_time, les.end_time, u.hourly_rate
        FROM lessons les
        JOIN vehicles v ON v.id = les.vehicle_id
        JOIN users u ON u.id = les.instructor_id
        WHERE v.vehicle_type = 'car' AND les.status = 'completed'
          AND les.lesson_date LIKE ?
        ORDER BY v.id, les.id
        """,
        (f"{year_month}-%",),
    ).fetchall()

    by_car = {}
    for row in lesson_rows:
        vid = row["vehicle_id"]
        if vid not in by_car:
            by_car[vid] = {
                "vehicle_id": vid,
                "label": row["label"],
                "hours": 0.0,
                "cost": 0.0,
                "missing_rate_lessons": 0,
            }
        hours = (_to_minutes(row["end_time"]) - _to_minutes(row["start_time"])) / 60.0
        by_car[vid]["hours"] += hours
        if row["hourly_rate"] is None:
            by_car[vid]["missing_rate_lessons"] += 1
        else:
            by_car[vid]["cost"] += hours * float(row["hourly_rate"])

    cost_per_car = []
    for entry in by_car.values():
        entry["hours"] = round(entry["hours"], 2)
        entry["cost"] = round(entry["cost"], 2)
        cost_per_car.append(entry)

    return {
        "month": year_month,
        "income_per_course": [dict(row) for row in income_rows],
        "cost_per_car": cost_per_car,
    }
