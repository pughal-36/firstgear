from pathlib import Path

from flask import Blueprint, current_app, flash, g, jsonify, redirect, render_template, request, send_file, url_for

import rules
import utils

learner_bp = Blueprint("learner", __name__)


def documents_context(conn, learner_id):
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


def learner_lessons_context(conn, learner_id, read_only=False, selected_date=None):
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
    selected_date = utils.safe_query_date(
        selected_date or request.args.get("date"), rules.today_ist(utils.get_clock())
    )
    female_only = bool(learner["prefer_female_instructor"]) or request.args.get("female_only") in ("1", "true", "yes", "on")
    selected_vehicle_type = (request.args.get("vehicle_type") or "").strip().lower() or None
    if learner["course_name"] == "Refresher":
        if selected_vehicle_type not in rules.VALID_VEHICLE_TYPES:
            selected_vehicle_type = None
    elif learner["course_name"] == "Two-Wheeler":
        selected_vehicle_type = learner["preferred_vehicle_type"]
    else:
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


def render_learner_lessons(conn, learner_id, read_only=False):
    return render_template("my_lessons.html", **learner_lessons_context(conn, learner_id, read_only=read_only)), 200


def instructor_progress_context(conn, instructor_id):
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


def staff_progress_context(conn):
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


@learner_bp.route("/timeline")
@utils.role_required("owner", "office_staff", "instructor", "learner", "parent")
def timeline_page():
    conn = utils.get_conn()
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


@learner_bp.route("/learners/<int:learner_id>/timeline")
@utils.role_required("owner", "office_staff", "instructor", "learner", "parent")
def learner_timeline_page(learner_id):
    conn = utils.get_conn()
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


@learner_bp.route("/my/lessons")
@utils.role_required("learner", "parent")
def my_lessons_page():
    conn = utils.get_conn()
    try:
        learner_id = rules.get_primary_learner_id_for_user(conn, g.current_user)
        if learner_id is None:
            return (
                render_template(
                    "my_lessons.html",
                    user=g.current_user,
                    learner=None,
                    lessons=[],
                    free_slots=[],
                    selected_date=rules.today_ist(utils.get_clock()),
                    read_only=True,
                ),
                200,
            )
        return render_learner_lessons(conn, learner_id, read_only=(g.current_user["role"] == "parent"))
    finally:
        conn.close()


@learner_bp.route("/learners/<int:learner_id>/lessons")
@utils.role_required("owner", "office_staff", "learner", "parent")
def learner_lessons_page(learner_id):
    conn = utils.get_conn()
    try:
        if not rules.can_access_learner(conn, g.current_user, learner_id):
            return render_template("error.html", code=403, message="Forbidden."), 403
        learner_exists = conn.execute("SELECT id FROM learners WHERE id = ?", (learner_id,)).fetchone()
        if learner_exists is None:
            return render_template("error.html", code=404, message="Learner not found."), 404
        return render_learner_lessons(conn, learner_id, read_only=(g.current_user["role"] == "parent"))
    finally:
        conn.close()


@learner_bp.route("/my/lessons/book", methods=["POST"])
@utils.role_required("learner")
def learner_book_own_lesson():
    data, payload_err = utils.get_payload()
    if payload_err is not None:
        return payload_err
    conn = utils.get_conn()
    try:
        learner_id = rules.get_primary_learner_id_for_user(conn, g.current_user)
        if learner_id is None:
            if utils.wants_json():
                return jsonify({"ok": False, "error": "Learner profile not found"}), 404
            return render_template("error.html", code=404, message="Learner profile not found."), 404
        try:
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
                lesson_type=data.get("lesson_type", "driving"),
                prefer_female_only=str(data.get("prefer_female_only", "")).lower() in ("1", "true", "yes"),
                clock=utils.get_clock(),
            )
        if not res["ok"]:
            if utils.wants_json():
                return jsonify(res), res["status"]
            return utils.render_form_error(
                "my_lessons.html",
                data,
                res["error"],
                status=400,
                **learner_lessons_context(conn, learner_id, selected_date=data.get("lesson_date")),
            )
    finally:
        conn.close()
    if utils.wants_json():
        return jsonify(res), res["status"]
    flash("Lesson booked.", "success")
    return redirect(url_for("learner.my_lessons_page", date=data.get("lesson_date")))


