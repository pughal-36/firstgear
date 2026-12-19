from datetime import datetime
from functools import wraps
from pathlib import Path

from flask import (
    Flask,
    flash,
    g,
    jsonify,
    redirect,
    render_template,
    request,
    send_file,
    session,
    url_for,
)
from werkzeug.security import check_password_hash

import config
import db
import rules


def _get_conn(app):
    return db.get_db(app.config["DB_PATH"])


def _wants_json():
    if request.is_json or request.args.get("format") == "json":
        return True
    accept = request.headers.get("Accept", "")
    return "application/json" in accept and "text/html" not in accept


def _get_clock(app):
    """Return active clock callable: test override, demo clock, or None (real IST)."""
    if app.config.get("CLOCK") is not None:
        return app.config["CLOCK"]
    iso = app.config.get("DEMO_CLOCK_ISO")
    if iso:
        fixed_dt = datetime.fromisoformat(iso)
        return lambda: fixed_dt
    return None


def _form_dict(data):
    """Convert submitted form/JSON payload into a plain dict with string values."""
    if data is None:
        return {}
    return {k: ("" if v is None else str(v)) for k, v in data.items()}


def _safe_int(data, key, label=None):
    """Parse a required integer field cleanly, raising ValueError (HTTP 400) if missing/bad."""
    raw = data.get(key) if data is not None else None
    if raw is None or isinstance(raw, bool):
        raise ValueError(f"Invalid {label or key}")
    if isinstance(raw, float) or (isinstance(raw, str) and (not raw.strip() or "." in raw)):
        raise ValueError(f"Invalid {label or key}")
    try:
        return int(raw)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"Invalid {label or key}") from exc


def _infer_error_field(message):
    """Best-effort mapping from a validation error message to the offending field name."""
    msg = (message or "").lower()
    if "ll number" in msg or "issue date" in msg:
        return "ll_number"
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
    if "course" in msg:
        return "course_id"
    if "source" in msg:
        return "source"
    if "interest" in msg:
        return "interest"
    if "rating" in msg or "skill" in msg:
        return "skill_notes"
    if "stage" in msg:
        return "stage"
    if "amount" in msg or "paise" in msg or "fee" in msg:
        return "amount_paid"
    if "instructor" in msg:
        return "instructor_id"
    if "vehicle" in msg or "backup" in msg:
        return "vehicle_id"
    if "06:00 to 20:00" in msg or "shift" in msg or "blocked" in msg or "booked" in msg or "start_time" in msg or "end_time" in msg:
        return "start_time"
    if "file" in msg or "pdf" in msg:
        return "file"
    if "date" in msg or "time" in msg:
        return "date"
    if "role" in msg:
        return "role"
    if "name" in msg:
        return "name"
    return None


