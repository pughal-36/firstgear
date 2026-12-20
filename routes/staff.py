from datetime import datetime

from flask import Blueprint, current_app, flash, g, jsonify, redirect, render_template, request, url_for

import rules
import utils

staff_bp = Blueprint("staff", __name__)


def registrations_context(conn):
    pending_rows = conn.execute(
        """
        SELECT u.id, u.name, u.phone, u.role, u.approval_status,
               l.id AS learner_id, l.learner_code, l.application_no,
               c.name AS course_name,
               l.pickup_address, l.guardian_name, l.guardian_phone,
               l.preferred_vehicle_type,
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
                   l.id AS learner_id, l.learner_code, l.application_no,
                   l.docs_verified, l.ll_verified,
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


def enquiries_context(conn):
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
        "today": rules.today_ist(utils.get_clock()),
    }


def enrol_context(conn):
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


def bookings_context(conn, selected_date=None, req_course=None, female_only=False, req_vehicle_type=None, search_query=""):
    selected_date = utils.safe_query_date(selected_date, rules.today_ist(utils.get_clock()))
    courses = [dict(r) for r in conn.execute("SELECT * FROM courses ORDER BY id").fetchall()]
    clean_query = (search_query or "").strip()
    learners = rules.search_learners(conn, clean_query)
    course_id = int(req_course) if req_course and str(req_course).isdigit() else (courses[0]["id"] if courses else None)
    selected_course = next((c for c in courses if c["id"] == course_id), None)
    is_flexible_course = selected_course is not None and selected_course["vehicle_type"] is None
    selected_vehicle_type = (req_vehicle_type or "").strip().lower() or None
    if not is_flexible_course or selected_vehicle_type not in rules.VALID_VEHICLE_TYPES:
        selected_vehicle_type = None
    elif selected_course["name"] == "Two-Wheeler" and selected_vehicle_type == "car":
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
            SELECT les.*, lu.name AS learner_name, l.learner_code, iu.name AS instructor_name, v.label AS vehicle_label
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
        "search_query": clean_query,
        "courses": courses,
        "learners": learners,
        "instructors": instructors,
        "vehicles": vehicles,
        "free_slots": free_slots,
        "lessons": lessons,
    }


def payments_context(conn):
    learners = [
        dict(r)
        for r in conn.execute(
            """
            SELECT l.id, l.learner_code, l.application_no, u.name, u.phone, c.name AS course_name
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
        "today": rules.today_ist(utils.get_clock()),
        "online_enabled": current_app.config["ONLINE_PAYMENTS_ENABLED"],
    }


def rto_context(conn):
    today_str = rules.today_ist(utils.get_clock())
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
    challans = []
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
    ).fetchall():
        item = dict(r)
        item["multiple_matches"] = []
        if item["matched_lesson_id"] is None:
            overlaps = conn.execute(
                """
                SELECT lu.name AS learner_name, iu.name AS instructor_name
                FROM lessons les
                JOIN learners l ON l.id = les.learner_id
                JOIN users lu ON lu.id = l.user_id
                JOIN users iu ON iu.id = les.instructor_id
                WHERE les.vehicle_id = ? AND les.lesson_date = ?
                  AND les.start_time <= ? AND ? < les.end_time
                  AND les.status IN ('booked', 'completed')
                ORDER BY les.id
                """,
                (item["vehicle_id"], item["challan_date"], item["challan_time"], item["challan_time"]),
            ).fetchall()
            if len(overlaps) > 1:
                item["multiple_matches"] = [dict(m) for m in overlaps]
        challans.append(item)
    return {
        "user": g.current_user,
        "learners": learners,
        "vehicles": vehicles,
        "challans": challans,
        "today": today_str,
    }


def _demo_clock_context():
    now_val = rules.now_ist(utils.get_clock())
    return {
        "user": g.current_user,
        "demo_clock": current_app.config["DEMO_CLOCK_ISO"],
        "current_date": now_val.strftime("%Y-%m-%d"),
        "current_time": now_val.strftime("%H:%M"),
    }