@learner_bp.route("/lessons/<int:lesson_id>/move", methods=["POST"])
@utils.role_required("owner", "office_staff", "learner")
def move_lesson_route(lesson_id):
    from routes.staff import bookings_context

    data, payload_err = utils.get_payload()
    if payload_err is not None:
        return payload_err
    conn = utils.get_conn()
    try:
        learner_limit = (
            rules.get_primary_learner_id_for_user(conn, g.current_user)
            if g.current_user["role"] == "learner"
            else None
        )
        try:
            inst_raw = data.get("new_instructor_id")
            veh_raw = data.get("new_vehicle_id")
            new_instructor_id = utils.safe_int(data, "new_instructor_id", "instructor") if inst_raw else None
            new_vehicle_id = utils.safe_int(data, "new_vehicle_id", "vehicle") if veh_raw else None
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
                clock=utils.get_clock(),
            )
        if not res["ok"]:
            if utils.wants_json():
                return jsonify(res), res["status"]
            if g.current_user["role"] == "learner" and learner_limit:
                return utils.render_form_error(
                    "my_lessons.html",
                    data,
                    res["error"],
                    error_field="start_time",
                    status=400,
                    active_form=f"move_{lesson_id}",
                    **learner_lessons_context(conn, learner_limit),
                )
            return utils.render_form_error(
                "bookings.html",
                data,
                res["error"],
                error_field="start_time",
                status=400,
                active_form=f"move_{lesson_id}",
                **bookings_context(conn),
            )
    finally:
        conn.close()
    if utils.wants_json():
        return jsonify(res), res["status"]
    flash("Lesson moved.", "success")
    return redirect(url_for("learner.my_lessons_page" if g.current_user["role"] == "learner" else "staff.bookings_page"))


@learner_bp.route("/lessons/<int:lesson_id>/cancel", methods=["POST"])
@utils.role_required("owner", "office_staff", "learner")
def cancel_lesson_route(lesson_id):
    from routes.staff import bookings_context

    conn = utils.get_conn()
    try:
        own_id = rules.get_primary_learner_id_for_user(conn, g.current_user) if g.current_user["role"] == "learner" else None
        if g.current_user["role"] == "learner":
            lesson = conn.execute("SELECT learner_id FROM lessons WHERE id = ?", (lesson_id,)).fetchone()
            if lesson is None:
                if utils.wants_json():
                    return jsonify({"ok": False, "error": "Lesson not found"}), 404
                return render_template("error.html", code=404, message="Lesson not found."), 404
            if lesson["learner_id"] != own_id:
                if utils.wants_json():
                    return jsonify({"ok": False, "error": "Forbidden"}), 403
                return render_template("error.html", code=403, message="Forbidden."), 403
        res = rules.cancel_lesson(conn, actor_id=g.current_user["id"], lesson_id=lesson_id, clock=utils.get_clock())
        if not res["ok"]:
            if utils.wants_json():
                return jsonify(res), res["status"]
            if g.current_user["role"] == "learner" and own_id:
                return utils.render_form_error(
                    "my_lessons.html",
                    request.form,
                    res["error"],
                    status=400,
                    **learner_lessons_context(conn, own_id),
                )
            return utils.render_form_error(
                "bookings.html",
                request.form,
                res["error"],
                status=400,
                active_form=f"cancel_{lesson_id}",
                **bookings_context(conn),
            )
    finally:
        conn.close()
    if utils.wants_json():
        return jsonify(res), res["status"]
    label = "cancelled (slot freed & lesson restored)" if res["restored"] else "cancelled late (slot kept)"
    flash(f"Lesson {label}.", "info")
    return redirect(url_for("learner.my_lessons_page" if g.current_user["role"] == "learner" else "staff.bookings_page"))


