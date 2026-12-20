"""Shared identifiers, password hashing, auth decorators, and SSR form helpers."""
import hmac
import secrets
from datetime import date, datetime
from functools import wraps

from flask import current_app, g, jsonify, render_template, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash

import db


def _today_year_ist():
    import rules

    return int(rules.today_ist()[:4])


def generate_learner_code(conn):
    """Generate a unique 4-digit numeric string learner_code."""
    for _ in range(200):
        code = f"{secrets.randbelow(9000) + 1000:04d}"
        exists = conn.execute(
            "SELECT 1 FROM learners WHERE learner_code = ?",
            (code,),
        ).fetchone()
        if exists is None:
            return code
    for num in range(1000, 10000):
        code = f"{num:04d}"
        exists = conn.execute(
            "SELECT 1 FROM learners WHERE learner_code = ?",
            (code,),
        ).fetchone()
        if exists is None:
            return code
    raise RuntimeError("No available 4-digit learner_code values remain")


def generate_access_code():
    """Generate a 6-digit numeric string access_code using secrets."""
    return f"{secrets.randbelow(1000000):06d}"


def generate_application_no(conn, year=None):
    """Generate a unique application number like APP-2026-0001."""
    target_year = int(year) if year is not None else _today_year_ist()
    prefix = f"APP-{target_year}-"
    rows = conn.execute(
        "SELECT application_no FROM learners WHERE application_no LIKE ?",
        (f"{prefix}%",),
    ).fetchall()
    max_seq = 0
    for r in rows:
        tail = str(r["application_no"])[len(prefix):]
        if tail.isdigit():
            max_seq = max(max_seq, int(tail))
    return f"{prefix}{max_seq + 1:04d}"


def hash_password(password):
    """Hash a plaintext password using Werkzeug PBKDF2."""
    return generate_password_hash(password)


def verify_password(password_hash, password):
    """Verify a plaintext password against its stored hash."""
    return check_password_hash(password_hash, password)


def get_conn(app_obj=None):
    target_app = app_obj or current_app
    return db.get_db(target_app.config["DB_PATH"])


def get_clock(app_obj=None):
    target_app = app_obj or current_app
    fixed_iso = target_app.config.get("DEMO_CLOCK_ISO")
    if fixed_iso:
        fixed_dt = datetime.fromisoformat(fixed_iso)
        return lambda: fixed_dt
    return target_app.config.get("CLOCK")


def wants_json():
    return request.is_json or request.accept_mimetypes.best == "application/json"


def get_payload():
    """Return (payload, None) for form or JSON object bodies, or (None, 400 JSON response) on invalid JSON."""
    if request.is_json:
        parsed = request.get_json(silent=True)
        if not isinstance(parsed, dict):
            return None, (jsonify({"ok": False, "status": 400, "error": "Invalid JSON object payload"}), 400)
        return parsed, None
    return request.form, None


def get_csrf_token():
    """Return the per-session CSRF token, creating one if absent."""
    tok = session.get("_csrf_token")
    if not tok:
        tok = secrets.token_hex(32)
        session["_csrf_token"] = tok
    return tok


def validate_csrf_token(submitted):
    """Verify submitted CSRF token against session token in constant time."""
    expected = session.get("_csrf_token")
    if not expected or not submitted:
        return False
    return hmac.compare_digest(str(expected), str(submitted))


def form_dict(data):
    """Convert MultiDict/dict into a flat string dict for template re-rendering (never echoing passwords)."""
    if data is None:
        return {}
    raw = data.to_dict(flat=True) if hasattr(data, "to_dict") else dict(data.items())
    return {
        k: ("" if v is None else str(v))
        for k, v in raw.items()
        if k not in ("password", "csrf_token")
    }


def safe_int(data, key, label=None):
    """Parse an integer field cleanly, raising ValueError with a user-facing message."""
    raw = str(data.get(key, "") or "").strip()
    try:
        return int(raw)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"Invalid {label or key}") from exc


def safe_query_date(raw_value, fallback):
    """Return a validated YYYY-MM-DD query date string or fallback."""
    clean = (raw_value or "").strip()
    if not clean:
        return fallback
    try:
        date.fromisoformat(clean)
        return clean
    except ValueError:
        return fallback


def safe_query_month(raw_value, fallback):
    """Return a validated YYYY-MM query month string or fallback."""
    clean = (raw_value or "").strip()
    if len(clean) == 7 and clean[4] == "-":
        try:
            date.fromisoformat(f"{clean}-01")
            return clean
        except ValueError:
            pass
    return fallback


