from flask import Blueprint, flash, g, jsonify, redirect, render_template, request, url_for

import rules
import utils
from routes.learner import instructor_progress_context, staff_progress_context

instructor_bp = Blueprint("instructor", __name__)


def calendar_context(conn, view="day", day_str=None, req_id=None):
    if view not in ("day", "week"):
        view = "day"
    day_str = utils.safe_query_date(day_str, rules.today_ist(utils.get_clock()))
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


def assessments_context(conn):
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


@instructor_bp.route("/calendar")
@utils.role_required("office_staff", "instructor")
def calendar_page():
    conn = utils.get_conn()
    try:
        ctx = calendar_context(
            conn,
            view=request.args.get("view", "day"),
            day_str=request.args.get("date"),
            req_id=request.args.get("instructor_id"),
        )
    finally:
        conn.close()
    return render_template("calendar.html", **ctx), 200


@instructor_bp.route("/calendar/blocks", methods=["POST"])
@utils.role_required("office_staff", "instructor")
def add_calendar_block_route():
    data, payload_err = utils.get_payload()
    if payload_err is not None:
        return payload_err
    try:
        instructor_id = (
            utils.safe_int(data, "instructor_id", "instructor")
            if data.get("instructor_id")
            else g.current_user["id"]
        )
    except ValueError as exc:
        if utils.wants_json():
            return jsonify({"ok": False, "status": 400, "error": str(exc)}), 400
        conn = utils.get_conn()
        try:
            return utils.render_form_error(
                "calendar.html", data, str(exc), error_field="instructor_id", status=400, **calendar_context(conn)
            )
        finally:
            conn.close()

    if g.current_user["role"] == "instructor" and instructor_id != g.current_user["id"]:
        if utils.wants_json():
            return jsonify({"ok": False, "error": "Forbidden"}), 403
        return render_template("error.html", code=403, message="You can block only your own schedule."), 403

    block_date = (data.get("block_date") or "").strip() or rules.today_ist(utils.get_clock())
    start_time = (data.get("start_time") or "").strip() or "12:00"
    block_type = data.get("block_type") or "lunch"
    conn = utils.get_conn()
    try:
        res = rules.add_instructor_block(
            conn,
            actor_id=g.current_user["id"],
            instructor_id=instructor_id,
            block_date=block_date,
            start_time=start_time,
            block_type=block_type,
            clock=utils.get_clock(),
        )
        if not res["ok"]:
            if utils.wants_json():
                return jsonify(res), res["status"]
            return utils.render_form_error(
                "calendar.html",
                data,
                res["error"],
                error_field="start_time",
                status=400,
                **calendar_context(conn, view="day", day_str=block_date, req_id=str(instructor_id)),
            )
    finally:
        conn.close()

    if utils.wants_json():
        return jsonify(res), res["status"]
    flash(f"Added {block_type} block at {start_time}.", "success")
    return redirect(url_for("instructor.calendar_page", view="day", date=block_date, instructor_id=instructor_id))


@instructor_bp.route("/calendar/blocks/<int:block_id>/delete", methods=["POST"])
@utils.role_required("office_staff", "instructor")
def delete_calendar_block_route(block_id):
    limit = g.current_user["id"] if g.current_user["role"] == "instructor" else None
    conn = utils.get_conn()
    try:
        block = conn.execute("SELECT * FROM instructor_blocks WHERE id = ?", (block_id,)).fetchone()
        res = rules.remove_instructor_block(
            conn,
            g.current_user["id"],
            block_id,
            instructor_id_limit=limit,
            clock=utils.get_clock(),
        )
        if not res["ok"]:
            if utils.wants_json():
                return jsonify(res), res["status"]
            return utils.render_form_error(
                "calendar.html",
                request.form,
                res["error"],
                status=400,
                **calendar_context(
                    conn,
                    view="day",
                    day_str=block["block_date"] if block else None,
                    req_id=str(block["instructor_id"]) if block else None,
                ),
            )
    finally:
        conn.close()

    if utils.wants_json():
        return jsonify(res), res["status"]
    flash("Block removed.", "success")
    if block:
        return redirect(
            url_for("instructor.calendar_page", view="day", date=block["block_date"], instructor_id=block["instructor_id"])
        )
    return redirect(url_for("instructor.calendar_page"))