@learner_bp.route("/my/documents")
@utils.role_required("learner")
def my_documents_page():
    conn = utils.get_conn()
    try:
        learner_id = rules.get_primary_learner_id_for_user(conn, g.current_user)
    finally:
        conn.close()
    if learner_id is None:
        return render_template("error.html", code=404, message="Learner profile not found."), 404
    return redirect(url_for("learner.learner_documents_page", learner_id=learner_id))


@learner_bp.route("/learners/<int:learner_id>/documents", methods=["GET", "POST"])
@utils.role_required("owner", "office_staff", "learner")
def learner_documents_page(learner_id):
    conn = utils.get_conn()
    try:
        learner, docs = documents_context(conn, learner_id)
        if learner is None:
            return render_template("error.html", code=404, message="Learner not found."), 404
        if not rules.can_access_learner(conn, g.current_user, learner_id, allow_staff=True, allow_instructor=False):
            return render_template("error.html", code=403, message="Forbidden."), 403

        if request.method == "POST":
            doc_type = request.form.get("doc_type") or ""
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
                    uploads_dir=current_app.config["UPLOADS_DIR"],
                    clock=utils.get_clock(),
                )
            if utils.wants_json():
                return jsonify(res), res["status"]
            if res["ok"]:
                flash("Document uploaded.", "success")
                return redirect(url_for("learner.learner_documents_page", learner_id=learner_id))
            return utils.render_form_error(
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


@learner_bp.route("/documents/<int:doc_id>/file")
@utils.role_required("owner", "office_staff", "learner")
def download_document_file(doc_id):
    conn = utils.get_conn()
    try:
        doc = conn.execute("SELECT * FROM learner_documents WHERE id = ?", (doc_id,)).fetchone()
        if doc is None:
            return render_template("error.html", code=404, message="Document not found."), 404
        if not rules.can_access_learner(conn, g.current_user, doc["learner_id"], allow_staff=True, allow_instructor=False):
            return render_template("error.html", code=403, message="Forbidden."), 403
    finally:
        conn.close()

    uploads_root = Path(current_app.config["UPLOADS_DIR"]).resolve()
    full_path = (uploads_root / doc["file_path"]).resolve()
    if not full_path.is_relative_to(uploads_root):
        return render_template("error.html", code=403, message="Forbidden."), 403
    if not full_path.exists():
        return render_template("error.html", code=404, message="File missing on disk."), 404
    resp = send_file(full_path, as_attachment=full_path.suffix.lower() == ".pdf")
    resp.headers["X-Content-Type-Options"] = "nosniff"
    return resp


@learner_bp.route("/learners/<int:learner_id>/signature", methods=["POST"])
@utils.role_required("owner", "office_staff", "learner")
def save_signature_route(learner_id):
    data, payload_err = utils.get_payload()
    if payload_err is not None:
        return payload_err
    conn = utils.get_conn()
    try:
        if not rules.can_access_learner(conn, g.current_user, learner_id, allow_staff=True, allow_instructor=False):
            return render_template("error.html", code=403, message="Forbidden."), 403
        res = rules.save_learner_signature(
            conn,
            actor_id=g.current_user["id"],
            learner_id=learner_id,
            data_url=data.get("signature_data"),
            uploads_dir=current_app.config["UPLOADS_DIR"],
            clock=utils.get_clock(),
        )
        if not res["ok"]:
            if utils.wants_json():
                return jsonify(res), res["status"]
            learner, docs = documents_context(conn, learner_id)
            if learner is None:
                return render_template("error.html", code=404, message="Learner not found."), 404
            return utils.render_form_error(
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
    if utils.wants_json():
        return jsonify(res), res["status"]
    flash("Signature saved.", "success")
    return redirect(url_for("learner.learner_documents_page", learner_id=learner_id))


@learner_bp.route("/learners/<int:learner_id>/signature/file")
@utils.role_required("owner", "office_staff", "learner")
def get_signature_file(learner_id):
    conn = utils.get_conn()
    try:
        if not rules.can_access_learner(conn, g.current_user, learner_id, allow_staff=True, allow_instructor=False):
            return render_template("error.html", code=403, message="Forbidden."), 403
        row = conn.execute("SELECT signature_path FROM learners WHERE id = ?", (learner_id,)).fetchone()
    finally:
        conn.close()
    if row is None or not row["signature_path"]:
        return render_template("error.html", code=404, message="No signature found."), 404
    uploads_root = Path(current_app.config["UPLOADS_DIR"]).resolve()
    full_path = (uploads_root / row["signature_path"]).resolve()
    if not full_path.is_relative_to(uploads_root):
        return render_template("error.html", code=403, message="Forbidden."), 403
    if not full_path.exists():
        return render_template("error.html", code=404, message="Signature file missing."), 404
    resp = send_file(full_path, mimetype="image/png")
    resp.headers["X-Content-Type-Options"] = "nosniff"
    return resp


@learner_bp.route("/progress")
@utils.role_required("office_staff", "instructor", "learner", "parent")
def progress_page():
    conn = utils.get_conn()
    try:
        role = g.current_user["role"]
        if role == "instructor":
            return render_template("progress.html", **instructor_progress_context(conn, g.current_user["id"])), 200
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
        ctx = staff_progress_context(conn)
    finally:
        conn.close()
    return render_template("progress.html", **ctx), 200


@learner_bp.route("/learners/<int:learner_id>/progress")
@utils.role_required("office_staff", "instructor", "learner", "parent")
def learner_progress_page(learner_id):
    conn = utils.get_conn()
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


@learner_bp.route("/my/payments")
@utils.role_required("learner", "parent")
def my_payments_page():
    conn = utils.get_conn()
    try:
        lid = rules.get_primary_learner_id_for_user(conn, g.current_user)
    finally:
        conn.close()
    if lid is None:
        return render_template("payments.html", history=None, user=g.current_user), 200
    return redirect(url_for("learner.learner_payments_route", learner_id=lid))


@learner_bp.route("/payments/<int:payment_id>/bill")
@utils.role_required("owner", "office_staff", "learner", "parent")
def payment_bill_page(payment_id):
    conn = utils.get_conn()
    try:
        bill = rules.get_payment_bill(conn, payment_id)
        if bill is None:
            return render_template("error.html", code=404, message="Payment not found."), 404
        if not rules.can_access_learner(conn, g.current_user, bill["learner_id"], allow_staff=True, allow_instructor=False):
            return render_template("error.html", code=403, message="Forbidden."), 403
    finally:
        conn.close()
    return render_template("bill.html", user=g.current_user, bill=bill), 200


@learner_bp.route("/learners/<int:learner_id>/payments")
@utils.role_required("owner", "office_staff", "learner", "parent")
def learner_payments_route(learner_id):
    conn = utils.get_conn()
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


@learner_bp.route("/my/rto")
@utils.role_required("learner", "parent")
def my_rto_page():
    today_str = rules.today_ist(utils.get_clock())
    conn = utils.get_conn()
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


@learner_bp.route("/learners/<int:learner_id>/rto")
@utils.role_required("owner", "office_staff", "instructor", "learner", "parent")
def learner_rto_route(learner_id):
    conn = utils.get_conn()
    try:
        learner = conn.execute("SELECT * FROM learners WHERE id = ?", (learner_id,)).fetchone()
        if learner is None:
            return jsonify({"error": "Learner not found"}), 404
        if not rules.can_access_learner(conn, g.current_user, learner_id, allow_staff=True, allow_instructor=True):
            return jsonify({"error": "Forbidden"}), 403
        rto = None
        if learner["ll_issue_date"]:
            rto = rules.ll_expiry_status(learner["ll_issue_date"], today=rules.today_ist(utils.get_clock()))
    finally:
        conn.close()
    return jsonify({"learner_id": learner_id, "stage": learner["stage"], "rto": rto}), 200


@learner_bp.route("/my/account")
@utils.role_required("learner")
def my_account_page():
    conn = utils.get_conn()
    try:
        lid = rules.get_primary_learner_id_for_user(conn, g.current_user)
        account = rules.get_learner_account_overview(conn, lid) if lid is not None else None
    finally:
        conn.close()
    return render_template("my_account.html", user=g.current_user, account=account), 200