def _render_form_error(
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
    fdata = _form_dict(form_data)
    eff_field = error_field or _infer_error_field(error_message)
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


def _get_nav_links(role, demo_clock_enabled=False):
    """Return role-filtered navigation items (REQ-NAV-01, D-34, D-36)."""
    if role == "learner":
        return [
            {"label": "Timeline", "url": "/timeline"},
            {"label": "My Lessons", "url": "/my/lessons"},
            {"label": "Progress", "url": "/progress"},
            {"label": "My Payments", "url": "/my/payments"},
            {"label": "My RTO", "url": "/my/rto"},
            {"label": "Documents", "url": "/my/documents"},
        ]

    links = [{"label": "Dashboard", "url": "/dashboard"}]
    if role == "owner":
        links.extend(
            [
                {"label": "Owner", "url": "/owner"},
                {"label": "Reports", "url": "/owner/reports"},
                {"label": "Staff", "url": "/staff"},
                {"label": "Vehicles", "url": "/vehicles"},
                {"label": "Bookings", "url": "/bookings"},
                {"label": "Enquiries", "url": "/enquiries"},
                {"label": "Enrolment", "url": "/enrol"},
                {"label": "Progress", "url": "/progress"},
                {"label": "Payments", "url": "/payments"},
                {"label": "Reminders", "url": "/reminders"},
                {"label": "RTO", "url": "/rto"},
                {"label": "Backups", "url": "/backups"},
            ]
        )
        if demo_clock_enabled:
            links.append({"label": "Demo Clock", "url": "/demo-clock"})
    elif role == "office_staff":
        links.extend(
            [
                {"label": "Registrations", "url": "/registrations"},
                {"label": "Assessments", "url": "/assessments"},
                {"label": "Bookings", "url": "/bookings"},
                {"label": "Calendar", "url": "/calendar"},
                {"label": "Enquiries", "url": "/enquiries"},
                {"label": "Enrolment", "url": "/enrol"},
                {"label": "Progress", "url": "/progress"},
                {"label": "Payments", "url": "/payments"},
                {"label": "Vehicles", "url": "/vehicles"},
                {"label": "Reminders", "url": "/reminders"},
                {"label": "RTO", "url": "/rto"},
            ]
        )
        if demo_clock_enabled:
            links.append({"label": "Demo Clock", "url": "/demo-clock"})
    elif role == "instructor":
        links.extend(
            [
                {"label": "Calendar", "url": "/calendar"},
                {"label": "Timeline", "url": "/timeline"},
                {"label": "Progress", "url": "/progress"},
            ]
        )
    elif role == "parent":
        links.extend(
            [
                {"label": "Timeline", "url": "/timeline"},
                {"label": "Lessons", "url": "/my/lessons"},
                {"label": "Progress", "url": "/progress"},
                {"label": "Payments", "url": "/my/payments"},
                {"label": "RTO", "url": "/my/rto"},
            ]
        )
    return links


def require_role(*allowed_roles):
    """Require a logged-in user whose role in the database matches allowed_roles."""

    def decorator(view_func):
        @wraps(view_func)
        def wrapped(*args, **kwargs):
            user_id = session.get("user_id")
            if not user_id:
                if request.is_json:
                    return jsonify({"error": "Authentication required"}), 401
                return render_template("error.html", code=401, message="Please log in to continue."), 401

            conn = _get_conn(wrapped_app_ref())
            try:
                user = conn.execute(
                    "SELECT id, name, phone, role, gender, hourly_rate FROM users WHERE id = ?",
                    (user_id,),
                ).fetchone()
            finally:
                conn.close()

            if user is None:
                session.clear()
                if request.is_json:
                    return jsonify({"error": "Authentication required"}), 401
                return render_template("error.html", code=401, message="Please log in to continue."), 401

            if allowed_roles and user["role"] not in allowed_roles:
                if request.is_json:
                    return jsonify({"error": "Forbidden"}), 403
                return render_template("error.html", code=403, message="You do not have permission to view this page."), 403

            g.current_user = dict(user)
            return view_func(*args, **kwargs)

        return wrapped

    return decorator


def wrapped_app_ref():
    from flask import current_app

    return current_app


def create_app(db_path=None, testing=False, demo_logins_enabled=None, backups_dir=None, uploads_dir=None, clock=None):
    app = Flask(__name__)
    app.config["SECRET_KEY"] = config.SECRET_KEY
    app.config["ONLINE_PAYMENTS_ENABLED"] = config.ONLINE_PAYMENTS_ENABLED
    app.config["GST_RATE"] = config.GST_RATE
    app.config["DEMO_LOGINS_ENABLED"] = (
        config.DEMO_LOGINS_ENABLED if demo_logins_enabled is None else bool(demo_logins_enabled)
    )
    app.config["DEMO_ACCOUNTS"] = dict(config.DEMO_ACCOUNTS)
    app.config["DB_PATH"] = db_path if db_path is not None else db.DATABASE
    app.config["BACKUPS_DIR"] = backups_dir if backups_dir is not None else config.BACKUPS_DIR
    app.config["UPLOADS_DIR"] = uploads_dir if uploads_dir is not None else config.UPLOADS_DIR
    app.config["CLOCK"] = clock
    app.config["DEMO_CLOCK_ISO"] = None
    app.config["MAX_CONTENT_LENGTH"] = config.MAX_UPLOAD_BYTES
    app.config["TESTING"] = testing
    app.jinja_env.filters["rupees"] = rules.rupees
    app.jinja_env.globals["rupees"] = rules.rupees

    @app.context_processor
    def inject_nav():
        base = {
            "demo_clock_iso": app.config.get("DEMO_CLOCK_ISO"),
            "form_data": {},
            "field_errors": {},
            "error": None,
            "file_notice": None,
            "active_form": None,
        }
        user = g.get("current_user")
        if not user:
            base["nav_links"] = []
            return base
        base["nav_links"] = _get_nav_links(user["role"], demo_clock_enabled=app.config["DEMO_LOGINS_ENABLED"])
        return base

    @app.route("/health")
    def health():
        return jsonify({"status": "ok"}), 200

    @app.route("/")
    def index():
        if session.get("user_id"):
            return redirect(url_for("dashboard"))
        return redirect(url_for("login"))

    @app.route("/login", methods=["GET", "POST"])
    def login():
        if request.method == "GET":
            return (
                render_template(
                    "login.html",
                    error=None,
                    demo_logins_enabled=app.config["DEMO_LOGINS_ENABLED"],
                    demo_roles=list(app.config["DEMO_ACCOUNTS"].keys()),
                ),
                200,
            )

        payload = request.get_json(silent=True) if request.is_json else request.form
        phone = (payload.get("phone") or "").strip()
        password = payload.get("password") or ""

        conn = _get_conn(app)
        try:
            user = conn.execute(
                "SELECT id, name, phone, password_hash, role, approval_status FROM users WHERE phone = ?",
                (phone,),
            ).fetchone()
        finally:
            conn.close()

        if user is None or not check_password_hash(user["password_hash"], password):
            if request.is_json:
                return jsonify({"error": "Invalid phone or password"}), 401
            return _render_form_error(
                "login.html",
                {"phone": phone},
                "Invalid phone or password.",
                error_field="phone",
                status=401,
                demo_logins_enabled=app.config["DEMO_LOGINS_ENABLED"],
                demo_roles=list(app.config["DEMO_ACCOUNTS"].keys()),
            )

        if user["approval_status"] != "approved":
            msg = (
                "Your account is pending office staff approval."
                if user["approval_status"] == "pending"
                else "Your registration was rejected by office staff."
            )
            if request.is_json:
                return jsonify({"error": msg}), 403
            return _render_form_error(
                "login.html",
                {"phone": phone},
                msg,
                error_field="phone",
                status=403,
                demo_logins_enabled=app.config["DEMO_LOGINS_ENABLED"],
                demo_roles=list(app.config["DEMO_ACCOUNTS"].keys()),
            )

        session.clear()
        session["user_id"] = user["id"]
        if request.is_json:
            return jsonify({"user_id": user["id"], "role": user["role"]}), 200
        if user["role"] == "learner":
            return redirect(url_for("timeline_page"))
        return redirect(url_for("dashboard"))

    @app.route("/register", methods=["GET", "POST"])
    def register_page():
        conn = _get_conn(app)
        try:
            courses = [dict(r) for r in conn.execute("SELECT * FROM courses ORDER BY id").fetchall()]
            if request.method == "GET":
                return render_template("register.html", error=None, courses=courses), 200

            data = request.get_json(silent=True) if request.is_json else request.form
            role = (data.get("role") or "").strip()
            doc_labels = {"id_proof": "ID proof", "address_proof": "address proof", "photo": "photo"}
            uploaded_docs = {}
            for field, label in doc_labels.items():
                fobj = request.files.get(field)
                if fobj and fobj.filename:
                    raw_bytes = fobj.read()
                    safe_name, _ = rules._safe_filename(fobj.filename)
                    if safe_name is None:
                        err = f"{label} must be PDF, JPG, or PNG."
                        if _wants_json():
                            return jsonify({"ok": False, "error": err}), 400
                        return _render_form_error("register.html", data, err, error_field=field, status=400, has_files=True, courses=courses)
                    if len(raw_bytes) > config.MAX_UPLOAD_BYTES:
                        err = f"{label} exceeds 5 MB limit."
                        if _wants_json():
                            return jsonify({"ok": False, "error": err}), 400
                        return _render_form_error("register.html", data, err, error_field=field, status=400, has_files=True, courses=courses)
                    uploaded_docs[field] = (label, fobj.filename, raw_bytes)

            def _truthy(val):
                return str(val or "").strip().lower() in ("1", "true", "yes", "on")

            res = rules.register_applicant(
                conn,
                name=data.get("name"),
                phone=data.get("phone"),
                password=data.get("password"),
                role=role,
                gender=data.get("gender"),
                course_id=data.get("course_id") or None,
                pickup_address=data.get("pickup_address"),
                guardian_name=data.get("guardian_name"),
                guardian_phone=data.get("guardian_phone"),
                preferred_vehicle_type=data.get("preferred_vehicle_type"),
                preferred_time_window=data.get("preferred_time_window"),
                prefer_female_instructor=_truthy(data.get("prefer_female_instructor")),
                has_existing_ll=_truthy(data.get("has_existing_ll")),
                ll_number=data.get("ll_number"),
                ll_issue_date=data.get("ll_issue_date"),
                consent_accepted=_truthy(data.get("consent_accepted")),
                uploaded_docs=uploaded_docs,
                signature_data=data.get("signature_data"),
                uploads_dir=app.config["UPLOADS_DIR"],
                clock=_get_clock(app),
            )
            if not res["ok"]:
                if _wants_json():
                    return jsonify(res), res["status"]
                return _render_form_error("register.html", data, res["error"], status=400, has_files=True, courses=courses)
        finally:
            conn.close()

        if _wants_json():
            return jsonify(res), res["status"]
        flash("Registration submitted. Please wait for office staff approval before logging in.", "info")
        return redirect(url_for("login"))

    def _registrations_context(conn):
        pending_rows = conn.execute(
            """
            SELECT u.id, u.name, u.phone, u.role, u.approval_status,
                   l.id AS learner_id, c.name AS course_name,
                   l.pickup_address, l.guardian_name, l.guardian_phone,
                   l.preferred_vehicle_type, l.preferred_time_window,
                   l.prefer_female_instructor, l.has_existing_ll,
                   l.ll_number, l.ll_issue_date, l.signature_path,
                   l.docs_verified, l.ll_verified, l.assigned_instructor_id
            FROM users u
            LEFT JOIN learners l ON l.user_id = u.id
            LEFT JOIN courses c ON c.id = l.course_id
            WHERE u.approval_status = 'pending'
            ORDER BY u.id DESC
            """
        ).fetchall()
        pending = []
        for r in pending_rows:
            item = dict(r)
            if item["learner_id"]:
                item["documents"] = [
                    dict(d)
                    for d in conn.execute(
                        "SELECT id, doc_type, file_path FROM learner_documents WHERE learner_id = ? ORDER BY id",
                        (item["learner_id"],),
                    ).fetchall()
                ]
            else:
                item["documents"] = []
            pending.append(item)

        reviewed = [
            dict(r)
            for r in conn.execute(
                """
                SELECT u.id, u.name, u.phone, u.role, u.approval_status,
                       l.id AS learner_id, l.docs_verified, l.ll_verified,
                       l.assigned_instructor_id, iu.name AS assigned_instructor_name
                FROM users u
                LEFT JOIN learners l ON l.user_id = u.id
                LEFT JOIN users iu ON iu.id = l.assigned_instructor_id
                WHERE u.role IN ('learner', 'parent') AND u.approval_status != 'pending'
                ORDER BY u.id DESC
                LIMIT 30
                """
            ).fetchall()
        ]
        return {
            "user": g.current_user,
            "pending": pending,
            "reviewed": reviewed,
            "instructors": rules.list_available_instructors(conn),
        }

    @app.route("/registrations")
    @require_role("office_staff")
    def registrations_page():
        conn = _get_conn(app)
        try:
            ctx = _registrations_context(conn)
        finally:
            conn.close()
        return render_template("registrations.html", **ctx), 200

    @app.route("/registrations/<int:user_id>/review", methods=["POST"])
    @require_role("office_staff")
    def review_registration_route(user_id):
        data = request.get_json(silent=True) if request.is_json else request.form

        def _truthy(val):
            return str(val or "").strip().lower() in ("1", "true", "yes", "on")

        conn = _get_conn(app)
        try:
            try:
                inst_raw = data.get("assigned_instructor_id")
                assigned_instructor_id = _safe_int(data, "assigned_instructor_id", "instructor") if inst_raw else None
            except ValueError as exc:
                res = {"ok": False, "status": 400, "error": str(exc)}
            else:
                res = rules.review_registration(
                    conn,
                    g.current_user["id"],
                    user_id,
                    data.get("decision"),
                    docs_verified=_truthy(data.get("docs_verified")),
                    ll_verified=_truthy(data.get("ll_verified")),
                    assigned_instructor_id=assigned_instructor_id,
                    clock=_get_clock(app),
                )
            if not res["ok"]:
                if _wants_json():
                    return jsonify(res), res["status"]
                err_field = "assigned_instructor_id" if "instructor" in res["error"].lower() else None
                return _render_form_error(
                    "registrations.html",
                    data,
                    res["error"],
                    error_field=err_field,
                    status=400,
                    active_form=f"review_{user_id}",
                    **_registrations_context(conn),
                )
        finally:
            conn.close()
        if _wants_json():
            return jsonify(res), res["status"]
        flash(f"Registration {data.get('decision')}.", "success")
        return redirect(url_for("registrations_page"))

    @app.route("/learners/<int:learner_id>/assign-instructor", methods=["POST"])
    @require_role("office_staff", "owner")
    def assign_instructor_route(learner_id):
        data = request.get_json(silent=True) if request.is_json else request.form
        conn = _get_conn(app)
        try:
            try:
                instructor_id = _safe_int(data, "instructor_id", "instructor")
            except ValueError as exc:
                res = {"ok": False, "status": 400, "error": str(exc)}
            else:
                res = rules.assign_learner_instructor(
                    conn,
                    actor_id=g.current_user["id"],
                    learner_id=learner_id,
                    instructor_id=instructor_id,
                    clock=_get_clock(app),
                )
            if not res["ok"]:
                if _wants_json():
                    return jsonify(res), res["status"]
                if g.current_user["role"] == "office_staff":
                    return _render_form_error(
                        "registrations.html",
                        data,
                        res["error"],
                        error_field="instructor_id",
                        status=400,
                        active_form=f"assign_{learner_id}",
                        **_registrations_context(conn),
                    )
                return _render_form_error(
                    "enrol.html",
                    data,
                    res["error"],
                    error_field="instructor_id",
                    status=400,
                    **_enrol_context(conn),
                )
        finally:
            conn.close()
        if _wants_json():
            return jsonify(res), res["status"]
        flash("Instructor assigned.", "success")
        return redirect(url_for("registrations_page" if g.current_user["role"] == "office_staff" else "enrol_page"))

    @app.route("/demo-login/<role>", methods=["POST"])
    def demo_login(role):
        if not app.config["DEMO_LOGINS_ENABLED"]:
            return render_template("error.html", code=404, message="Demo logins are disabled."), 404
        phone = app.config["DEMO_ACCOUNTS"].get(role)
        if not phone:
            return render_template("error.html", code=404, message="Unknown demo role."), 404

        conn = _get_conn(app)
        try:
            user = conn.execute(
                "SELECT id, role FROM users WHERE phone = ? AND role = ?",
                (phone, role),
            ).fetchone()
            if user is None:
                return render_template("error.html", code=404, message="Demo account not found."), 404
            rules.log_activity(conn, user["id"], "demo_login", f"role={role}", clock=_get_clock(app))
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

        session.clear()
        session["user_id"] = user["id"]
        return redirect(url_for("dashboard"))

    @app.route("/logout", methods=["POST"])
    def logout():
        session.clear()
        return redirect(url_for("login"))

    @app.route("/dashboard")
    @require_role()
    def dashboard():
        if g.current_user["role"] == "learner":
            return render_template("error.html", code=404, message="Learner dashboard removed."), 404
        session_card = None
        if g.current_user["role"] == "instructor":
            conn = _get_conn(app)
            try:
                session_card = rules.get_instructor_session_card(
                    conn, g.current_user["id"], clock=_get_clock(app)
                )
            finally:
                conn.close()
        return render_template("dashboard.html", user=g.current_user, session_card=session_card), 200

    def _demo_clock_context():
        now_val = rules.now_ist(_get_clock(app))
        return {
            "user": g.current_user,
            "demo_clock": app.config["DEMO_CLOCK_ISO"],
            "current_date": now_val.strftime("%Y-%m-%d"),
            "current_time": now_val.strftime("%H:%M"),
        }

    @app.route("/demo-clock", methods=["GET", "POST"])
    @require_role("owner", "office_staff")
    def demo_clock_page():
        if not app.config["DEMO_LOGINS_ENABLED"]:
            return render_template("error.html", code=404, message="Demo clock is disabled."), 404
        if request.method == "POST":
            data = request.get_json(silent=True) if request.is_json else request.form
            d_str = (data.get("date") or "").strip()
            t_str = (data.get("time") or "").strip()
            try:
                dt = datetime.strptime(f"{d_str} {t_str}", "%Y-%m-%d %H:%M").replace(tzinfo=rules.IST)
            except ValueError:
                if _wants_json():
                    return jsonify({"ok": False, "error": "Invalid date or time"}), 409
                return _render_form_error(
                    "demo_clock.html",
                    data,
                    "Invalid date or time.",
                    error_field="date",
                    status=400,
                    **_demo_clock_context(),
                )
            app.config["DEMO_CLOCK_ISO"] = dt.isoformat()
            conn = _get_conn(app)
            try:
                rules.log_activity(conn, g.current_user["id"], "set_demo_clock", f"clock={app.config['DEMO_CLOCK_ISO']}", clock=_get_clock(app))
                conn.commit()
            finally:
                conn.close()
            if _wants_json():
                return jsonify({"ok": True, "demo_clock": app.config["DEMO_CLOCK_ISO"]}), 200
            flash(f"Demo clock set to {app.config['DEMO_CLOCK_ISO']}.", "info")
            return redirect(url_for("demo_clock_page"))

        return render_template("demo_clock.html", **_demo_clock_context()), 200

    @app.route("/demo-clock/reset", methods=["POST"])
    @require_role("owner", "office_staff")
    def demo_clock_reset():
        if not app.config["DEMO_LOGINS_ENABLED"]:
            return render_template("error.html", code=404, message="Demo clock is disabled."), 404
        app.config["DEMO_CLOCK_ISO"] = None
        conn = _get_conn(app)
        try:
            rules.log_activity(conn, g.current_user["id"], "reset_demo_clock", "clock=real", clock=_get_clock(app))
            conn.commit()
        finally:
            conn.close()
        if _wants_json():
            return jsonify({"ok": True, "demo_clock": None}), 200
        flash("Demo clock reset to real Asia/Kolkata time.", "success")
        return redirect(url_for("demo_clock_page"))

    @app.route("/owner")
    @require_role("owner")
    def owner_home():
        period = request.args.get("period", "month")
        month = request.args.get("month") or rules.today_ist(_get_clock(app))[:7]
        ref_date = rules.today_ist(_get_clock(app))
        conn = _get_conn(app)
        try:
            summary = rules.get_owner_dashboard_metrics(conn, period=period, ref_date=ref_date, year_month=month if period == "month" else None)
            payouts = rules.get_all_instructor_payouts(conn, month)
        finally:
            conn.close()
        if request.args.get("format") == "json":
            return jsonify(summary), 200
        return render_template("owner.html", user=g.current_user, summary=summary, payouts=payouts), 200

    @app.route("/owner/reports")
    @require_role("owner")
    def owner_reports_page():
        period = request.args.get("period", "month")
        month = request.args.get("month") or rules.today_ist(_get_clock(app))[:7]
        ref_date = rules.today_ist(_get_clock(app))
        conn = _get_conn(app)
        try:
            summary = rules.get_owner_dashboard_metrics(conn, period=period, ref_date=ref_date, year_month=month if period == "month" else None)
            payouts = rules.get_all_instructor_payouts(conn, month)
        finally:
            conn.close()
        return render_template("owner_reports.html", user=g.current_user, summary=summary, payouts=payouts), 200

    @app.route("/instructors")
    @require_role("owner", "office_staff", "learner")
    def instructors_list():
        female_only = request.args.get("female_only") in ("1", "true", "yes")
        conn = _get_conn(app)
        try:
            instructors = rules.list_available_instructors(conn, female_only=female_only)
        finally:
            conn.close()
        return jsonify({"instructors": instructors}), 200

    @app.route("/lessons", methods=["POST"])
    @require_role("owner", "office_staff", "learner")
    def create_lesson():
        data = request.get_json(silent=True) if request.is_json else request.form
        conn = _get_conn(app)
        try:
            try:
                learner_id = _safe_int(data, "learner_id", "learner")
                if g.current_user["role"] == "learner":
                    own_id = rules.get_primary_learner_id_for_user(conn, g.current_user)
                    if learner_id != own_id:
                        return jsonify({"ok": False, "error": "Forbidden"}), 403
                instructor_id = _safe_int(data, "instructor_id", "instructor")
                vehicle_id = _safe_int(data, "vehicle_id", "vehicle")
            except ValueError as exc:
                res = {"ok": False, "status": 400, "error": str(exc)}
                learner_id = rules.get_primary_learner_id_for_user(conn, g.current_user) if g.current_user["role"] == "learner" else None
            else:
                res = rules.book_lesson(
                    conn,
                    actor_id=g.current_user["id"],
                    learner_id=learner_id,
                    instructor_id=instructor_id,
                    vehicle_id=vehicle_id,
                    lesson_date=(data.get("lesson_date") or "").strip(),
                    start_time=(data.get("start_time") or "").strip(),
                    lesson_type=data.get("lesson_type", "driving"),
                    prefer_female_only=str(data.get("prefer_female_only", "")).lower() in ("1", "true", "yes"),
                    clock=_get_clock(app),
                )
            if not res["ok"]:
                if _wants_json():
                    return jsonify(res), res["status"]
                if g.current_user["role"] == "learner" and learner_id:
                    return _render_form_error(
                        "my_lessons.html",
                        data,
                        res["error"],
                        status=400,
                        **_learner_lessons_context(conn, app, learner_id),
                    )
                return _render_form_error(
                    "bookings.html",
                    data,
                    res["error"],
                    status=400,
                    active_form="manual_booking",
                    **_bookings_context(conn, selected_date=data.get("lesson_date") or rules.today_ist(_get_clock(app))),
                )
        finally:
            conn.close()
        if _wants_json():
            return jsonify(res), res["status"]
        flash("Lesson booked.", "success")
        return redirect(url_for("my_lessons_page" if g.current_user["role"] == "learner" else "bookings_page"))

    @app.route("/lessons/<int:lesson_id>/cancel", methods=["POST"])
    @require_role("owner", "office_staff", "learner")
    def cancel_lesson_route(lesson_id):
        conn = _get_conn(app)
        try:
            own_id = rules.get_primary_learner_id_for_user(conn, g.current_user) if g.current_user["role"] == "learner" else None
            if g.current_user["role"] == "learner":
                lesson = conn.execute("SELECT learner_id FROM lessons WHERE id = ?", (lesson_id,)).fetchone()
                if lesson is None:
                    return jsonify({"ok": False, "error": "Lesson not found"}), 404
                if lesson["learner_id"] != own_id:
                    return jsonify({"ok": False, "error": "Forbidden"}), 403
            res = rules.cancel_lesson(conn, actor_id=g.current_user["id"], lesson_id=lesson_id, clock=_get_clock(app))
            if not res["ok"]:
                if _wants_json():
                    return jsonify(res), res["status"]
                if g.current_user["role"] == "learner" and own_id:
                    return _render_form_error(
                        "my_lessons.html",
                        request.form,
                        res["error"],
                        status=400,
                        **_learner_lessons_context(conn, app, own_id),
                    )
                return _render_form_error(
                    "bookings.html",
                    request.form,
                    res["error"],
                    status=400,
                    **_bookings_context(conn),
                )
        finally:
            conn.close()
        if _wants_json():
            return jsonify(res), res["status"]
        label = "cancelled (slot freed & lesson restored)" if res["restored"] else "cancelled late (slot kept)"
        flash(f"Lesson {label}.", "info")
        return redirect(url_for("my_lessons_page" if g.current_user["role"] == "learner" else "bookings_page"))

    @app.route("/vehicles/<int:vehicle_id>/breakdown", methods=["POST"])
    @require_role("owner", "office_staff")
    def vehicle_breakdown_route(vehicle_id):
        data = request.get_json(silent=True) if request.is_json else request.form
        conn = _get_conn(app)
        try:
            incident_date = (data.get("incident_date") or "").strip()
            if not incident_date:
                res = {"ok": False, "status": 400, "error": "Incident date is required"}
            else:
                res = rules.report_vehicle_breakdown(
                    conn,
                    actor_id=g.current_user["id"],
                    vehicle_id=vehicle_id,
                    incident_date=incident_date,
                    incident_time=data.get("incident_time", "00:00"),
                    notes=data.get("notes", ""),
                    clock=_get_clock(app),
                )
            if not res["ok"]:
                if _wants_json():
                    return jsonify(res), res["status"]
                return _render_form_error(
                    "vehicles.html",
                    data,
                    res["error"],
                    status=400,
                    active_form=f"breakdown_{vehicle_id}",
                    **_vehicles_context(conn, rules.today_ist(_get_clock(app))),
                )
        finally:
            conn.close()
        if _wants_json():
            return jsonify(res), res["status"]
        flash(
            f"Vehicle marked maintenance; {len(res['reassignments'])} lesson(s) reassigned atomically.",
            "warning",
        )
        return redirect(url_for("vehicles_page"))

    @app.route("/learners/<int:learner_id>/stage", methods=["POST"])
    @require_role("owner", "office_staff")
    def update_learner_stage_route(learner_id):
        data = request.get_json(silent=True) if request.is_json else request.form
        conn = _get_conn(app)
        try:
            res = rules.advance_rto_stage(
                conn,
                actor_id=g.current_user["id"],
                learner_id=learner_id,
                new_stage=data.get("stage"),
                ll_number=data.get("ll_number") or None,
                ll_issue_date=data.get("ll_issue_date") or None,
                test_date=data.get("test_date") or None,
                clock=_get_clock(app),
            )
            if not res["ok"]:
                if _wants_json():
                    return jsonify(res), res["status"]
                return _render_form_error(
                    "rto.html",
                    data,
                    res["error"],
                    error_field="stage",
                    status=400,
                    active_form=f"stage_{learner_id}",
                    **_rto_context(conn),
                )
        finally:
            conn.close()
        if _wants_json():
            return jsonify(res), res["status"]
        flash("RTO stage updated.", "success")
        return redirect(url_for("rto_page"))

    @app.route("/learners/<int:learner_id>/rto")
    @require_role("owner", "office_staff", "instructor", "learner", "parent")
    def learner_rto_route(learner_id):
        conn = _get_conn(app)
        try:
            learner = conn.execute("SELECT * FROM learners WHERE id = ?", (learner_id,)).fetchone()
            if learner is None:
                return jsonify({"error": "Learner not found"}), 404
            if not rules.can_access_learner(conn, g.current_user, learner_id, allow_staff=True, allow_instructor=True):
                return jsonify({"error": "Forbidden"}), 403
            rto = None
            if learner["ll_issue_date"]:
                rto = rules.ll_expiry_status(learner["ll_issue_date"], today=rules.today_ist(_get_clock(app)))
        finally:
            conn.close()
        return jsonify({"learner_id": learner_id, "stage": learner["stage"], "rto": rto}), 200

    @app.route("/challans", methods=["POST"])
    @require_role("owner", "office_staff")
    def record_challan_route():
        data = request.get_json(silent=True) if request.is_json else request.form
        conn = _get_conn(app)
        try:
            try:
                vehicle_id = _safe_int(data, "vehicle_id", "vehicle")
                raw_amt = (str(data.get("amount") or "")).strip()
                amount = float(raw_amt)
                if amount < 0:
                    raise ValueError("Challan amount cannot be negative")
                c_date = (data.get("challan_date") or "").strip()
                c_time = (data.get("challan_time") or "").strip()
                if not c_date or not c_time:
                    raise ValueError("Challan date and time are required")
            except (TypeError, ValueError) as exc:
                err_msg = "Invalid challan amount" if "float" in str(exc).lower() or "decimal" in str(exc).lower() else str(exc)
                res = {"ok": False, "status": 400, "error": err_msg}
            else:
                try:
                    amount_paise = rules.to_paise(raw_amt)
                except Exception:
                    res = {"ok": False, "status": 400, "error": "Invalid challan amount"}
                else:
                    res = rules.match_and_record_challan(
                        conn,
                        actor_id=g.current_user["id"],
                        vehicle_id=vehicle_id,
                        challan_date=c_date,
                        challan_time=c_time,
                        amount_paise=amount_paise,
                        clock=_get_clock(app),
                    )
            if not res["ok"]:
                if _wants_json():
                    return jsonify(res), res["status"]
                return _render_form_error(
                    "rto.html",
                    data,
                    res["error"],
                    error_field="amount" if "amount" in res["error"].lower() else None,
                    status=400,
                    active_form="challan",
                    **_rto_context(conn),
                )
        finally:
            conn.close()
        if _wants_json():
            return jsonify(res), res["status"]
        flash(f"Challan recorded: {res['match_status']}.", "info")
        return redirect(url_for("rto_page"))

    def _payments_context(conn):
        learners = [
            dict(r)
            for r in conn.execute(
                """
                SELECT l.id, u.name, u.phone, c.name AS course_name
                FROM learners l
                JOIN users u ON u.id = l.user_id
                JOIN courses c ON c.id = l.course_id
                ORDER BY l.id
                """
            ).fetchall()
        ]
        payments = [
            dict(r)
            for r in conn.execute(
                """
                SELECT p.*, lu.name AS learner_name, c.name AS course_name
                FROM payments p
                JOIN learners l ON l.id = p.learner_id
                JOIN users lu ON lu.id = l.user_id
                JOIN courses c ON c.id = l.course_id
                ORDER BY p.id DESC
                LIMIT 100
                """
            ).fetchall()
        ]
        for p in payments:
            p["method_label"] = rules.METHOD_LABELS.get(p["method"], p["method"])
        return {
            "user": g.current_user,
            "learners": learners,
            "payments": payments,
            "today": rules.today_ist(_get_clock(app)),
            "online_enabled": app.config["ONLINE_PAYMENTS_ENABLED"],
        }

    @app.route("/payments", methods=["GET", "POST"])
    @require_role("owner", "office_staff")
    def record_payment_route():
        conn = _get_conn(app)
        try:
            if request.method == "POST":
                data = request.get_json(silent=True) if request.is_json else request.form

                def _read_paise(paise_key, rupee_key, default_zero=True):
                    if paise_key in data and data.get(paise_key) not in (None, ""):
                        raw = data[paise_key]
                        if isinstance(raw, (bool, float)):
                            raise ValueError(f"{paise_key} must be an integer")
                        if isinstance(raw, str) and "." in raw:
                            raise ValueError(f"{paise_key} must be an integer")
                        return int(raw)
                    raw_r = data.get(rupee_key)
                    if raw_r in (None, ""):
                        if default_zero:
                            return 0
                        raise ValueError(f"{rupee_key} is required")
                    return rules.to_paise(raw_r)

                try:
                    learner_id = _safe_int(data, "learner_id", "learner")
                    school_paise = _read_paise("school_fee_paise", "school_fee", default_zero=True)
                    govt_paise = _read_paise("govt_rto_fee_paise", "govt_rto_fee", default_zero=True)
                    paid_paise = _read_paise("amount_paid_paise", "amount_paid", default_zero=False)
                except Exception as exc:
                    if _wants_json():
                        return jsonify({"ok": False, "status": 400, "error": str(exc)}), 400
                    return _render_form_error("payments_manage.html", data, str(exc), status=400, **_payments_context(conn))

                res = rules.record_payment(
                    conn,
                    actor_id=g.current_user["id"],
                    learner_id=learner_id,
                    school_fee_paise=school_paise,
                    govt_rto_fee_paise=govt_paise,
                    amount_paid_paise=paid_paise,
                    method=data.get("method", "cash"),
                    paid_date=data.get("paid_date") or None,
                    clock=_get_clock(app),
                )
                if _wants_json():
                    return jsonify(res), res["status"]
                if res["ok"]:
                    flash(f"Recorded receipt {res['payment']['receipt_no']}.", "success")
                    return redirect(url_for("record_payment_route"))
                return _render_form_error("payments_manage.html", data, res["error"], status=400, **_payments_context(conn))

            ctx = _payments_context(conn)
        finally:
            conn.close()
        return render_template("payments_manage.html", **ctx), 200

    @app.route("/my/payments")
    @require_role("learner", "parent")
    def my_payments_page():
        conn = _get_conn(app)
        try:
            lid = rules.get_primary_learner_id_for_user(conn, g.current_user)
        finally:
            conn.close()
        if lid is None:
            return render_template("payments.html", history=None, user=g.current_user), 200
        return redirect(url_for("learner_payments_route", learner_id=lid))

    @app.route("/payments/<int:payment_id>/bill")
    @require_role("owner", "office_staff", "learner", "parent")
    def payment_bill_page(payment_id):
        conn = _get_conn(app)
        try:
            bill = rules.get_payment_bill(conn, payment_id)
            if bill is None:
                return render_template("error.html", code=404, message="Payment not found."), 404
            if not rules.can_access_learner(conn, g.current_user, bill["learner_id"], allow_staff=True, allow_instructor=False):
                return render_template("error.html", code=403, message="Forbidden."), 403
        finally:
            conn.close()
        return render_template("bill.html", user=g.current_user, bill=bill), 200

    @app.route("/learners/<int:learner_id>/payments")
    @require_role("owner", "office_staff", "learner", "parent")
    def learner_payments_route(learner_id):
        conn = _get_conn(app)
        try:
            learner = conn.execute("SELECT id, user_id FROM learners WHERE id = ?", (learner_id,)).fetchone()
            if learner is None:
                return render_template("error.html", code=404, message="Learner not found."), 404
            if not rules.can_access_learner(conn, g.current_user, learner_id, allow_staff=True, allow_instructor=False):
                return render_template("error.html", code=403, message="You do not have permission to view these payments."), 403
            history = rules.get_learner_payment_history(conn, learner_id)
        finally:
            conn.close()
        if request.args.get("format") == "json":
            return jsonify(history), 200
        return render_template("payments.html", history=history, user=g.current_user), 200

    @app.route("/instructors/<int:instructor_id>/payout")
    @require_role("owner")
    def instructor_payout_route(instructor_id):
        month = request.args.get("month") or rules.today_ist(_get_clock(app))[:7]
        conn = _get_conn(app)
        try:
            res = rules.calculate_instructor_payout(conn, instructor_id, month)
        finally:
            conn.close()
        return jsonify(res), res["status"]

    def _staff_context(conn):
        staff_rows = conn.execute(
            """
            SELECT id, name, phone, role, gender, hourly_rate
            FROM users WHERE role IN ('owner', 'office_staff', 'instructor')
            ORDER BY role, id
            """
        ).fetchall()
        return {"user": g.current_user, "staff": [dict(r) for r in staff_rows]}

    @app.route("/staff", methods=["GET", "POST"])
    @require_role("owner")
    def staff_page():
        conn = _get_conn(app)
        try:
            if request.method == "POST":
                data = request.get_json(silent=True) if request.is_json else request.form
                res = rules.create_staff_account(
                    conn,
                    actor_id=g.current_user["id"],
                    name=data.get("name"),
                    phone=data.get("phone"),
                    password=data.get("password"),
                    role=data.get("role"),
                    gender=data.get("gender"),
                    hourly_rate=data.get("hourly_rate"),
                    clock=_get_clock(app),
                )
                if _wants_json():
                    return jsonify(res), res["status"]
                if res["ok"]:
                    flash(f"Created {res['user']['role']} account for {res['user']['name']}.", "success")
                    return redirect(url_for("staff_page"))
                return _render_form_error("staff.html", data, res["error"], status=400, **_staff_context(conn))

            ctx = _staff_context(conn)
        finally:
            conn.close()
        return render_template("staff.html", **ctx), 200

    @app.route("/backups", methods=["GET", "POST"])
    @require_role("owner")
    def backups_page():
        if request.method == "POST":
            res = rules.create_backup(
                db_path=app.config["DB_PATH"],
                backups_dir=app.config["BACKUPS_DIR"],
                actor_id=g.current_user["id"],
                clock=_get_clock(app),
            )
            if _wants_json():
                return jsonify(res), res["status"]
            flash(f"Backup created: {res['filename']}", "success")
            return redirect(url_for("backups_page"))

        backups = rules.list_backups(app.config["BACKUPS_DIR"])
        if _wants_json():
            return jsonify({"backups": backups}), 200
        return render_template("backups.html", user=g.current_user, backups=backups), 200

    def _calendar_context(conn, view="day", day_str=None, req_id=None):
        if view not in ("day", "week"):
            view = "day"
        day_str = day_str or rules.today_ist(_get_clock(app))
        instructors = rules.list_available_instructors(conn)
        if g.current_user["role"] == "instructor":
            selected_id = g.current_user["id"]
        else:
            if req_id and str(req_id).isdigit():
                selected_id = int(req_id)
            elif instructors:
                selected_id = instructors[0]["id"]
            else:
                selected_id = None

        selected_instructor = next((i for i in instructors if i["id"] == selected_id), None)
        day_data = None
        week_data = None
        if selected_id is not None:
            if view == "day":
                day_data = rules.build_instructor_day_slots(conn, selected_id, day_str)
            else:
                week_data = rules.build_instructor_week_grid(conn, selected_id, day_str)
        return {
            "user": g.current_user,
            "view": view,
            "selected_date": day_str,
            "instructors": instructors,
            "selected_instructor": selected_instructor,
            "day_data": day_data,
            "week_data": week_data,
        }

    @app.route("/calendar")
    @require_role("office_staff", "instructor")
    def calendar_page():
        conn = _get_conn(app)
        try:
            ctx = _calendar_context(
                conn,
                view=request.args.get("view", "day"),
                day_str=request.args.get("date"),
                req_id=request.args.get("instructor_id"),
            )
        finally:
            conn.close()
        return render_template("calendar.html", **ctx), 200

    @app.route("/calendar/blocks", methods=["POST"])
    @require_role("office_staff", "instructor")
    def add_calendar_block_route():
        data = request.get_json(silent=True) if request.is_json else request.form
        try:
            instructor_id = _safe_int(data, "instructor_id", "instructor") if data.get("instructor_id") else g.current_user["id"]
        except ValueError as exc:
            if _wants_json():
                return jsonify({"ok": False, "status": 400, "error": str(exc)}), 400
            conn = _get_conn(app)
            try:
                return _render_form_error("calendar.html", data, str(exc), error_field="instructor_id", status=400, **_calendar_context(conn))
            finally:
                conn.close()

        if g.current_user["role"] == "instructor" and instructor_id != g.current_user["id"]:
            if _wants_json():
                return jsonify({"ok": False, "error": "Forbidden"}), 403
            return render_template("error.html", code=403, message="You can block only your own schedule."), 403

        block_date = (data.get("block_date") or "").strip() or rules.today_ist(_get_clock(app))
        start_time = (data.get("start_time") or "").strip() or "12:00"
        block_type = data.get("block_type") or "lunch"
        conn = _get_conn(app)
        try:
            res = rules.add_instructor_block(
                conn,
                actor_id=g.current_user["id"],
                instructor_id=instructor_id,
                block_date=block_date,
                start_time=start_time,
                block_type=block_type,
                clock=_get_clock(app),
            )
            if not res["ok"]:
                if _wants_json():
                    return jsonify(res), res["status"]
                return _render_form_error(
                    "calendar.html",
                    data,
                    res["error"],
                    error_field="start_time",
                    status=400,
                    **_calendar_context(conn, view="day", day_str=block_date, req_id=str(instructor_id)),
                )
        finally:
            conn.close()

        if _wants_json():
            return jsonify(res), res["status"]
        flash(f"Added {block_type} block at {start_time}.", "success")
        return redirect(url_for("calendar_page", view="day", date=block_date, instructor_id=instructor_id))

    @app.route("/calendar/blocks/<int:block_id>/delete", methods=["POST"])
    @require_role("office_staff", "instructor")
    def delete_calendar_block_route(block_id):
        limit = g.current_user["id"] if g.current_user["role"] == "instructor" else None
        conn = _get_conn(app)
        try:
            block = conn.execute("SELECT * FROM instructor_blocks WHERE id = ?", (block_id,)).fetchone()
            res = rules.remove_instructor_block(
                conn,
                g.current_user["id"],
                block_id,
                instructor_id_limit=limit,
                clock=_get_clock(app),
            )
            if not res["ok"]:
                if _wants_json():
                    return jsonify(res), res["status"]
                return _render_form_error(
                    "calendar.html",
                    request.form,
                    res["error"],
                    status=400,
                    **_calendar_context(
                        conn,
                        view="day",
                        day_str=block["block_date"] if block else None,
                        req_id=str(block["instructor_id"]) if block else None,
                    ),
                )
        finally:
            conn.close()

        if _wants_json():
            return jsonify(res), res["status"]
        flash("Block removed.", "success")
        if block:
            return redirect(
                url_for("calendar_page", view="day", date=block["block_date"], instructor_id=block["instructor_id"])
            )
        return redirect(url_for("calendar_page"))

    def _bookings_context(conn, selected_date=None, req_course=None, female_only=False, req_vehicle_type=None):
        selected_date = selected_date or rules.today_ist(_get_clock(app))
        courses = [dict(r) for r in conn.execute("SELECT * FROM courses ORDER BY id").fetchall()]
        learners = [
            dict(r)
            for r in conn.execute(
                """
                SELECT l.*, u.name, u.phone, c.name AS course_name, c.lesson_minutes, c.vehicle_type
                FROM learners l
                JOIN users u ON u.id = l.user_id
                JOIN courses c ON c.id = l.course_id
                ORDER BY l.id
                """
            ).fetchall()
        ]
        course_id = int(req_course) if req_course and str(req_course).isdigit() else (courses[0]["id"] if courses else None)
        selected_course = next((c for c in courses if c["id"] == course_id), None)
        is_flexible_course = selected_course is not None and selected_course["vehicle_type"] is None
        selected_vehicle_type = (req_vehicle_type or "").strip().lower() or None
        if not is_flexible_course or selected_vehicle_type not in ("car", "scooter"):
            selected_vehicle_type = None
        free_slots = (
            rules.find_free_slots(
                conn,
                selected_date,
                course_id,
                female_only=female_only,
                vehicle_type=selected_vehicle_type,
            )
            if course_id
            else []
        )
        instructors = rules.list_available_instructors(conn, female_only=female_only)
        vehicles = [dict(r) for r in conn.execute("SELECT * FROM vehicles ORDER BY id").fetchall()]
        lessons = [
            dict(r)
            for r in conn.execute(
                """
                SELECT les.*, lu.name AS learner_name, iu.name AS instructor_name, v.label AS vehicle_label
                FROM lessons les
                JOIN learners l ON l.id = les.learner_id
                JOIN users lu ON lu.id = l.user_id
                JOIN users iu ON iu.id = les.instructor_id
                JOIN vehicles v ON v.id = les.vehicle_id
                WHERE les.lesson_date >= ?
                ORDER BY les.lesson_date, les.start_time, les.id
                LIMIT 100
                """,
                (selected_date,),
            ).fetchall()
        ]
        return {
            "user": g.current_user,
            "selected_date": selected_date,
            "selected_course_id": course_id,
            "is_flexible_course": is_flexible_course,
            "selected_vehicle_type": selected_vehicle_type,
            "female_only": female_only,
            "courses": courses,
            "learners": learners,
            "instructors": instructors,
            "vehicles": vehicles,
            "free_slots": free_slots,
            "lessons": lessons,
        }

    @app.route("/bookings", methods=["GET", "POST"])
    @require_role("owner", "office_staff")
    def bookings_page():
        conn = _get_conn(app)
        try:
            if request.method == "POST":
                data = request.get_json(silent=True) if request.is_json else request.form
                try:
                    learner_id = _safe_int(data, "learner_id", "learner")
                    instructor_id = _safe_int(data, "instructor_id", "instructor")
                    vehicle_id = _safe_int(data, "vehicle_id", "vehicle")
                except ValueError as exc:
                    res = {"ok": False, "status": 400, "error": str(exc)}
                else:
                    res = rules.book_lesson(
                        conn,
                        actor_id=g.current_user["id"],
                        learner_id=learner_id,
                        instructor_id=instructor_id,
                        vehicle_id=vehicle_id,
                        lesson_date=(data.get("lesson_date") or "").strip(),
                        start_time=(data.get("start_time") or "").strip(),
                        lesson_type=data.get("lesson_type", "driving"),
                        prefer_female_only=str(data.get("prefer_female_only", "")).lower() in ("1", "true", "yes"),
                        clock=_get_clock(app),
                    )
                if _wants_json():
                    return jsonify(res), res["status"]
                if res["ok"]:
                    extra = f" (Extra lesson fee ₹{int(res['extra_fee'])})" if res.get("extra_fee") else ""
                    flash(
                        f"Booked {res['lesson']['lesson_date']} {res['lesson']['start_time']}-{res['lesson']['end_time']}{extra}.",
                        "success",
                    )
                    return redirect(url_for("bookings_page", date=data.get("lesson_date")))
                return _render_form_error(
                    "bookings.html",
                    data,
                    res["error"],
                    status=400,
                    active_form="manual_booking",
                    **_bookings_context(conn, selected_date=data.get("lesson_date") or rules.today_ist(_get_clock(app))),
                )

            ctx = _bookings_context(
                conn,
                selected_date=request.args.get("date"),
                req_course=request.args.get("course_id"),
                female_only=request.args.get("female_only") in ("1", "true", "yes", "on"),
                req_vehicle_type=request.args.get("vehicle_type"),
            )
        finally:
            conn.close()

        return render_template("bookings.html", **ctx), 200

    @app.route("/my/lessons")
    @require_role("learner", "parent")
    def my_lessons_page():
        conn = _get_conn(app)
        try:
            learner_id = rules.get_primary_learner_id_for_user(conn, g.current_user)
            if learner_id is None:
                return render_template("my_lessons.html", user=g.current_user, learner=None, lessons=[], free_slots=[], selected_date=rules.today_ist(_get_clock(app)), read_only=True), 200
            return _render_learner_lessons(conn, app, learner_id, read_only=(g.current_user["role"] == "parent"))
        finally:
            conn.close()

    @app.route("/learners/<int:learner_id>/lessons")
    @require_role("owner", "office_staff", "learner", "parent")
    def learner_lessons_page(learner_id):
        conn = _get_conn(app)
        try:
            if not rules.can_access_learner(conn, g.current_user, learner_id):
                return render_template("error.html", code=403, message="Forbidden."), 403
            learner_exists = conn.execute("SELECT id FROM learners WHERE id = ?", (learner_id,)).fetchone()
            if learner_exists is None:
                return render_template("error.html", code=404, message="Learner not found."), 404
            return _render_learner_lessons(conn, app, learner_id, read_only=(g.current_user["role"] == "parent"))
        finally:
            conn.close()

    @app.route("/my/lessons/book", methods=["POST"])
    @require_role("learner")
    def learner_book_own_lesson():
        data = request.get_json(silent=True) if request.is_json else request.form
        conn = _get_conn(app)
        try:
            learner_id = rules.get_primary_learner_id_for_user(conn, g.current_user)
            if learner_id is None:
                return jsonify({"ok": False, "error": "Learner profile not found"}), 404
            try:
                instructor_id = _safe_int(data, "instructor_id", "instructor")
                vehicle_id = _safe_int(data, "vehicle_id", "vehicle")
            except ValueError as exc:
                res = {"ok": False, "status": 400, "error": str(exc)}
            else:
                res = rules.book_lesson(
                    conn,
                    actor_id=g.current_user["id"],
                    learner_id=learner_id,
                    instructor_id=instructor_id,
                    vehicle_id=vehicle_id,
                    lesson_date=(data.get("lesson_date") or "").strip(),
                    start_time=(data.get("start_time") or "").strip(),
                    lesson_type=data.get("lesson_type", "driving"),
                    prefer_female_only=str(data.get("prefer_female_only", "")).lower() in ("1", "true", "yes"),
                    clock=_get_clock(app),
                )
            if not res["ok"]:
                if _wants_json():
                    return jsonify(res), res["status"]
                return _render_form_error(
                    "my_lessons.html",
                    data,
                    res["error"],
                    status=400,
                    **_learner_lessons_context(conn, app, learner_id, selected_date=data.get("lesson_date")),
                )
        finally:
            conn.close()
        if _wants_json():
            return jsonify(res), res["status"]
        flash("Lesson booked.", "success")
        return redirect(url_for("my_lessons_page", date=data.get("lesson_date")))

    @app.route("/lessons/<int:lesson_id>/move", methods=["POST"])
    @require_role("owner", "office_staff", "learner")
    def move_lesson_route(lesson_id):
        data = request.get_json(silent=True) if request.is_json else request.form
        conn = _get_conn(app)
        try:
            learner_limit = (
                rules.get_primary_learner_id_for_user(conn, g.current_user)
                if g.current_user["role"] == "learner"
                else None
            )
            try:
                inst_raw = data.get("new_instructor_id")
                veh_raw = data.get("new_vehicle_id")
                new_instructor_id = _safe_int(data, "new_instructor_id", "instructor") if inst_raw else None
                new_vehicle_id = _safe_int(data, "new_vehicle_id", "vehicle") if veh_raw else None
            except ValueError as exc:
                res = {"ok": False, "status": 400, "error": str(exc)}
            else:
                res = rules.move_lesson(
                    conn,
                    actor_id=g.current_user["id"],
                    lesson_id=lesson_id,
                    new_date=(data.get("new_date") or "").strip(),
                    new_start_time=(data.get("new_start_time") or "").strip(),
                    new_instructor_id=new_instructor_id,
                    new_vehicle_id=new_vehicle_id,
                    learner_id_limit=learner_limit,
                    clock=_get_clock(app),
                )
            if not res["ok"]:
                if _wants_json():
                    return jsonify(res), res["status"]
                if g.current_user["role"] == "learner" and learner_limit:
                    return _render_form_error(
                        "my_lessons.html",
                        data,
                        res["error"],
                        error_field="start_time",
                        status=400,
                        active_form=f"move_{lesson_id}",
                        **_learner_lessons_context(conn, app, learner_limit),
                    )
                return _render_form_error(
                    "bookings.html",
                    data,
                    res["error"],
                    error_field="start_time",
                    status=400,
                    **_bookings_context(conn),
                )
        finally:
            conn.close()
        if _wants_json():
            return jsonify(res), res["status"]
        flash("Lesson moved.", "success")
        return redirect(url_for("my_lessons_page" if g.current_user["role"] == "learner" else "bookings_page"))

    def _enquiries_context(conn):
        enquiries = [
            dict(r)
            for r in conn.execute(
                """
                SELECT e.*, u.name AS linked_learner_name
                FROM enquiries e
                LEFT JOIN learners l ON l.id = e.learner_id
                LEFT JOIN users u ON u.id = l.user_id
                ORDER BY e.id DESC
                """
            ).fetchall()
        ]
        courses = [dict(r) for r in conn.execute("SELECT * FROM courses ORDER BY id").fetchall()]
        instructors = rules.list_available_instructors(conn)
        vehicles = [dict(r) for r in conn.execute("SELECT * FROM vehicles WHERE status = 'active' ORDER BY id").fetchall()]
        return {
            "user": g.current_user,
            "enquiries": enquiries,
            "courses": courses,
            "instructors": instructors,
            "vehicles": vehicles,
            "sources": rules.ENQUIRY_SOURCES,
            "statuses": rules.ENQUIRY_STATUSES,
            "today": rules.today_ist(_get_clock(app)),
        }

    @app.route("/enquiries", methods=["GET", "POST"])
    @require_role("owner", "office_staff")
    def enquiries_page():
        conn = _get_conn(app)
        try:
            if request.method == "POST":
                data = request.get_json(silent=True) if request.is_json else request.form
                res = rules.create_enquiry(
                    conn,
                    actor_id=g.current_user["id"],
                    name=data.get("name"),
                    phone=data.get("phone"),
                    source=data.get("source"),
                    interest=data.get("interest"),
                    clock=_get_clock(app),
                )
                if _wants_json():
                    return jsonify(res), res["status"]
                if res["ok"]:
                    flash("Enquiry logged.", "success")
                    return redirect(url_for("enquiries_page"))
                return _render_form_error(
                    "enquiries.html",
                    data,
                    res["error"],
                    status=400,
                    active_form="enquiry_add",
                    **_enquiries_context(conn),
                )

            ctx = _enquiries_context(conn)
        finally:
            conn.close()

        return render_template("enquiries.html", **ctx), 200

    @app.route("/enquiries/<int:enquiry_id>/status", methods=["POST"])
    @require_role("owner", "office_staff")
    def update_enquiry_status_route(enquiry_id):
        data = request.get_json(silent=True) if request.is_json else request.form
        conn = _get_conn(app)
        try:
            res = rules.update_enquiry_status(
                conn,
                g.current_user["id"],
                enquiry_id,
                data.get("status"),
                clock=_get_clock(app),
            )
            if not res["ok"]:
                if _wants_json():
                    return jsonify(res), res["status"]
                return _render_form_error(
                    "enquiries.html",
                    data,
                    res["error"],
                    error_field="status",
                    status=400,
                    active_form=f"enquiry_status_{enquiry_id}",
                    **_enquiries_context(conn),
                )
        finally:
            conn.close()
        if _wants_json():
            return jsonify(res), res["status"]
        flash("Enquiry status updated.", "success")
        return redirect(url_for("enquiries_page"))

    @app.route("/enquiries/<int:enquiry_id>/trial", methods=["POST"])
    @require_role("owner", "office_staff")
    def book_enquiry_trial_route(enquiry_id):
        data = request.get_json(silent=True) if request.is_json else request.form
        conn = _get_conn(app)
        try:
            try:
                course_id = _safe_int(data, "course_id", "course")
                instructor_id = _safe_int(data, "instructor_id", "instructor")
                vehicle_id = _safe_int(data, "vehicle_id", "vehicle")
            except ValueError as exc:
                res = {"ok": False, "status": 400, "error": str(exc)}
            else:
                res = rules.book_trial_from_enquiry(
                    conn,
                    actor_id=g.current_user["id"],
                    enquiry_id=enquiry_id,
                    course_id=course_id,
                    instructor_id=instructor_id,
                    vehicle_id=vehicle_id,
                    lesson_date=data.get("lesson_date"),
                    start_time=data.get("start_time"),
                    prefer_female_only=str(data.get("prefer_female_only", "")).lower() in ("1", "true", "yes", "on"),
                    clock=_get_clock(app),
                )
            if not res["ok"]:
                if _wants_json():
                    return jsonify(res), res["status"]
                return _render_form_error(
                    "enquiries.html",
                    data,
                    res["error"],
                    status=400,
                    active_form=f"enquiry_trial_{enquiry_id}",
                    **_enquiries_context(conn),
                )
        finally:
            conn.close()
        if _wants_json():
            return jsonify(res), res["status"]
        flash("Trial lesson booked.", "success")
        return redirect(url_for("enquiries_page"))

    def _enrol_context(conn):
        courses = [dict(r) for r in conn.execute("SELECT * FROM courses ORDER BY id").fetchall()]
        open_enquiries = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM enquiries WHERE status IN ('new', 'trial booked') ORDER BY id DESC"
            ).fetchall()
        ]
        learners = [
            dict(r)
            for r in conn.execute(
                """
                SELECT l.*, u.name, u.phone, c.name AS course_name
                FROM learners l
                JOIN users u ON u.id = l.user_id
                JOIN courses c ON c.id = l.course_id
                ORDER BY l.id DESC
                """
            ).fetchall()
        ]
        parents = [
            dict(r)
            for r in conn.execute(
                "SELECT id, name, phone FROM users WHERE role = 'parent' ORDER BY id"
            ).fetchall()
        ]
        guardians = [
            dict(r)
            for r in conn.execute(
                """
                SELECT g.id, pu.name AS parent_name, pu.phone AS parent_phone,
                       lu.name AS learner_name, g.learner_id
                FROM guardians g
                JOIN users pu ON pu.id = g.parent_user_id
                JOIN learners l ON l.id = g.learner_id
                JOIN users lu ON lu.id = l.user_id
                ORDER BY g.id DESC
                """
            ).fetchall()
        ]
        return {
            "user": g.current_user,
            "courses": courses,
            "open_enquiries": open_enquiries,
            "learners": learners,
            "parents": parents,
            "guardians": guardians,
        }

    @app.route("/enrol", methods=["GET", "POST"])
    @require_role("owner", "office_staff")
    def enrol_page():
        conn = _get_conn(app)
        try:
            if request.method == "POST":
                data = request.get_json(silent=True) if request.is_json else request.form
                try:
                    course_id = _safe_int(data, "course_id", "course")
                except ValueError as exc:
                    res = {"ok": False, "status": 400, "error": str(exc)}
                else:
                    res = rules.enrol_learner(
                        conn,
                        actor_id=g.current_user["id"],
                        name=data.get("name"),
                        phone=data.get("phone"),
                        course_id=course_id,
                        prefer_female_instructor=str(data.get("prefer_female_instructor", "")).lower() in ("1", "true", "yes", "on"),
                        password=data.get("password") or None,
                        enquiry_id=data.get("enquiry_id") or None,
                        clock=_get_clock(app),
                    )
                if _wants_json():
                    return jsonify(res), res["status"]
                if res["ok"]:
                    flash("Learner enrolled successfully.", "success")
                    return redirect(url_for("learner_documents_page", learner_id=res["learner"]["id"]))
                return _render_form_error(
                    "enrol.html",
                    data,
                    res["error"],
                    status=400,
                    active_form="enrol",
                    **_enrol_context(conn),
                )

            ctx = _enrol_context(conn)
        finally:
            conn.close()

        return render_template("enrol.html", **ctx), 200

    @app.route("/guardians", methods=["POST"])
    @require_role("owner", "office_staff")
    def link_guardian_route():
        data = request.get_json(silent=True) if request.is_json else request.form
        conn = _get_conn(app)
        try:
            try:
                parent_user_id = _safe_int(data, "parent_user_id", "parent")
                learner_id = _safe_int(data, "learner_id", "learner")
            except ValueError as exc:
                res = {"ok": False, "status": 400, "error": str(exc)}
            else:
                res = rules.link_guardian(
                    conn,
                    actor_id=g.current_user["id"],
                    parent_user_id=parent_user_id,
                    learner_id=learner_id,
                    clock=_get_clock(app),
                )
            if not res["ok"]:
                if _wants_json():
                    return jsonify(res), res["status"]
                return _render_form_error(
                    "enrol.html",
                    data,
                    res["error"],
                    error_field="parent_user_id",
                    status=400,
                    active_form="guardian",
                    **_enrol_context(conn),
                )
        finally:
            conn.close()
        if _wants_json():
            return jsonify(res), res["status"]
        flash("Guardian linked.", "success")
        return redirect(url_for("enrol_page"))

    @app.route("/my/documents")
    @require_role("learner")
    def my_documents_page():
        conn = _get_conn(app)
        try:
            learner_id = rules.get_primary_learner_id_for_user(conn, g.current_user)
        finally:
            conn.close()
        if learner_id is None:
            return render_template("error.html", code=404, message="Learner profile not found."), 404
        return redirect(url_for("learner_documents_page", learner_id=learner_id))

    def _documents_context(conn, learner_id):
        learner = conn.execute(
            """
            SELECT l.*, u.name, u.phone, c.name AS course_name
            FROM learners l
            JOIN users u ON u.id = l.user_id
            JOIN courses c ON c.id = l.course_id
            WHERE l.id = ?
            """,
            (learner_id,),
        ).fetchone()
        if learner is None:
            return None, []
        docs = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM learner_documents WHERE learner_id = ? ORDER BY id DESC",
                (learner_id,),
            ).fetchall()
        ]
        return dict(learner), docs

    @app.route("/learners/<int:learner_id>/documents", methods=["GET", "POST"])
    @require_role("owner", "office_staff", "learner")
    def learner_documents_page(learner_id):
        conn = _get_conn(app)
        try:
            learner, docs = _documents_context(conn, learner_id)
            if learner is None:
                return render_template("error.html", code=404, message="Learner not found."), 404
            if not rules.can_access_learner(conn, g.current_user, learner_id, allow_staff=True, allow_instructor=False):
                return render_template("error.html", code=403, message="Forbidden."), 403

            if request.method == "POST":
                doc_type = request.form.get("doc_type") or "Document"
                uploaded = request.files.get("file")
                if uploaded is None or not uploaded.filename:
                    res = {"ok": False, "status": 409, "error": "Please select a file"}
                else:
                    res = rules.save_learner_document(
                        conn,
                        actor_id=g.current_user["id"],
                        learner_id=learner_id,
                        doc_type=doc_type,
                        filename=uploaded.filename,
                        file_bytes=uploaded.read(),
                        uploads_dir=app.config["UPLOADS_DIR"],
                        clock=_get_clock(app),
                    )
                if _wants_json():
                    return jsonify(res), res["status"]
                if res["ok"]:
                    flash("Document uploaded.", "success")
                    return redirect(url_for("learner_documents_page", learner_id=learner_id))
                return _render_form_error(
                    "documents.html",
                    request.form,
                    res["error"],
                    error_field="file",
                    status=400,
                    has_files=True,
                    active_form="upload_doc",
                    user=g.current_user,
                    learner=learner,
                    documents=docs,
                )
        finally:
            conn.close()

        return render_template("documents.html", user=g.current_user, learner=learner, documents=docs), 200

    @app.route("/documents/<int:doc_id>/file")
    @require_role("owner", "office_staff", "learner")
    def download_document_file(doc_id):
        conn = _get_conn(app)
        try:
            doc = conn.execute("SELECT * FROM learner_documents WHERE id = ?", (doc_id,)).fetchone()
            if doc is None:
                return render_template("error.html", code=404, message="Document not found."), 404
            if not rules.can_access_learner(conn, g.current_user, doc["learner_id"], allow_staff=True, allow_instructor=False):
                return render_template("error.html", code=403, message="Forbidden."), 403
        finally:
            conn.close()

        full_path = Path(app.config["UPLOADS_DIR"]).resolve() / doc["file_path"]
        if not full_path.exists():
            return render_template("error.html", code=404, message="File missing on disk."), 404
        return send_file(full_path)

    @app.route("/learners/<int:learner_id>/signature", methods=["POST"])
    @require_role("owner", "office_staff", "learner")
    def save_signature_route(learner_id):
        data = request.get_json(silent=True) if request.is_json else request.form
        conn = _get_conn(app)
        try:
            if not rules.can_access_learner(conn, g.current_user, learner_id, allow_staff=True, allow_instructor=False):
                return render_template("error.html", code=403, message="Forbidden."), 403
            res = rules.save_learner_signature(
                conn,
                actor_id=g.current_user["id"],
                learner_id=learner_id,
                data_url=data.get("signature_data"),
                uploads_dir=app.config["UPLOADS_DIR"],
                clock=_get_clock(app),
            )
            if not res["ok"]:
                if _wants_json():
                    return jsonify(res), res["status"]
                learner, docs = _documents_context(conn, learner_id)
                if learner is None:
                    return render_template("error.html", code=404, message="Learner not found."), 404
                return _render_form_error(
                    "documents.html",
                    data,
                    res["error"],
                    error_field="signature_data",
                    status=400,
                    active_form="signature",
                    user=g.current_user,
                    learner=learner,
                    documents=docs,
                )
        finally:
            conn.close()
        if _wants_json():
            return jsonify(res), res["status"]
        flash("Signature saved.", "success")
        return redirect(url_for("learner_documents_page", learner_id=learner_id))

    @app.route("/learners/<int:learner_id>/signature/file")
    @require_role("owner", "office_staff", "learner")
    def get_signature_file(learner_id):
        conn = _get_conn(app)
        try:
            if not rules.can_access_learner(conn, g.current_user, learner_id, allow_staff=True, allow_instructor=False):
                return render_template("error.html", code=403, message="Forbidden."), 403
            row = conn.execute("SELECT signature_path FROM learners WHERE id = ?", (learner_id,)).fetchone()
        finally:
            conn.close()
        if row is None or not row["signature_path"]:
            return render_template("error.html", code=404, message="No signature found."), 404
        full_path = Path(app.config["UPLOADS_DIR"]).resolve() / row["signature_path"]
        if not full_path.exists():
            return render_template("error.html", code=404, message="Signature file missing."), 404
        return send_file(full_path, mimetype="image/png")

    def _instructor_progress_context(conn, instructor_id):
        summary = rules.get_instructor_progress_summary(conn, instructor_id)
        lessons = []
        for r in conn.execute(
            """
            SELECT les.*, lu.name AS learner_name, v.label AS vehicle_label
            FROM lessons les
            JOIN learners l ON l.id = les.learner_id
            JOIN users lu ON lu.id = l.user_id
            JOIN vehicles v ON v.id = les.vehicle_id
            WHERE les.instructor_id = ?
            ORDER BY les.lesson_date DESC, les.start_time DESC, les.id DESC
            LIMIT 100
            """,
            (instructor_id,),
        ).fetchall():
            item = dict(r)
            item["ratings"] = rules.get_lesson_ratings(conn, item["id"])
            lessons.append(item)
        return {
            "user": g.current_user,
            "mode": "instructor",
            "summary": summary,
            "lessons": lessons,
            "learner": None,
            "all_learners": [],
            "skill_list": rules.SKILL_LIST,
        }

    def _staff_progress_context(conn):
        all_learners = [
            dict(r)
            for r in conn.execute(
                """
                SELECT l.id, u.name, c.name AS course_name, l.stage,
                       SUM(CASE WHEN les.status = 'completed' THEN 1 ELSE 0 END) AS completed_count
                FROM learners l
                JOIN users u ON u.id = l.user_id
                JOIN courses c ON c.id = l.course_id
                LEFT JOIN lessons les ON les.learner_id = l.id
                GROUP BY l.id, u.name, c.name, l.stage
                ORDER BY u.name
                """
            ).fetchall()
        ]
        return {
            "user": g.current_user,
            "mode": "staff",
            "summary": [],
            "lessons": [],
            "learner": None,
            "all_learners": all_learners,
        }

    @app.route("/progress")
    @require_role("owner", "office_staff", "instructor", "learner", "parent")
    def progress_page():
        conn = _get_conn(app)
        try:
            role = g.current_user["role"]
            if role == "instructor":
                return render_template("progress.html", **_instructor_progress_context(conn, g.current_user["id"])), 200
            if role in ("learner", "parent"):
                lid = rules.get_primary_learner_id_for_user(conn, g.current_user)
                if lid is None:
                    return (
                        render_template(
                            "progress.html",
                            user=g.current_user,
                            mode="learner",
                            summary=[],
                            lessons=[],
                            learner=None,
                            all_learners=[],
                        ),
                        200,
                    )
                data = rules.get_learner_progress(conn, lid)
                return (
                    render_template(
                        "progress.html",
                        user=g.current_user,
                        mode="learner",
                        summary=[],
                        lessons=data["lessons"],
                        learner=data["learner"],
                        all_learners=[],
                    ),
                    200,
                )
            ctx = _staff_progress_context(conn)
        finally:
            conn.close()
        return render_template("progress.html", **ctx), 200

    @app.route("/learners/<int:learner_id>/progress")
    @require_role("owner", "office_staff", "instructor", "learner", "parent")
    def learner_progress_page(learner_id):
        conn = _get_conn(app)
        try:
            if not rules.can_access_learner(conn, g.current_user, learner_id, allow_staff=True, allow_instructor=True):
                return render_template("error.html", code=403, message="Forbidden."), 403
            data = rules.get_learner_progress(conn, learner_id)
            if data is None:
                return render_template("error.html", code=404, message="Learner not found."), 404
        finally:
            conn.close()
        return (
            render_template(
                "progress.html",
                user=g.current_user,
                mode="learner",
                summary=[],
                lessons=data["lessons"],
                learner=data["learner"],
                all_learners=[],
            ),
            200,
        )

    @app.route("/lessons/<int:lesson_id>/complete", methods=["POST"])
    @require_role("owner", "office_staff", "instructor")
    def complete_lesson_route(lesson_id):
        limit = g.current_user["id"] if g.current_user["role"] == "instructor" else None
        conn = _get_conn(app)
        try:
            res = rules.complete_lesson(
                conn,
                g.current_user["id"],
                lesson_id,
                instructor_id_limit=limit,
                clock=_get_clock(app),
            )
            if not res["ok"]:
                if _wants_json():
                    return jsonify(res), res["status"]
                ctx = (
                    _instructor_progress_context(conn, g.current_user["id"])
                    if g.current_user["role"] == "instructor"
                    else _staff_progress_context(conn)
                )
                return _render_form_error("progress.html", request.form, res["error"], status=400, **ctx)
        finally:
            conn.close()
        if _wants_json():
            return jsonify(res), res["status"]
        flash("Lesson marked completed.", "success")
        return redirect(url_for("progress_page"))

    @app.route("/lessons/<int:lesson_id>/notes", methods=["POST"])
    @require_role("owner", "office_staff", "instructor")
    def save_skill_notes_route(lesson_id):
        data = request.get_json(silent=True) if request.is_json else request.form
        ratings = data.get("ratings") if isinstance(data, dict) and "ratings" in data else None
        if ratings is None:
            ratings = {}
            for skill in rules.SKILL_LIST:
                key = f"rating_{skill.replace(' ', '_')}"
                val = data.get(key)
                if val not in (None, ""):
                    ratings[skill] = val
        limit = g.current_user["id"] if g.current_user["role"] == "instructor" else None
        conn = _get_conn(app)
        try:
            res = rules.save_skill_notes(
                conn,
                g.current_user["id"],
                lesson_id,
                data.get("skill_notes", ""),
                instructor_id_limit=limit,
                ratings=ratings,
                clock=_get_clock(app),
            )
            if not res["ok"]:
                if _wants_json():
                    return jsonify(res), res["status"]
                ctx = (
                    _instructor_progress_context(conn, g.current_user["id"])
                    if g.current_user["role"] == "instructor"
                    else _staff_progress_context(conn)
                )
                return _render_form_error(
                    "progress.html",
                    data,
                    res["error"],
                    error_field="skill_notes",
                    status=400,
                    active_form=f"notes_{lesson_id}",
                    **ctx,
                )
        finally:
            conn.close()
        if _wants_json():
            return jsonify(res), res["status"]
        flash("Skill notes and ratings saved.", "success")
        return redirect(url_for("progress_page"))

    def _vehicles_context(conn, today_str=None):
        today_str = today_str or rules.today_ist(_get_clock(app))
        vehicles = rules.get_vehicle_papers(conn, today=today_str)
        incidents = [
            dict(r)
            for r in conn.execute(
                """
                SELECT vi.*, v.label AS vehicle_label, bv.label AS backup_label
                FROM vehicle_incidents vi
                JOIN vehicles v ON v.id = vi.vehicle_id
                LEFT JOIN vehicles bv ON bv.id = vi.reassigned_to_vehicle_id
                ORDER BY vi.id DESC
                LIMIT 30
                """
            ).fetchall()
        ]
        return {
            "user": g.current_user,
            "vehicles": vehicles,
            "incidents": incidents,
            "today": today_str,
            "window_days": config.REMINDER_WINDOW_DAYS,
        }

    @app.route("/vehicles")
    @require_role("owner", "office_staff")
    def vehicles_page():
        today_str = request.args.get("today") or rules.today_ist(_get_clock(app))
        conn = _get_conn(app)
        try:
            ctx = _vehicles_context(conn, today_str)
        finally:
            conn.close()
        return render_template("vehicles.html", **ctx), 200

    @app.route("/vehicles/<int:vehicle_id>/papers", methods=["POST"])
    @require_role("owner", "office_staff")
    def update_vehicle_papers_route(vehicle_id):
        data = request.get_json(silent=True) if request.is_json else request.form
        conn = _get_conn(app)
        try:
            res = rules.update_vehicle_papers(
                conn,
                actor_id=g.current_user["id"],
                vehicle_id=vehicle_id,
                insurance_expiry=data.get("insurance_expiry"),
                next_service_date=data.get("next_service_date"),
                clock=_get_clock(app),
            )
            if not res["ok"]:
                if _wants_json():
                    return jsonify(res), res["status"]
                return _render_form_error(
                    "vehicles.html",
                    data,
                    res["error"],
                    status=400,
                    active_form=f"papers_{vehicle_id}",
                    **_vehicles_context(conn),
                )
        finally:
            conn.close()
        if _wants_json():
            return jsonify(res), res["status"]
        flash("Vehicle papers updated.", "success")
        return redirect(url_for("vehicles_page"))

    @app.route("/reminders")
    @require_role("owner", "office_staff")
    def reminders_page():
        today_str = request.args.get("today") or rules.today_ist(_get_clock(app))
        conn = _get_conn(app)
        try:
            data = rules.get_reminders(conn, today=today_str)
        finally:
            conn.close()
        return render_template("reminders.html", user=g.current_user, reminders=data), 200

    def _rto_context(conn):
        today_str = rules.today_ist(_get_clock(app))
        learner_rows = conn.execute(
            """
            SELECT l.*, u.name, u.phone, c.name AS course_name
            FROM learners l
            JOIN users u ON u.id = l.user_id
            JOIN courses c ON c.id = l.course_id
            ORDER BY l.id
            """
        ).fetchall()
        learners = []
        for r in learner_rows:
            item = dict(r)
            item["allowed_next"] = rules.ALLOWED_STAGE_TRANSITIONS.get(item["stage"], ())
            item["rto_info"] = (
                rules.ll_expiry_status(item["ll_issue_date"], today=today_str)
                if item["ll_issue_date"]
                else None
            )
            learners.append(item)
        vehicles = [dict(r) for r in conn.execute("SELECT id, label, reg_no FROM vehicles ORDER BY id").fetchall()]
        challans = [
            dict(r)
            for r in conn.execute(
                """
                SELECT ch.*, v.label AS vehicle_label,
                       lu.name AS matched_learner_name, iu.name AS matched_instructor_name
                FROM challans ch
                JOIN vehicles v ON v.id = ch.vehicle_id
                LEFT JOIN lessons les ON les.id = ch.matched_lesson_id
                LEFT JOIN learners l ON l.id = les.learner_id
                LEFT JOIN users lu ON lu.id = l.user_id
                LEFT JOIN users iu ON iu.id = les.instructor_id
                ORDER BY ch.id DESC
                LIMIT 50
                """
            ).fetchall()
        ]
        return {
            "user": g.current_user,
            "learners": learners,
            "vehicles": vehicles,
            "challans": challans,
            "today": today_str,
        }

    @app.route("/rto")
    @require_role("owner", "office_staff")
    def rto_page():
        conn = _get_conn(app)
        try:
            ctx = _rto_context(conn)
        finally:
            conn.close()
        return render_template("rto.html", **ctx), 200

    @app.route("/my/rto")
    @require_role("learner", "parent")
    def my_rto_page():
        today_str = rules.today_ist(_get_clock(app))
        conn = _get_conn(app)
        try:
            lid = rules.get_primary_learner_id_for_user(conn, g.current_user)
            if lid is None:
                return render_template("my_rto.html", user=g.current_user, learner=None, rto_info=None), 200
            learner = conn.execute(
                """
                SELECT l.*, u.name, c.name AS course_name
                FROM learners l
                JOIN users u ON u.id = l.user_id
                JOIN courses c ON c.id = l.course_id
                WHERE l.id = ?
                """,
                (lid,),
            ).fetchone()
            rto_info = (
                rules.ll_expiry_status(learner["ll_issue_date"], today=today_str)
                if learner and learner["ll_issue_date"]
                else None
            )
        finally:
            conn.close()
        return (
            render_template(
                "my_rto.html",
                user=g.current_user,
                learner=dict(learner) if learner else None,
                rto_info=rto_info,
            ),
            200,
        )

    @app.route("/timeline")
    @require_role("owner", "office_staff", "instructor", "learner", "parent")
    def timeline_page():
        conn = _get_conn(app)
        try:
            role = g.current_user["role"]
            if role in ("learner", "parent"):
                lid = rules.get_primary_learner_id_for_user(conn, g.current_user)
                if lid is None:
                    return render_template("timeline.html", user=g.current_user, tl=None, learners=[], is_learner=False), 200
                tl = rules.get_learner_timeline(conn, lid)
                return (
                    render_template(
                        "timeline.html",
                        user=g.current_user,
                        tl=tl,
                        learners=[],
                        is_learner=(role == "learner"),
                    ),
                    200,
                )
            learners = [
                dict(r)
                for r in conn.execute(
                    """
                    SELECT l.id, u.name, c.name AS course_name
                    FROM learners l
                    JOIN users u ON u.id = l.user_id
                    JOIN courses c ON c.id = l.course_id
                    ORDER BY l.id
                    """
                ).fetchall()
            ]
            tl = rules.get_learner_timeline(conn, learners[0]["id"]) if learners else None
        finally:
            conn.close()
        return render_template("timeline.html", user=g.current_user, tl=tl, learners=learners, is_learner=False), 200

    @app.route("/learners/<int:learner_id>/timeline")
    @require_role("owner", "office_staff", "instructor", "learner", "parent")
    def learner_timeline_page(learner_id):
        conn = _get_conn(app)
        try:
            if not rules.can_access_learner(conn, g.current_user, learner_id, allow_staff=True, allow_instructor=True):
                return render_template("error.html", code=403, message="Forbidden."), 403
            tl = rules.get_learner_timeline(conn, learner_id)
            if tl is None:
                return render_template("error.html", code=404, message="Learner not found."), 404
        finally:
            conn.close()
        return (
            render_template(
                "timeline.html",
                user=g.current_user,
                tl=tl,
                learners=[],
                is_learner=(g.current_user["role"] == "learner"),
            ),
            200,
        )

    def _assessments_context(conn):
        requests_list = [
            dict(r)
            for r in conn.execute(
                """
                SELECT ar.*, lu.name AS learner_name, c.name AS course_name,
                       les.lesson_date, les.start_time
                FROM assessment_requests ar
                JOIN learners l ON l.id = ar.learner_id
                JOIN users lu ON lu.id = l.user_id
                JOIN courses c ON c.id = l.course_id
                LEFT JOIN lessons les ON les.id = ar.lesson_id
                ORDER BY CASE WHEN ar.status = 'open' THEN 0 ELSE 1 END, ar.id DESC
                """
            ).fetchall()
        ]
        return {"user": g.current_user, "requests_list": requests_list}

    @app.route("/assessments", methods=["GET", "POST"])
    @require_role("office_staff", "learner")
    def assessments_page():
        if request.method == "POST":
            if g.current_user["role"] != "learner":
                return render_template("error.html", code=403, message="Only learners request assessments."), 403
            data = request.get_json(silent=True) if request.is_json else request.form
            conn = _get_conn(app)
            try:
                lid = rules.get_primary_learner_id_for_user(conn, g.current_user)
                if lid is None:
                    return jsonify({"ok": False, "error": "Learner profile not found"}), 404
                try:
                    raw_les = data.get("lesson_id")
                    lesson_id = _safe_int(data, "lesson_id", "lesson") if raw_les else None
                except ValueError as exc:
                    res = {"ok": False, "status": 400, "error": str(exc)}
                else:
                    res = rules.create_assessment_request(
                        conn,
                        actor_id=g.current_user["id"],
                        learner_id=lid,
                        lesson_id=lesson_id,
                        note=data.get("note", ""),
                        clock=_get_clock(app),
                    )
                if not res["ok"]:
                    if _wants_json():
                        return jsonify(res), res["status"]
                    return _render_form_error(
                        "timeline.html",
                        data,
                        res["error"],
                        error_field="lesson_id" if "lesson" in res["error"].lower() else "note",
                        status=400,
                        user=g.current_user,
                        tl=rules.get_learner_timeline(conn, lid),
                        learners=[],
                        is_learner=True,
                    )
            finally:
                conn.close()
            if _wants_json():
                return jsonify(res), res["status"]
            flash("Assessment requested.", "success")
            return redirect(url_for("timeline_page"))

        # GET /assessments is office_staff only
        if g.current_user["role"] != "office_staff":
            return render_template("error.html", code=403, message="Forbidden."), 403
        conn = _get_conn(app)
        try:
            ctx = _assessments_context(conn)
        finally:
            conn.close()
        return render_template("assessments.html", **ctx), 200

    @app.route("/assessments/<int:request_id>/close", methods=["POST"])
    @require_role("office_staff")
    def close_assessment_route(request_id):
        data = request.get_json(silent=True) if request.is_json else request.form
        conn = _get_conn(app)
        try:
            res = rules.close_assessment_request(
                conn,
                actor_id=g.current_user["id"],
                request_id=request_id,
                office_note=data.get("office_note", ""),
                clock=_get_clock(app),
            )
            if not res["ok"]:
                if _wants_json():
                    return jsonify(res), res["status"]
                return _render_form_error(
                    "assessments.html",
                    data,
                    res["error"],
                    error_field="office_note",
                    status=400,
                    active_form=f"assess_{request_id}",
                    **_assessments_context(conn),
                )
        finally:
            conn.close()
        if _wants_json():
            return jsonify(res), res["status"]
        flash("Assessment request closed.", "success")
        return redirect(url_for("assessments_page"))

    return app