@staff_bp.route("/registrations")
@utils.role_required("office_staff")
def registrations_page():
    conn = utils.get_conn()
    try:
        ctx = registrations_context(conn)
    finally:
        conn.close()
    return render_template("registrations.html", **ctx), 200


@staff_bp.route("/registrations/<int:user_id>/review", methods=["POST"])
@utils.role_required("office_staff")
def review_registration_route(user_id):
    data, payload_err = utils.get_payload()
    if payload_err is not None:
        return payload_err

    def _truthy(val):
        return str(val or "").strip().lower() in ("1", "true", "yes", "on")

    conn = utils.get_conn()
    try:
        try:
            inst_raw = data.get("assigned_instructor_id")
            assigned_instructor_id = utils.safe_int(data, "assigned_instructor_id", "instructor") if inst_raw else None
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
                clock=utils.get_clock(),
            )
        if not res["ok"]:
            if utils.wants_json():
                return jsonify(res), res["status"]
            err_field = "assigned_instructor_id" if "instructor" in res["error"].lower() else None
            return utils.render_form_error(
                "registrations.html",
                data,
                res["error"],
                error_field=err_field,
                status=400,
                active_form=f"review_{user_id}",
                **registrations_context(conn),
            )
    finally:
        conn.close()
    if utils.wants_json():
        return jsonify(res), res["status"]
    flash(f"Registration {data.get('decision')}.", "success")
    return redirect(url_for("staff.registrations_page"))


@staff_bp.route("/learners/<int:learner_id>/assign-instructor", methods=["POST"])
@utils.role_required("office_staff", "owner")
def assign_instructor_route(learner_id):
    data, payload_err = utils.get_payload()
    if payload_err is not None:
        return payload_err
    conn = utils.get_conn()
    try:
        try:
            instructor_id = utils.safe_int(data, "instructor_id", "instructor")
        except ValueError as exc:
            res = {"ok": False, "status": 400, "error": str(exc)}
        else:
            res = rules.assign_learner_instructor(
                conn,
                actor_id=g.current_user["id"],
                learner_id=learner_id,
                instructor_id=instructor_id,
                clock=utils.get_clock(),
            )
        if not res["ok"]:
            if utils.wants_json():
                return jsonify(res), res["status"]
            if g.current_user["role"] == "office_staff":
                return utils.render_form_error(
                    "registrations.html",
                    data,
                    res["error"],
                    error_field="instructor_id",
                    status=400,
                    active_form=f"assign_{learner_id}",
                    **registrations_context(conn),
                )
            return utils.render_form_error(
                "enrol.html",
                data,
                res["error"],
                error_field="instructor_id",
                status=400,
                **enrol_context(conn),
            )
    finally:
        conn.close()
    if utils.wants_json():
        return jsonify(res), res["status"]
    flash("Instructor assigned.", "success")
    return redirect(url_for("staff.registrations_page" if g.current_user["role"] == "office_staff" else "staff.enrol_page"))


@staff_bp.route("/enquiries", methods=["GET", "POST"])
@utils.role_required("owner", "office_staff")
def enquiries_page():
    conn = utils.get_conn()
    try:
        if request.method == "POST":
            data, payload_err = utils.get_payload()
            if payload_err is not None:
                return payload_err
            res = rules.create_enquiry(
                conn,
                actor_id=g.current_user["id"],
                name=data.get("name"),
                phone=data.get("phone"),
                source=data.get("source"),
                interest=data.get("interest"),
                clock=utils.get_clock(),
            )
            if utils.wants_json():
                return jsonify(res), res["status"]
            if res["ok"]:
                flash("Enquiry logged.", "success")
                return redirect(url_for("staff.enquiries_page"))
            return utils.render_form_error(
                "enquiries.html",
                data,
                res["error"],
                status=400,
                active_form="enquiry_add",
                **enquiries_context(conn),
            )
        ctx = enquiries_context(conn)
    finally:
        conn.close()
    return render_template("enquiries.html", **ctx), 200