def infer_error_field(message):
    """Best-effort mapping from a validation error message to the offending field name."""
    msg = (message or "").lower()
    if "ll number" in msg:
        return "ll_number"
    if "issue date" in msg:
        return "ll_issue_date"
    if "test date" in msg:
        return "test_date"
    if "phone" in msg:
        return "phone"
    if "password" in msg:
        return "password"
    if "gender" in msg:
        return "gender"
    if "signature" in msg:
        return "signature_data"
    if "consent" in msg:
        return "consent_accepted"
    if "id proof" in msg:
        return "id_proof"
    if "address proof" in msg:
        return "address_proof"
    if "photo" in msg:
        return "photo"
    if "documents must be verified" in msg:
        return "docs_verified"
    if "hourly rate" in msg:
        return "hourly_rate"
    if "extra" in msg and ("fee" in msg or "rate" in msg):
        return "extra_rupees"
    if "course fee" in msg:
        return "fee_rupees"
    if "course" in msg:
        return "course_id"
    if "source" in msg:
        return "source"
    if "interest" in msg:
        return "interest"
    if "rating" in msg or "skill" in msg:
        return "ratings" if ("rating" in msg or "unknown skill" in msg) else "skill_notes"
    if "stage" in msg:
        return "stage"
    if "school fee" in msg or "school_fee" in msg:
        return "school_fee"
    if "rto fee" in msg or "govt_rto_fee" in msg:
        return "govt_rto_fee"
    if "amount" in msg or "paise" in msg or "fee" in msg:
        return "amount_paid"
    if "instructor" in msg:
        return "instructor_id"
    if "reason" in msg:
        return "reason"
    if "vehicle" in msg or "backup" in msg or "maintenance" in msg:
        return "vehicle_id"
    if "06:00 to 20:00" in msg or "07:00 to 16:30" in msg or "blocked" in msg or "booked" in msg or "start_time" in msg or "end_time" in msg:
        return "start_time"
    if "incident time" in msg:
        return "incident_time"
    if "incident date" in msg:
        return "incident_date"
    if "insurance expiry" in msg:
        return "insurance_expiry"
    if "next service" in msg:
        return "next_service_date"
    if "challan time" in msg:
        return "challan_time"
    if "challan date" in msg:
        return "challan_date"
    if "shift" in msg:
        return "shift"
    if "file" in msg or "pdf" in msg:
        return "file"
    if "date" in msg or "time" in msg:
        return "date"
    if "role" in msg:
        return "role"
    if "name" in msg:
        return "name"
    return None


def render_form_error(
    template,
    form_data,
    error_message,
    error_field=None,
    status=400,
    has_files=False,
    active_form=None,
    **context,
):
    """Re-render a template with HTTP 400, sticky form values, inline field error, and file notice (D-62)."""
    fdata = form_dict(form_data)
    eff_field = error_field or infer_error_field(error_message)
    ferrs = {eff_field: error_message} if eff_field else {}
    file_notice = "Please reattach your files." if has_files else None
    return (
        render_template(
            template,
            error=error_message,
            form_data=fdata,
            field_errors=ferrs,
            file_notice=file_notice,
            active_form=active_form,
            **context,
        ),
        status,
    )


def role_required(*allowed_roles):
    """Require a logged-in user whose role in the database matches allowed_roles."""

    def decorator(view_func):
        @wraps(view_func)
        def wrapped(*args, **kwargs):
            user_id = session.get("user_id")
            if not user_id:
                if request.is_json:
                    return jsonify({"error": "Authentication required"}), 401
                return render_template("error.html", code=401, message="Please log in to continue."), 401

            conn = get_conn()
            try:
                user = conn.execute(
                    "SELECT id, name, phone, role, gender, hourly_rate, approval_status FROM users WHERE id = ?",
                    (user_id,),
                ).fetchone()
                inst_inactive = False
                if user is not None and user["role"] == "instructor":
                    has_inst = conn.execute(
                        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'instructors'"
                    ).fetchone()
                    if has_inst is not None:
                        inst_row = conn.execute(
                            "SELECT status FROM instructors WHERE user_id = ?",
                            (user_id,),
                        ).fetchone()
                        inst_inactive = inst_row is not None and inst_row["status"] != "active"
            finally:
                conn.close()

            if user is None:
                session.clear()
                if request.is_json:
                    return jsonify({"error": "Authentication required"}), 401
                return render_template("error.html", code=401, message="Please log in to continue."), 401

            if user["approval_status"] != "approved" or inst_inactive:
                session.clear()
                if request.is_json:
                    return jsonify({"error": "Account is not active or approved"}), 403
                return render_template("error.html", code=403, message="Your account is not active or approved."), 403

            if allowed_roles and user["role"] not in allowed_roles:
                if request.is_json:
                    return jsonify({"error": "Forbidden"}), 403
                return render_template("error.html", code=403, message="You do not have permission to view this page."), 403

            g.current_user = dict(user)
            return view_func(*args, **kwargs)

        return wrapped

    return decorator