@instructor_bp.route("/lessons/<int:lesson_id>/complete", methods=["POST"])
@utils.role_required("owner", "office_staff", "instructor")
def complete_lesson_route(lesson_id):
    limit = g.current_user["id"] if g.current_user["role"] == "instructor" else None
    conn = utils.get_conn()
    try:
        res = rules.complete_lesson(
            conn,
            g.current_user["id"],
            lesson_id,
            instructor_id_limit=limit,
            clock=utils.get_clock(),
        )
        if not res["ok"]:
            if utils.wants_json():
                return jsonify(res), res["status"]
            if res["status"] in (403, 404):
                return render_template("error.html", code=res["status"], message=res["error"]), res["status"]
            ctx = (
                instructor_progress_context(conn, g.current_user["id"])
                if g.current_user["role"] == "instructor"
                else staff_progress_context(conn)
            )
            return utils.render_form_error("progress.html", request.form, res["error"], status=400, **ctx)
    finally:
        conn.close()
    if utils.wants_json():
        return jsonify(res), res["status"]
    flash("Lesson marked completed.", "success")
    return redirect(url_for("learner.progress_page"))


@instructor_bp.route("/lessons/<int:lesson_id>/notes", methods=["POST"])
@utils.role_required("owner", "office_staff", "instructor")
def save_skill_notes_route(lesson_id):
    data, payload_err = utils.get_payload()
    if payload_err is not None:
        return payload_err
    ratings = data.get("ratings") if isinstance(data, dict) and "ratings" in data else None
    if ratings is None:
        ratings = {}
        for skill in rules.SKILL_LIST:
            key = f"rating_{skill.replace(' ', '_')}"
            val = data.get(key)
            if val not in (None, ""):
                ratings[skill] = val
    limit = g.current_user["id"] if g.current_user["role"] == "instructor" else None
    conn = utils.get_conn()
    try:
        res = rules.save_skill_notes(
            conn,
            g.current_user["id"],
            lesson_id,
            data.get("skill_notes", ""),
            instructor_id_limit=limit,
            ratings=ratings,
            clock=utils.get_clock(),
        )
        if not res["ok"]:
            if utils.wants_json():
                return jsonify(res), res["status"]
            if res["status"] in (403, 404):
                return render_template("error.html", code=res["status"], message=res["error"]), res["status"]
            ctx = (
                instructor_progress_context(conn, g.current_user["id"])
                if g.current_user["role"] == "instructor"
                else staff_progress_context(conn)
            )
            return utils.render_form_error(
                "progress.html",
                data,
                res["error"],
                error_field=(
                    "ratings"
                    if ("rating" in res["error"].lower() or "skill" in res["error"].lower())
                    else "skill_notes"
                ),
                status=400,
                active_form=f"notes_{lesson_id}",
                **ctx,
            )
    finally:
        conn.close()
    if utils.wants_json():
        return jsonify(res), res["status"]
    flash("Skill notes and ratings saved.", "success")
    return redirect(url_for("learner.progress_page"))