@staff_bp.route("/enquiries/<int:enquiry_id>/status", methods=["POST"])
@utils.role_required("owner", "office_staff")
def update_enquiry_status_route(enquiry_id):
    data, payload_err = utils.get_payload()
    if payload_err is not None:
        return payload_err
    conn = utils.get_conn()
    try:
        res = rules.update_enquiry_status(
            conn,
            g.current_user["id"],
            enquiry_id,
            data.get("status"),
            clock=utils.get_clock(),
        )
        if not res["ok"]:
            if utils.wants_json():
                return jsonify(res), res["status"]
            return utils.render_form_error(
                "enquiries.html",
                data,
                res["error"],
                error_field="status",
                status=400,
                active_form=f"enquiry_status_{enquiry_id}",
                **enquiries_context(conn),
            )
    finally:
        conn.close()
    if utils.wants_json():
        return jsonify(res), res["status"]
    flash("Enquiry status updated.", "success")
    return redirect(url_for("staff.enquiries_page"))


@staff_bp.route("/enquiries/<int:enquiry_id>/trial", methods=["POST"])
@utils.role_required("owner", "office_staff")
def book_enquiry_trial_route(enquiry_id):
    data, payload_err = utils.get_payload()
    if payload_err is not None:
        return payload_err
    conn = utils.get_conn()
    try:
        try:
            course_id = utils.safe_int(data, "course_id", "course")
            instructor_id = utils.safe_int(data, "instructor_id", "instructor")
            vehicle_id = utils.safe_int(data, "vehicle_id", "vehicle")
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
                clock=utils.get_clock(),
            )
        if not res["ok"]:
            if utils.wants_json():
                return jsonify(res), res["status"]
            return utils.render_form_error(
                "enquiries.html",
                data,
                res["error"],
                status=400,
                active_form=f"enquiry_trial_{enquiry_id}",
                **enquiries_context(conn),
            )
    finally:
        conn.close()
    if utils.wants_json():
        return jsonify(res), res["status"]
    if res.get("generated_password"):
        flash(f"Trial lesson booked. Temporary password (shown once): {res['generated_password']}", "success")
    else:
        flash("Trial lesson booked.", "success")
    return redirect(url_for("staff.enquiries_page"))


@staff_bp.route("/enrol", methods=["GET", "POST"])
@utils.role_required("office_staff")
def enrol_page():
    conn = utils.get_conn()
    try:
        if request.method == "POST":
            data, payload_err = utils.get_payload()
            if payload_err is not None:
                return payload_err
            try:
                course_id = utils.safe_int(data, "course_id", "course")
                raw_enq = (str(data.get("enquiry_id") or "")).strip()
                enquiry_id = utils.safe_int(data, "enquiry_id", "enquiry") if raw_enq else None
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
                    enquiry_id=enquiry_id,
                    clock=utils.get_clock(),
                )
            if utils.wants_json():
                return jsonify(res), res["status"]
            if res["ok"]:
                if res.get("generated_password"):
                    flash(f"Learner enrolled successfully. Temporary password (shown once): {res['generated_password']}", "success")
                else:
                    flash("Learner enrolled successfully.", "success")
                return redirect(url_for("learner.learner_documents_page", learner_id=res["learner"]["id"]))
            return utils.render_form_error(
                "enrol.html",
                data,
                res["error"],
                status=400,
                active_form="enrol",
                **enrol_context(conn),
            )
        ctx = enrol_context(conn)
    finally:
        conn.close()
    return render_template("enrol.html", **ctx), 200