def login_required(view_func):
    """Require any authenticated user regardless of role."""
    return role_required()(view_func)


require_role = role_required


def get_nav_links(role, demo_clock_enabled=False):
    """Return role-filtered navigation items using Blueprint endpoints (REQ-NAV-01, D-34, D-36)."""
    if role == "learner":
        return [
            {"label": "Timeline", "url": url_for("learner.timeline_page")},
            {"label": "My Lessons", "url": url_for("learner.my_lessons_page")},
            {"label": "Progress", "url": url_for("learner.progress_page")},
            {"label": "My Payments", "url": url_for("learner.my_payments_page")},
            {"label": "My RTO", "url": url_for("learner.my_rto_page")},
            {"label": "Documents", "url": url_for("learner.my_documents_page")},
        ]

    links = [{"label": "Dashboard", "url": url_for("auth.dashboard")}]
    if role == "owner":
        links.extend(
            [
                {"label": "Owner", "url": url_for("owner.owner_home")},
                {"label": "Reports", "url": url_for("owner.owner_reports_page")},
                {"label": "Staff", "url": url_for("owner.staff_page")},
                {"label": "Courses", "url": url_for("owner.courses_page")},
                {"label": "Vehicles", "url": url_for("owner.vehicles_page")},
                {"label": "Bookings", "url": url_for("staff.bookings_page")},
                {"label": "Enquiries", "url": url_for("staff.enquiries_page")},
                {"label": "Enrolment", "url": url_for("staff.enrol_page")},
                {"label": "Progress", "url": url_for("learner.progress_page")},
                {"label": "Payments", "url": url_for("staff.record_payment_route")},
                {"label": "Reminders", "url": url_for("staff.reminders_page")},
                {"label": "RTO", "url": url_for("staff.rto_page")},
                {"label": "Activity Logs", "url": url_for("owner.activity_logs_page")},
                {"label": "Backups", "url": url_for("owner.backups_page")},
            ]
        )
        if demo_clock_enabled:
            links.append({"label": "Demo Clock", "url": url_for("staff.demo_clock_page")})
    elif role == "office_staff":
        links.extend(
            [
                {"label": "Registrations", "url": url_for("staff.registrations_page")},
                {"label": "Assessments", "url": url_for("instructor.assessments_page")},
                {"label": "Bookings", "url": url_for("staff.bookings_page")},
                {"label": "Calendar", "url": url_for("instructor.calendar_page")},
                {"label": "Shifts", "url": url_for("instructor.shifts_page")},
                {"label": "Enquiries", "url": url_for("staff.enquiries_page")},
                {"label": "Enrolment", "url": url_for("staff.enrol_page")},
                {"label": "Progress", "url": url_for("learner.progress_page")},
                {"label": "Payments", "url": url_for("staff.record_payment_route")},
                {"label": "Vehicles", "url": url_for("owner.vehicles_page")},
                {"label": "Reminders", "url": url_for("staff.reminders_page")},
                {"label": "RTO", "url": url_for("staff.rto_page")},
            ]
        )
        if demo_clock_enabled:
            links.append({"label": "Demo Clock", "url": url_for("staff.demo_clock_page")})
    elif role == "instructor":
        links.extend(
            [
                {"label": "Calendar", "url": url_for("instructor.calendar_page")},
                {"label": "Shifts", "url": url_for("instructor.shifts_page")},
                {"label": "Timeline", "url": url_for("learner.timeline_page")},
                {"label": "Progress", "url": url_for("learner.progress_page")},
            ]
        )
    elif role == "parent":
        links.extend(
            [
                {"label": "Track Progress", "url": url_for("parent.track_progress")},
                {"label": "Timeline", "url": url_for("learner.timeline_page")},
                {"label": "Lessons", "url": url_for("learner.my_lessons_page")},
                {"label": "Progress", "url": url_for("learner.progress_page")},
                {"label": "Payments", "url": url_for("learner.my_payments_page")},
                {"label": "RTO", "url": url_for("learner.my_rto_page")},
            ]
        )
    return links