@instructor_bp.route("/assessments", methods=["GET", "POST"])
@utils.role_required("office_staff", "learner")
def assessments_page():
    if request.method == "POST":
        if g.current_user["role"] != "learner":
            return render_template("error.html", code=403, message="Only learners request assessments."), 403
        data, payload_err = utils.get_payload()
        if payload_err is not None:
            return payload_err
        conn = utils.get_conn()
        try:
            lid = rules.get_primary_learner_id_for_user(conn, g.current_user)
            if lid is None:
                if utils.wants_json():
                    return jsonify({"ok": False, "error": "Learner profile not found"}), 404
                return render_template("error.html", code=404, message="Learner profile not found."), 404
            try:
                raw_les = data.get("lesson_id")
                lesson_id = utils.safe_int(data, "lesson_id", "lesson") if raw_les else None
            except ValueError as exc:
                res = {"ok": False, "status": 400, "error": str(exc)}
            else:
                res = rules.create_assessment_request(
                    conn,
                    actor_id=g.current_user["id"],
                    learner_id=lid,
                    lesson_id=lesson_id,
                    note=data.get("note", ""),
                    clock=utils.get_clock(),
                )
            if not res["ok"]:
                if utils.wants_json():
                    return jsonify(res), res["status"]
                return utils.render_form_error(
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
        if utils.wants_json():
            return jsonify(res), res["status"]
        flash("Assessment requested.", "success")
        return redirect(url_for("learner.timeline_page"))

    if g.current_user["role"] != "office_staff":
        return render_template("error.html", code=403, message="Forbidden."), 403
    conn = utils.get_conn()
    try:
        ctx = assessments_context(conn)
    finally:
        conn.close()
    return render_template("assessments.html", **ctx), 200


@instructor_bp.route("/assessments/<int:request_id>/close", methods=["POST"])
@utils.role_required("office_staff")
def close_assessment_route(request_id):
    data, payload_err = utils.get_payload()
    if payload_err is not None:
        return payload_err
    conn = utils.get_conn()
    try:
        res = rules.close_assessment_request(
            conn,
            actor_id=g.current_user["id"],
            request_id=request_id,
            office_note=data.get("office_note", ""),
            clock=utils.get_clock(),
        )
        if not res["ok"]:
            if utils.wants_json():
                return jsonify(res), res["status"]
            return utils.render_form_error(
                "assessments.html",
                data,
                res["error"],
                error_field="office_note",
                status=400,
                active_form=f"assess_{request_id}",
                **assessments_context(conn),
            )
    finally:
        conn.close()
    if utils.wants_json():
        return jsonify(res), res["status"]
    flash("Assessment request closed.", "success")
    return redirect(url_for("instructor.assessments_page"))


@instructor_bp.route("/leave", methods=["GET", "POST"])
@utils.role_required("instructor")
def leave_page():
    conn = utils.get_conn()
    try:
        if request.method == "POST":
            data, payload_err = utils.get_payload()
            if payload_err is not None:
                return payload_err
            res = rules.apply_instructor_leave(
                conn,
                actor_id=g.current_user["id"],
                instructor_id=g.current_user["id"],
                start_date=(data.get("start_date") or "").strip(),
                end_date=(data.get("end_date") or "").strip(),
                reason=(data.get("reason") or "").strip(),
                clock=utils.get_clock(),
            )
            if not res["ok"]:
                if utils.wants_json():
                    return jsonify(res), res["status"]
                leaves = rules.list_instructor_leaves(conn, g.current_user["id"])
                err_msg = res["error"]
                lower_err = err_msg.lower()
                err_field = "reason" if "reason" in lower_err else ("end_date" if "end" in lower_err else "start_date")
                return utils.render_form_error(
                    "instructor_leave.html",
                    data,
                    err_msg,
                    error_field=err_field,
                    status=res["status"] if res["status"] in (400, 409) else 400,
                    user=g.current_user,
                    leaves=leaves,
                    today=rules.today_ist(utils.get_clock()),
                )
            if utils.wants_json():
                return jsonify(res), res["status"]
            flash("Leave request submitted for owner approval.", "success")
            return redirect(url_for("instructor.leave_page"))

        leaves = rules.list_instructor_leaves(conn, g.current_user["id"])
    finally:
        conn.close()
    return (
        render_template(
            "instructor_leave.html",
            user=g.current_user,
            leaves=leaves,
            today=rules.today_ist(utils.get_clock()),
        ),
        200,
    )


@instructor_bp.route("/instructor/learners")
@utils.role_required("instructor")
def search_learners_page():
    q = (request.args.get("q") or "").strip()
    conn = utils.get_conn()
    try:
        learners = rules.search_learners_for_instructor(conn, g.current_user["id"], query=q)
    finally:
        conn.close()
    return (
        render_template(
            "instructor_learners.html",
            user=g.current_user,
            q=q,
            learners=learners,
        ),
        200,
    )


@instructor_bp.route("/instructor/learners/<int:learner_id>")
@utils.role_required("instructor")
def instructor_learner_detail_page(learner_id):
    conn = utils.get_conn()
    try:
        view = rules.get_instructor_learner_view(conn, g.current_user["id"], learner_id)
        if view is None:
            return render_template("error.html", code=404, message="Learner not found."), 404
    finally:
        conn.close()
    return (
        render_template(
            "instructor_learner_detail.html",
            user=g.current_user,
            view=view,
            skill_list=rules.SKILL_LIST,
        ),
        200,
    )