@staff_bp.route("/guardians", methods=["POST"])
@utils.role_required("owner", "office_staff")
def link_guardian_route():
    data, payload_err = utils.get_payload()
    if payload_err is not None:
        return payload_err
    conn = utils.get_conn()
    try:
        try:
            parent_user_id = utils.safe_int(data, "parent_user_id", "parent")
            learner_id = utils.safe_int(data, "learner_id", "learner")
        except ValueError as exc:
            res = {"ok": False, "status": 400, "error": str(exc)}
        else:
            res = rules.link_guardian(
                conn,
                actor_id=g.current_user["id"],
                parent_user_id=parent_user_id,
                learner_id=learner_id,
                clock=utils.get_clock(),
            )
        if not res["ok"]:
            if utils.wants_json():
                return jsonify(res), res["status"]
            return utils.render_form_error(
                "enrol.html",
                data,
                res["error"],
                error_field="learner_id" if "learner" in res["error"].lower() else "parent_user_id",
                status=400,
                active_form="guardian",
                **enrol_context(conn),
            )
    finally:
        conn.close()
    if utils.wants_json():
        return jsonify(res), res["status"]
    flash("Guardian linked.", "success")
    return redirect(url_for("staff.enrol_page"))


@staff_bp.route("/bookings", methods=["GET", "POST"])
@utils.role_required("owner", "office_staff")
def bookings_page():
    conn = utils.get_conn()
    try:
        if request.method == "POST":
            data, payload_err = utils.get_payload()
            if payload_err is not None:
                return payload_err
            try:
                learner_id = utils.safe_int(data, "learner_id", "learner")
                instructor_id = utils.safe_int(data, "instructor_id", "instructor")
                vehicle_id = utils.safe_int(data, "vehicle_id", "vehicle")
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
                    lesson_type=(data.get("lesson_type") or "").strip() or None,
                    prefer_female_only=str(data.get("prefer_female_only", "")).lower() in ("1", "true", "yes"),
                    clock=utils.get_clock(),
                )
            if utils.wants_json():
                return jsonify(res), res["status"]
            if res["ok"]:
                extra = f" (Extra lesson fee ₹{int(res['extra_fee'])})" if res.get("extra_fee") else ""
                flash(
                    f"Booked {res['lesson']['lesson_date']} {res['lesson']['start_time']}-{res['lesson']['end_time']}{extra}.",
                    "success",
                )
                return redirect(url_for("staff.bookings_page", date=data.get("lesson_date")))
            return utils.render_form_error(
                "bookings.html",
                data,
                res["error"],
                status=400,
                active_form=(f"quick_{data.get('slot_idx')}" if data.get("slot_idx") is not None else "manual_booking"),
                **bookings_context(
                    conn,
                    selected_date=data.get("lesson_date") or rules.today_ist(utils.get_clock()),
                    req_course=data.get("course_id"),
                    female_only=str(data.get("prefer_female_only", "")).lower() in ("1", "true", "yes", "on"),
                    req_vehicle_type=data.get("vehicle_type"),
                ),
            )

        ctx = bookings_context(
            conn,
            selected_date=request.args.get("date"),
            req_course=request.args.get("course_id"),
            female_only=request.args.get("female_only") in ("1", "true", "yes", "on"),
            req_vehicle_type=request.args.get("vehicle_type"),
            search_query=request.args.get("q", ""),
        )
    finally:
        conn.close()
    return render_template("bookings.html", **ctx), 200