def _learner_lessons_context(conn, app, learner_id, read_only=False, selected_date=None):
    learner = conn.execute(
        """
        SELECT l.*, u.name, c.name AS course_name, c.lesson_minutes, c.vehicle_type
        FROM learners l
        JOIN users u ON u.id = l.user_id
        JOIN courses c ON c.id = l.course_id
        WHERE l.id = ?
        """,
        (learner_id,),
    ).fetchone()
    selected_date = selected_date or request.args.get("date") or rules.today_ist(_get_clock(app))
    female_only = bool(learner["prefer_female_instructor"]) or request.args.get("female_only") in ("1", "true", "yes", "on")
    selected_vehicle_type = (request.args.get("vehicle_type") or "").strip().lower() or None
    if learner["vehicle_type"] is not None or selected_vehicle_type not in ("car", "scooter"):
        selected_vehicle_type = None
    free_slots = (
        rules.find_free_slots(
            conn,
            selected_date,
            learner["course_id"],
            female_only=female_only,
            vehicle_type=selected_vehicle_type,
        )
        if not read_only
        else []
    )
    lessons = [
        dict(r)
        for r in conn.execute(
            """
            SELECT les.*, iu.name AS instructor_name, v.label AS vehicle_label
            FROM lessons les
            JOIN users iu ON iu.id = les.instructor_id
            JOIN vehicles v ON v.id = les.vehicle_id
            WHERE les.learner_id = ?
            ORDER BY les.lesson_date DESC, les.start_time DESC, les.id DESC
            """,
            (learner_id,),
        ).fetchall()
    ]
    return {
        "user": g.current_user,
        "learner": dict(learner),
        "lessons": lessons,
        "free_slots": free_slots,
        "selected_date": selected_date,
        "selected_vehicle_type": selected_vehicle_type,
        "female_only": female_only,
        "read_only": read_only,
    }


def _render_learner_lessons(conn, app, learner_id, read_only=False):
    return render_template("my_lessons.html", **_learner_lessons_context(conn, app, learner_id, read_only=read_only)), 200


app = create_app()


if __name__ == "__main__":
    app.run(debug=False)
