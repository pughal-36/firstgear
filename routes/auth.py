from flask import Blueprint, current_app, flash, g, jsonify, redirect, render_template, request, session, url_for

import config
import rules
import utils

auth_bp = Blueprint("auth", __name__)


def _role_home_url(role):
    if role == "learner":
        return url_for("learner.timeline_page")
    return url_for("auth.dashboard")


@auth_bp.route("/health")
def health():
    return jsonify({"status": "ok"}), 200


@auth_bp.route("/")
def index():
    user_id = session.get("user_id")
    if user_id:
        conn = utils.get_conn()
        try:
            row = conn.execute(
                "SELECT role FROM users WHERE id = ? AND approval_status = 'approved'",
                (user_id,),
            ).fetchone()
        finally:
            conn.close()
        if row is not None:
            return redirect(_role_home_url(row["role"]))
        session.clear()
    return redirect(url_for("auth.login"))


@auth_bp.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "GET":
        return (
            render_template(
                "login.html",
                error=None,
                demo_logins_enabled=current_app.config["DEMO_LOGINS_ENABLED"],
                demo_roles=list(current_app.config["DEMO_ACCOUNTS"].keys()),
            ),
            200,
        )

    payload, payload_err = utils.get_payload()
    if payload_err is not None:
        return payload_err
    phone = (payload.get("phone") or "").strip()
    password = payload.get("password") or ""

    conn = utils.get_conn()
    try:
        user = conn.execute(
            "SELECT id, name, phone, password_hash, role, approval_status FROM users WHERE phone = ?",
            (phone,),
        ).fetchone()
    finally:
        conn.close()

    if user is None or not utils.verify_password(user["password_hash"], password):
        if request.is_json:
            return jsonify({"error": "Invalid phone or password"}), 401
        return utils.render_form_error(
            "login.html",
            {"phone": phone},
            "Invalid phone or password.",
            error_field="phone",
            status=401,
            demo_logins_enabled=current_app.config["DEMO_LOGINS_ENABLED"],
            demo_roles=list(current_app.config["DEMO_ACCOUNTS"].keys()),
        )

    if user["approval_status"] != "approved":
        msg = (
            "Your account is pending office staff approval."
            if user["approval_status"] == "pending"
            else "Your registration was rejected by office staff."
        )
        if request.is_json:
            return jsonify({"error": msg}), 403
        return utils.render_form_error(
            "login.html",
            {"phone": phone},
            msg,
            error_field="phone",
            status=403,
            demo_logins_enabled=current_app.config["DEMO_LOGINS_ENABLED"],
            demo_roles=list(current_app.config["DEMO_ACCOUNTS"].keys()),
        )

    session.clear()
    session["user_id"] = user["id"]
    if request.is_json:
        return jsonify({"user_id": user["id"], "role": user["role"]}), 200
    return redirect(_role_home_url(user["role"]))


@auth_bp.route("/register", methods=["GET", "POST"])
def register_page():
    conn = utils.get_conn()
    try:
        courses = [dict(r) for r in conn.execute("SELECT * FROM courses ORDER BY id").fetchall()]
        if request.method == "GET":
            return render_template("register.html", error=None, courses=courses), 200

        data, payload_err = utils.get_payload()
        if payload_err is not None:
            return payload_err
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
                    if utils.wants_json():
                        return jsonify({"ok": False, "error": err}), 400
                    return utils.render_form_error(
                        "register.html", data, err, error_field=field, status=400, has_files=True, courses=courses
                    )
                if len(raw_bytes) > config.MAX_UPLOAD_BYTES:
                    err = f"{label} exceeds 5 MB limit."
                    if utils.wants_json():
                        return jsonify({"ok": False, "error": err}), 400
                    return utils.render_form_error(
                        "register.html", data, err, error_field=field, status=400, has_files=True, courses=courses
                    )
                uploaded_docs[field] = (label, fobj.filename, raw_bytes)

        def _truthy(val):
            return str(val or "").strip().lower() in ("1", "true", "yes", "on")

        if role == "learner" and "course_id" in data and not (str(data.get("course_id") or "")).strip():
            err = "Please select a course."
            if utils.wants_json():
                return jsonify({"ok": False, "status": 400, "error": err}), 400
            return utils.render_form_error(
                "register.html", data, err, error_field="course_id", status=400, has_files=True, courses=courses
            )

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
            uploads_dir=current_app.config["UPLOADS_DIR"],
            clock=utils.get_clock(),
        )
        if not res["ok"]:
            if utils.wants_json():
                return jsonify(res), res["status"]
            return utils.render_form_error("register.html", data, res["error"], status=400, has_files=True, courses=courses)
    finally:
        conn.close()

    if utils.wants_json():
        return jsonify(res), res["status"]
    flash("Registration submitted. Please wait for office staff approval before logging in.", "info")
    return redirect(url_for("auth.login"))


@auth_bp.route("/demo-login/<role>", methods=["POST"])
def demo_login(role):
    if not current_app.config["DEMO_LOGINS_ENABLED"]:
        return render_template("error.html", code=404, message="Demo logins are disabled."), 404
    phone = current_app.config["DEMO_ACCOUNTS"].get(role)
    if not phone:
        return render_template("error.html", code=404, message="Unknown demo role."), 404

    conn = utils.get_conn()
    try:
        user = conn.execute(
            "SELECT id, role FROM users WHERE phone = ? AND role = ? AND approval_status = 'approved'",
            (phone, role),
        ).fetchone()
        if user is None:
            return render_template("error.html", code=404, message="Demo account not found."), 404
        rules.log_activity(conn, user["id"], "demo_login", f"role={role}", clock=utils.get_clock())
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()

    session.clear()
    session["user_id"] = user["id"]
    return redirect(_role_home_url(user["role"]))


@auth_bp.route("/logout", methods=["POST"])
def logout():
    session.clear()
    return redirect(url_for("auth.login"))


@auth_bp.route("/dashboard")
@utils.login_required
def dashboard():
    if g.current_user["role"] == "learner":
        return render_template("error.html", code=404, message="Learner dashboard removed."), 404
    session_card = None
    if g.current_user["role"] == "instructor":
        conn = utils.get_conn()
        try:
            session_card = rules.get_instructor_session_card(
                conn, g.current_user["id"], clock=utils.get_clock()
            )
        finally:
            conn.close()
    return render_template("dashboard.html", user=g.current_user, session_card=session_card), 200