@staff_bp.route("/lessons", methods=["POST"])
@utils.role_required("owner", "office_staff", "learner")
def create_lesson():
    from routes.learner import learner_lessons_context

    data, payload_err = utils.get_payload()
    if payload_err is not None:
        return payload_err
    conn = utils.get_conn()
    try:
        try:
            learner_id = utils.safe_int(data, "learner_id", "learner")
            if g.current_user["role"] == "learner":
                own_id = rules.get_primary_learner_id_for_user(conn, g.current_user)
                if learner_id != own_id:
                    if utils.wants_json():
                        return jsonify({"ok": False, "error": "Forbidden"}), 403
                    return render_template("error.html", code=403, message="Forbidden."), 403
            instructor_id = utils.safe_int(data, "instructor_id", "instructor")
            vehicle_id = utils.safe_int(data, "vehicle_id", "vehicle")
        except ValueError as exc:
            res = {"ok": False, "status": 400, "error": str(exc)}
            learner_id = (
                rules.get_primary_learner_id_for_user(conn, g.current_user)
                if g.current_user["role"] == "learner"
                else None
            )
        else:
            res = rules.book_lesson(
                conn,
                actor_id=g.current_user["id"],
                learner_id=learner_id,
                instructor_id=instructor_id,
                vehicle_id=vehicle_id,
                lesson_date=(data.get("lesson_date") or "").strip(),
                start_time=(data.get("start_time") or "").strip(),
                lesson_type=(data.get("lesson_type") or "").strip() or None,
                prefer_female_only=str(data.get("prefer_female_only", "")).lower() in ("1", "true", "yes"),
                clock=utils.get_clock(),
            )
        if not res["ok"]:
            if utils.wants_json():
                return jsonify(res), res["status"]
            if g.current_user["role"] == "learner" and learner_id:
                return utils.render_form_error(
                    "my_lessons.html",
                    data,
                    res["error"],
                    status=400,
                    **learner_lessons_context(conn, learner_id),
                )
            return utils.render_form_error(
                "bookings.html",
                data,
                res["error"],
                status=400,
                active_form=(f"quick_{data.get('slot_idx')}" if data.get("slot_idx") is not None else "manual_booking"),
                **bookings_context(
                    conn,
                    selected_date=data.get("lesson_date") or rules.today_ist(utils.get_clock()),
                    req_course=data.get("course_id"),
                    female_only=str(data.get("prefer_female_only", "")).lower() in ("1", "true", "yes", "on"),
                    req_vehicle_type=data.get("vehicle_type"),
                ),
            )
    finally:
        conn.close()
    if utils.wants_json():
        return jsonify(res), res["status"]
    flash("Lesson booked.", "success")
    return redirect(url_for("learner.my_lessons_page" if g.current_user["role"] == "learner" else "staff.bookings_page"))


@staff_bp.route("/payments", methods=["GET", "POST"])
@utils.role_required("office_staff")
def record_payment_route():
    conn = utils.get_conn()
    try:
        if request.method == "POST":
            data, payload_err = utils.get_payload()
            if payload_err is not None:
                return payload_err

            def _read_paise(paise_key, rupee_key, err_label, default_zero=True):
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
                    raise ValueError(f"Invalid {err_label} amount")
                try:
                    return rules.to_paise(raw_r)
                except Exception as exc:
                    raise ValueError(f"Invalid {err_label} amount") from exc

            try:
                learner_id = utils.safe_int(data, "learner_id", "learner")
                school_paise = _read_paise("school_fee_paise", "school_fee", "school fee", default_zero=True)
                govt_paise = _read_paise("govt_rto_fee_paise", "govt_rto_fee", "govt RTO fee", default_zero=True)
                paid_paise = _read_paise("amount_paid_paise", "amount_paid", "amount paid", default_zero=False)
            except Exception as exc:
                if utils.wants_json():
                    return jsonify({"ok": False, "status": 400, "error": str(exc)}), 400
                return utils.render_form_error(
                    "payments_manage.html",
                    data,
                    str(exc),
                    error_field=utils.infer_error_field(str(exc)) or "amount_paid",
                    status=400,
                    **payments_context(conn),
                )

            res = rules.record_payment(
                conn,
                actor_id=g.current_user["id"],
                learner_id=learner_id,
                school_fee_paise=school_paise,
                govt_rto_fee_paise=govt_paise,
                amount_paid_paise=paid_paise,
                method=data.get("method", "cash"),
                paid_date=data.get("paid_date") or None,
                clock=utils.get_clock(),
            )
            if utils.wants_json():
                return jsonify(res), res["status"]
            if res["ok"]:
                flash(f"Recorded receipt {res['payment']['receipt_no']}.", "success")
                return redirect(url_for("staff.record_payment_route"))
            return utils.render_form_error("payments_manage.html", data, res["error"], status=400, **payments_context(conn))

        ctx = payments_context(conn)
    finally:
        conn.close()
    return render_template("payments_manage.html", **ctx), 200


