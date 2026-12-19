from functools import wraps

from flask import (
    Flask,
    flash,
    g,
    jsonify,
    redirect,
    render_template,
    request,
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


def _get_nav_links(role):
    """Return role-filtered navigation items (REQ-NAV-01). Only implemented routes are listed."""
    links = [{"label": "Dashboard", "url": "/dashboard"}]
    if role == "owner":
        links.extend(
            [
                {"label": "Calendar", "url": "/calendar"},
                {"label": "Owner", "url": "/owner"},
                {"label": "Staff", "url": "/staff"},
                {"label": "Backups", "url": "/backups"},
            ]
        )
    elif role == "office_staff":
        links.append({"label": "Calendar", "url": "/calendar"})
    elif role == "instructor":
        links.append({"label": "Calendar", "url": "/calendar"})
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
    app.config["MAX_CONTENT_LENGTH"] = config.MAX_UPLOAD_BYTES
    app.config["TESTING"] = testing

    @app.context_processor
    def inject_nav():
        user = g.get("current_user")
        if not user:
            return {"nav_links": []}
        return {"nav_links": _get_nav_links(user["role"])}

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
                "SELECT id, name, phone, password_hash, role FROM users WHERE phone = ?",
                (phone,),
            ).fetchone()
        finally:
            conn.close()

        if user is None or not check_password_hash(user["password_hash"], password):
            if request.is_json:
                return jsonify({"error": "Invalid phone or password"}), 401
            return (
                render_template(
                    "login.html",
                    error="Invalid phone or password.",
                    demo_logins_enabled=app.config["DEMO_LOGINS_ENABLED"],
                    demo_roles=list(app.config["DEMO_ACCOUNTS"].keys()),
                ),
                401,
            )

        session.clear()
        session["user_id"] = user["id"]
        if request.is_json:
            return jsonify({"user_id": user["id"], "role": user["role"]}), 200
        return redirect(url_for("dashboard"))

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
            rules.log_activity(conn, user["id"], "demo_login", f"role={role}")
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
        return render_template("dashboard.html", user=g.current_user), 200

    @app.route("/owner")
    @require_role("owner")
    def owner_home():
        from datetime import date

        month = request.args.get("month") or date.today().isoformat()[:7]
        conn = _get_conn(app)
        try:
            summary = rules.get_owner_monthly_summary(conn, month)
        finally:
            conn.close()
        if request.args.get("format") == "json":
            return jsonify(summary), 200
        return render_template("owner.html", user=g.current_user, summary=summary), 200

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
            res = rules.book_lesson(
                conn,
                actor_id=g.current_user["id"],
                learner_id=int(data["learner_id"]),
                instructor_id=int(data["instructor_id"]),
                vehicle_id=int(data["vehicle_id"]),
                lesson_date=data["lesson_date"],
                start_time=data["start_time"],
                lesson_type=data.get("lesson_type", "driving"),
                prefer_female_only=str(data.get("prefer_female_only", "")).lower() in ("1", "true", "yes"),
            )
        finally:
            conn.close()
        return jsonify(res), res["status"]

    @app.route("/lessons/<int:lesson_id>/cancel", methods=["POST"])
    @require_role("owner", "office_staff", "learner")
    def cancel_lesson_route(lesson_id):
        conn = _get_conn(app)
        try:
            res = rules.cancel_lesson(conn, actor_id=g.current_user["id"], lesson_id=lesson_id)
        finally:
            conn.close()
        return jsonify(res), res["status"]

    @app.route("/vehicles/<int:vehicle_id>/breakdown", methods=["POST"])
    @require_role("owner", "office_staff")
    def vehicle_breakdown_route(vehicle_id):
        data = request.get_json(silent=True) if request.is_json else request.form
        conn = _get_conn(app)
        try:
            res = rules.report_vehicle_breakdown(
                conn,
                actor_id=g.current_user["id"],
                vehicle_id=vehicle_id,
                incident_date=data["incident_date"],
                incident_time=data.get("incident_time", "00:00"),
                notes=data.get("notes", ""),
            )
        finally:
            conn.close()
        return jsonify(res), res["status"]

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
                new_stage=data["stage"],
                ll_number=data.get("ll_number"),
                ll_issue_date=data.get("ll_issue_date"),
                test_date=data.get("test_date"),
            )
        finally:
            conn.close()
        return jsonify(res), res["status"]

    @app.route("/learners/<int:learner_id>/rto")
    @require_role("owner", "office_staff", "instructor", "learner", "parent")
    def learner_rto_route(learner_id):
        conn = _get_conn(app)
        try:
            learner = conn.execute("SELECT * FROM learners WHERE id = ?", (learner_id,)).fetchone()
            if learner is None:
                return jsonify({"error": "Learner not found"}), 404
            if g.current_user["role"] == "learner" and learner["user_id"] != g.current_user["id"]:
                return jsonify({"error": "Forbidden"}), 403
            rto = None
            if learner["ll_issue_date"]:
                rto = rules.ll_expiry_status(learner["ll_issue_date"])
        finally:
            conn.close()
        return jsonify({"learner_id": learner_id, "stage": learner["stage"], "rto": rto}), 200

    @app.route("/challans", methods=["POST"])
    @require_role("owner", "office_staff")
    def record_challan_route():
        data = request.get_json(silent=True) if request.is_json else request.form
        conn = _get_conn(app)
        try:
            res = rules.match_and_record_challan(
                conn,
                actor_id=g.current_user["id"],
                vehicle_id=int(data["vehicle_id"]),
                challan_date=data["challan_date"],
                challan_time=data["challan_time"],
                amount=float(data["amount"]),
            )
        finally:
            conn.close()
        return jsonify(res), res["status"]

    @app.route("/payments", methods=["POST"])
    @require_role("owner", "office_staff")
    def record_payment_route():
        data = request.get_json(silent=True) if request.is_json else request.form
        conn = _get_conn(app)
        try:
            res = rules.record_payment(
                conn,
                actor_id=g.current_user["id"],
                learner_id=int(data["learner_id"]),
                school_fee=float(data.get("school_fee", 0)),
                govt_rto_fee=float(data.get("govt_rto_fee", 0)),
                amount_paid=float(data["amount_paid"]),
                method=data.get("method", "cash"),
                paid_date=data.get("paid_date"),
            )
        finally:
            conn.close()
        return jsonify(res), res["status"]

    @app.route("/learners/<int:learner_id>/payments")
    @require_role("owner", "office_staff", "learner", "parent")
    def learner_payments_route(learner_id):
        conn = _get_conn(app)
        try:
            learner = conn.execute("SELECT id, user_id FROM learners WHERE id = ?", (learner_id,)).fetchone()
            if learner is None:
                return render_template("error.html", code=404, message="Learner not found."), 404
            if g.current_user["role"] == "learner" and learner["user_id"] != g.current_user["id"]:
                return render_template("error.html", code=403, message="You can view only your own payments."), 403
            history = rules.get_learner_payment_history(conn, learner_id)
        finally:
            conn.close()
        if request.args.get("format") == "json":
            return jsonify(history), 200
        return render_template("payments.html", history=history, user=g.current_user), 200

    @app.route("/instructors/<int:instructor_id>/payout")
    @require_role("owner")
    def instructor_payout_route(instructor_id):
        month = request.args.get("month") or rules.today_ist(app.config["CLOCK"])[:7]
        conn = _get_conn(app)
        try:
            res = rules.calculate_instructor_payout(conn, instructor_id, month)
        finally:
            conn.close()
        return jsonify(res), res["status"]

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
                )
                if _wants_json():
                    return jsonify(res), res["status"]
                if res["ok"]:
                    flash(f"Created {res['user']['role']} account for {res['user']['name']}.", "success")
                    return redirect(url_for("staff_page"))
                flash(res["error"], "danger")
                staff_rows = conn.execute(
                    """
                    SELECT id, name, phone, role, gender, hourly_rate
                    FROM users WHERE role IN ('owner', 'office_staff', 'instructor')
                    ORDER BY role, id
                    """
                ).fetchall()
                return (
                    render_template("staff.html", user=g.current_user, staff=[dict(r) for r in staff_rows]),
                    res["status"],
                )

            staff_rows = conn.execute(
                """
                SELECT id, name, phone, role, gender, hourly_rate
                FROM users WHERE role IN ('owner', 'office_staff', 'instructor')
                ORDER BY role, id
                """
            ).fetchall()
        finally:
            conn.close()
        return render_template("staff.html", user=g.current_user, staff=[dict(r) for r in staff_rows]), 200

    @app.route("/backups", methods=["GET", "POST"])
    @require_role("owner")
    def backups_page():
        if request.method == "POST":
            res = rules.create_backup(
                db_path=app.config["DB_PATH"],
                backups_dir=app.config["BACKUPS_DIR"],
                actor_id=g.current_user["id"],
                clock=app.config["CLOCK"],
            )
            if _wants_json():
                return jsonify(res), res["status"]
            flash(f"Backup created: {res['filename']}", "success")
            return redirect(url_for("backups_page"))

        backups = rules.list_backups(app.config["BACKUPS_DIR"])
        if _wants_json():
            return jsonify({"backups": backups}), 200
        return render_template("backups.html", user=g.current_user, backups=backups), 200

    @app.route("/calendar")
    @require_role("owner", "office_staff", "instructor")
    def calendar_page():
        view = request.args.get("view", "day")
        if view not in ("day", "week"):
            view = "day"
        day_str = request.args.get("date") or rules.today_ist(app.config["CLOCK"])
        conn = _get_conn(app)
        try:
            instructors = rules.list_available_instructors(conn)
            if g.current_user["role"] == "instructor":
                selected_id = g.current_user["id"]
            else:
                req_id = request.args.get("instructor_id")
                if req_id and req_id.isdigit():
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
        finally:
            conn.close()

        return (
            render_template(
                "calendar.html",
                user=g.current_user,
                view=view,
                selected_date=day_str,
                instructors=instructors,
                selected_instructor=selected_instructor,
                day_data=day_data,
                week_data=week_data,
            ),
            200,
        )

    @app.route("/calendar/blocks", methods=["POST"])
    @require_role("owner", "office_staff", "instructor")
    def add_calendar_block_route():
        data = request.get_json(silent=True) if request.is_json else request.form
        instructor_id = int(data.get("instructor_id") or g.current_user["id"])
        if g.current_user["role"] == "instructor" and instructor_id != g.current_user["id"]:
            if _wants_json():
                return jsonify({"ok": False, "error": "Forbidden"}), 403
            return render_template("error.html", code=403, message="You can block only your own schedule."), 403

        block_date = data.get("block_date") or rules.today_ist(app.config["CLOCK"])
        start_time = data.get("start_time") or "12:00"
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
            )
        finally:
            conn.close()

        if _wants_json():
            return jsonify(res), res["status"]
        flash(
            f"Added {block_type} block at {start_time}." if res["ok"] else res["error"],
            "success" if res["ok"] else "danger",
        )
        return redirect(url_for("calendar_page", view="day", date=block_date, instructor_id=instructor_id))

    @app.route("/calendar/blocks/<int:block_id>/delete", methods=["POST"])
    @require_role("owner", "office_staff", "instructor")
    def delete_calendar_block_route(block_id):
        limit = g.current_user["id"] if g.current_user["role"] == "instructor" else None
        conn = _get_conn(app)
        try:
            block = conn.execute("SELECT * FROM instructor_blocks WHERE id = ?", (block_id,)).fetchone()
            res = rules.remove_instructor_block(conn, g.current_user["id"], block_id, instructor_id_limit=limit)
        finally:
            conn.close()

        if _wants_json():
            return jsonify(res), res["status"]
        flash("Block removed." if res["ok"] else res["error"], "success" if res["ok"] else "danger")
        if block:
            return redirect(
                url_for("calendar_page", view="day", date=block["block_date"], instructor_id=block["instructor_id"])
            )
        return redirect(url_for("calendar_page"))

    return app


app = create_app()


if __name__ == "__main__":
    app.run(debug=False)