def _reschedule_queue_context(conn):
    return {
        "user": g.current_user,
        "queue": rules.list_needs_reschedule_lessons(conn),
        "instructors": rules.list_available_instructors(conn),
        "vehicles": [dict(r) for r in conn.execute("SELECT * FROM vehicles WHERE status = 'active' ORDER BY id").fetchall()],
        "today": rules.today_ist(utils.get_clock()),
    }


@staff_bp.route("/income-reports")
@utils.role_required("office_staff")
def income_reports_page():
    d_from = request.args.get("date_from", "")
    d_to = request.args.get("date_to", "")
    method = request.args.get("method", "")
    conn = utils.get_conn()
    try:
        res = rules.get_office_income_report(conn, date_from=d_from, date_to=d_to, method=method)
    finally:
        conn.close()
    if not res["ok"]:
        return utils.render_form_error(
            "income_reports.html",
            {"date_from": d_from, "date_to": d_to, "method": method},
            res["error"],
            error_field="date_from" if "from" in res["error"].lower() else ("date_to" if "to date" in res["error"].lower() else "method"),
            status=400,
            user=g.current_user,
            report=None,
            methods=rules.METHOD_LABELS,
        )
    return (
        render_template(
            "income_reports.html",
            user=g.current_user,
            report=res,
            form_data=res["filters"],
            methods=rules.METHOD_LABELS,
        ),
        200,
    )


@staff_bp.route("/reschedule-queue")
@utils.role_required("office_staff")
def reschedule_queue_page():
    conn = utils.get_conn()
    try:
        ctx = _reschedule_queue_context(conn)
    finally:
        conn.close()
    return render_template("reschedule_queue.html", **ctx), 200


@staff_bp.route("/reschedule-queue/<int:lesson_id>/rebook", methods=["POST"])
@utils.role_required("office_staff")
def rebook_reschedule_route(lesson_id):
    data, payload_err = utils.get_payload()
    if payload_err is not None:
        return payload_err
    conn = utils.get_conn()
    try:
        try:
            instructor_id = utils.safe_int(data, "instructor_id", "instructor")
            vehicle_id = utils.safe_int(data, "vehicle_id", "vehicle")
        except ValueError as exc:
            res = {"ok": False, "status": 400, "error": str(exc)}
        else:
            res = rules.rebook_reschedule_lesson(
                conn,
                actor_id=g.current_user["id"],
                lesson_id=lesson_id,
                instructor_id=instructor_id,
                vehicle_id=vehicle_id,
                lesson_date=(data.get("lesson_date") or "").strip(),
                start_time=(data.get("start_time") or "").strip(),
                clock=utils.get_clock(),
            )
        if not res["ok"]:
            if utils.wants_json():
                return jsonify(res), res["status"]
            return utils.render_form_error(
                "reschedule_queue.html",
                data,
                res["error"],
                status=400,
                active_form=f"rebook_{lesson_id}",
                **_reschedule_queue_context(conn),
            )
    finally:
        conn.close()
    if utils.wants_json():
        return jsonify(res), res["status"]
    flash("Lesson rebooked cleanly.", "success")
    return redirect(url_for("staff.reschedule_queue_page"))


@staff_bp.route("/reminders")
@utils.role_required("office_staff")
def reminders_page():
    today_str = utils.safe_query_date(request.args.get("today"), rules.today_ist(utils.get_clock()))
    conn = utils.get_conn()
    try:
        data = rules.get_reminders(conn, today=today_str)
    finally:
        conn.close()
    return render_template("reminders.html", user=g.current_user, reminders=data), 200


@staff_bp.route("/rto")
@utils.role_required("owner", "office_staff")
def rto_page():
    conn = utils.get_conn()
    try:
        ctx = rto_context(conn)
    finally:
        conn.close()
    return render_template("rto.html", **ctx), 200


@staff_bp.route("/learners/<int:learner_id>/stage", methods=["POST"])
@utils.role_required("owner", "office_staff")
def update_learner_stage_route(learner_id):
    data, payload_err = utils.get_payload()
    if payload_err is not None:
        return payload_err
    conn = utils.get_conn()
    try:
        res = rules.advance_rto_stage(
            conn,
            actor_id=g.current_user["id"],
            learner_id=learner_id,
            new_stage=data.get("stage"),
            ll_number=data.get("ll_number") or None,
            ll_issue_date=data.get("ll_issue_date") or None,
            test_date=data.get("test_date") or None,
            clock=utils.get_clock(),
        )
        if not res["ok"]:
            if utils.wants_json():
                return jsonify(res), res["status"]
            return utils.render_form_error(
                "rto.html",
                data,
                res["error"],
                error_field=utils.infer_error_field(res["error"]) or "stage",
                status=400,
                active_form=f"stage_{learner_id}",
                **rto_context(conn),
            )
    finally:
        conn.close()
    if utils.wants_json():
        return jsonify(res), res["status"]
    flash("RTO stage updated.", "success")
    return redirect(url_for("staff.rto_page"))


@staff_bp.route("/instructors")
@utils.role_required("owner", "office_staff", "learner")
def instructors_list():
    female_only = request.args.get("female_only") in ("1", "true", "yes")
    conn = utils.get_conn()
    try:
        instructors = rules.list_available_instructors(conn, female_only=female_only)
    finally:
        conn.close()
    return jsonify({"instructors": instructors}), 200


@staff_bp.route("/demo-clock", methods=["GET", "POST"])
@utils.role_required("owner", "office_staff")
def demo_clock_page():
    if not current_app.config["DEMO_LOGINS_ENABLED"]:
        return render_template("error.html", code=404, message="Demo clock is disabled."), 404
    if request.method == "POST":
        data, payload_err = utils.get_payload()
        if payload_err is not None:
            return payload_err
        d_str = (data.get("date") or "").strip()
        t_str = (data.get("time") or "").strip()
        try:
            dt = datetime.strptime(f"{d_str} {t_str}", "%Y-%m-%d %H:%M").replace(tzinfo=rules.IST)
        except ValueError:
            if utils.wants_json():
                return jsonify({"ok": False, "error": "Invalid date or time"}), 409
            return utils.render_form_error(
                "demo_clock.html",
                data,
                "Invalid date or time.",
                error_field="date",
                status=400,
                **_demo_clock_context(),
            )
        current_app.config["DEMO_CLOCK_ISO"] = dt.isoformat()
        conn = utils.get_conn()
        try:
            rules.log_activity(
                conn,
                g.current_user["id"],
                "set_demo_clock",
                f"clock={current_app.config['DEMO_CLOCK_ISO']}",
                clock=utils.get_clock(),
            )
            conn.commit()
        finally:
            conn.close()
        if utils.wants_json():
            return jsonify({"ok": True, "demo_clock": current_app.config["DEMO_CLOCK_ISO"]}), 200
        flash(f"Demo clock set to {current_app.config['DEMO_CLOCK_ISO']}.", "info")
        return redirect(url_for("staff.demo_clock_page"))

    return render_template("demo_clock.html", **_demo_clock_context()), 200


@staff_bp.route("/demo-clock/reset", methods=["POST"])
@utils.role_required("owner", "office_staff")
def demo_clock_reset():
    if not current_app.config["DEMO_LOGINS_ENABLED"]:
        return render_template("error.html", code=404, message="Demo clock is disabled."), 404
    current_app.config["DEMO_CLOCK_ISO"] = None
    conn = utils.get_conn()
    try:
        rules.log_activity(conn, g.current_user["id"], "reset_demo_clock", "clock=real", clock=utils.get_clock())
        conn.commit()
    finally:
        conn.close()
    if utils.wants_json():
        return jsonify({"ok": True, "demo_clock": None}), 200
    flash("Demo clock reset to real Asia/Kolkata time.", "success")
    return redirect(url_for("staff.demo_clock_page"))
