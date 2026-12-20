from flask import Blueprint, current_app, flash, g, jsonify, redirect, render_template, request, url_for

import config
import rules
import utils
from routes.staff import rto_context

owner_bp = Blueprint("owner", __name__)


def _staff_context(conn):
    staff_rows = conn.execute(
        """
        SELECT u.id, u.name, u.phone, u.role, u.gender,
               i.licence_no, i.joined_on, i.status AS instructor_status, i.hourly_rate_paise
        FROM users u
        LEFT JOIN instructors i ON i.user_id = u.id
        WHERE u.role IN ('owner', 'office_staff', 'instructor')
        ORDER BY u.role, u.id
        """
    ).fetchall()
    cats_by_inst = {}
    for row in conn.execute("SELECT instructor_id, vehicle_type FROM instructor_categories ORDER BY vehicle_type").fetchall():
        cats_by_inst.setdefault(row["instructor_id"], []).append(row["vehicle_type"])
    staff_list = []
    for row in staff_rows:
        item = dict(row)
        item["categories"] = cats_by_inst.get(item["id"], [])
        staff_list.append(item)
    return {"user": g.current_user, "staff": staff_list, "all_categories": list(rules.VALID_INSTRUCTOR_CATEGORIES)}


def vehicles_context(conn, today_str=None):
    today_str = today_str or rules.today_ist(utils.get_clock())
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
        "logs": rules.get_vehicle_logs_summary(conn),
        "category_labels": rules.VEHICLE_CATEGORY_LABELS,
        "today": today_str,
        "window_days": config.REMINDER_WINDOW_DAYS,
        "maintenance_reasons": [
            (key, rules.MAINTENANCE_REASON_LABELS[key]) for key in rules.VEHICLE_MAINTENANCE_REASONS
        ],
    }


def _handle_vehicle_maintenance(vehicle_id):
    data, payload_err = utils.get_payload()
    if payload_err is not None:
        return payload_err
    conn = utils.get_conn()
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
                reason=data.get("reason") or data.get("maintenance_reason") or "breakdown",
                clock=utils.get_clock(),
            )
        if not res["ok"]:
            if utils.wants_json():
                return jsonify(res), res["status"]
            return utils.render_form_error(
                "vehicles.html",
                data,
                res["error"],
                error_field=utils.infer_error_field(res["error"]) or "vehicle_id",
                status=400,
                active_form=f"maintenance_{vehicle_id}",
                **vehicles_context(conn, rules.today_ist(utils.get_clock())),
            )
    finally:
        conn.close()
    if utils.wants_json():
        return jsonify(res), res["status"]
    flash(
        f"Vehicle marked Maintenance; {len(res['reassignments'])} lesson(s) reassigned atomically.",
        "warning",
    )
    return redirect(url_for("owner.vehicles_page"))


@owner_bp.route("/owner")
@utils.role_required("owner")
def owner_home():
    period = request.args.get("period", "month")
    ref_date = rules.today_ist(utils.get_clock())
    month = utils.safe_query_month(request.args.get("month"), ref_date[:7])
    conn = utils.get_conn()
    try:
        summary = rules.get_owner_dashboard_metrics(
            conn,
            period=period,
            ref_date=ref_date,
            year_month=month if period == "month" else None,
        )
        payouts = rules.get_all_instructor_payouts(conn, month)
    finally:
        conn.close()
    if request.args.get("format") == "json":
        return jsonify(summary), 200
    return render_template("owner.html", user=g.current_user, summary=summary, payouts=payouts), 200


@owner_bp.route("/owner/reports")
@utils.role_required("owner")
def owner_reports_page():
    period = request.args.get("period", "month")
    ref_date = rules.today_ist(utils.get_clock())
    month = utils.safe_query_month(request.args.get("month"), ref_date[:7])
    conn = utils.get_conn()
    try:
        summary = rules.get_owner_dashboard_metrics(
            conn,
            period=period,
            ref_date=ref_date,
            year_month=month if period == "month" else None,
        )
        payouts = rules.get_all_instructor_payouts(conn, month)
    finally:
        conn.close()
    return render_template("owner_reports.html", user=g.current_user, summary=summary, payouts=payouts), 200


@owner_bp.route("/staff", methods=["GET", "POST"])
@utils.role_required("owner")
def staff_page():
    conn = utils.get_conn()
    try:
        if request.method == "POST":
            data, payload_err = utils.get_payload()
            if payload_err is not None:
                return payload_err
            if request.is_json:
                cats = data.get("categories")
            elif data.get("categories_submitted") == "1" or "categories" in request.form:
                cats = request.form.getlist("categories")
            else:
                cats = None
            res = rules.create_staff_account(
                conn,
                actor_id=g.current_user["id"],
                name=data.get("name"),
                phone=data.get("phone"),
                password=data.get("password"),
                role=data.get("role"),
                gender=data.get("gender"),
                hourly_rate=data.get("hourly_rate"),
                licence_no=data.get("licence_no") if "licence_no" in data else None,
                joined_on=data.get("joined_on"),
                status=data.get("status", "active"),
                categories=cats,
                clock=utils.get_clock(),
            )
            if utils.wants_json():
                return jsonify(res), res["status"]
            if res["ok"]:
                flash(f"Created {res['user']['role']} account for {res['user']['name']}.", "success")
                return redirect(url_for("owner.staff_page"))
            if cats is not None:
                data = dict(data)
                data["categories"] = cats
            return utils.render_form_error("staff.html", data, res["error"], status=400, **_staff_context(conn))

        ctx = _staff_context(conn)
    finally:
        conn.close()
    return render_template("staff.html", **ctx), 200


def _instructor_edit_context(conn, instructor_id):
    row = conn.execute(
        """
        SELECT u.id, u.name, u.phone, u.role, u.gender,
               i.licence_no, i.joined_on, i.status AS instructor_status, i.hourly_rate_paise
        FROM users u
        JOIN instructors i ON i.user_id = u.id
        WHERE u.id = ? AND u.role = 'instructor'
        """,
        (instructor_id,),
    ).fetchone()
    if row is None:
        return None
    inst = dict(row)
    inst["categories"] = [
        r["vehicle_type"]
        for r in conn.execute(
            "SELECT vehicle_type FROM instructor_categories WHERE instructor_id = ? ORDER BY vehicle_type",
            (instructor_id,),
        ).fetchall()
    ]
    return {
        "user": g.current_user,
        "inst": inst,
        "all_categories": list(rules.VALID_INSTRUCTOR_CATEGORIES),
    }


def _leave_approvals_context(conn):
    pending_rows = conn.execute(
        """
        SELECT lv.*, u.name AS instructor_name, u.phone AS instructor_phone
        FROM instructor_leaves lv
        JOIN users u ON u.id = lv.instructor_id
        WHERE lv.status = 'pending'
        ORDER BY lv.start_date, lv.id
        """
    ).fetchall()
    reviewed_rows = conn.execute(
        """
        SELECT lv.*, u.name AS instructor_name, ru.name AS reviewed_by_name
        FROM instructor_leaves lv
        JOIN users u ON u.id = lv.instructor_id
        LEFT JOIN users ru ON ru.id = lv.reviewed_by
        WHERE lv.status != 'pending'
        ORDER BY lv.id DESC
        LIMIT 30
        """
    ).fetchall()
    return {
        "user": g.current_user,
        "pending_leaves": [dict(r) for r in pending_rows],
        "reviewed_leaves": [dict(r) for r in reviewed_rows],
    }


@owner_bp.route("/staff/<int:instructor_id>/edit", methods=["GET", "POST"])
@utils.role_required("owner")
def edit_staff_instructor_route(instructor_id):
    conn = utils.get_conn()
    try:
        ctx = _instructor_edit_context(conn, instructor_id)
        if ctx is None:
            if utils.wants_json():
                return jsonify({"ok": False, "status": 404, "error": "Instructor not found"}), 404
            return render_template("error.html", code=404, message="Instructor not found."), 404

        if request.method == "POST":
            data, payload_err = utils.get_payload()
            if payload_err is not None:
                return payload_err
            if request.is_json:
                cats = data.get("categories")
            elif data.get("categories_submitted") == "1" or "categories" in request.form:
                cats = request.form.getlist("categories")
            else:
                cats = None
            clear_rate = (not request.is_json) and ("hourly_rate" in data) and (str(data.get("hourly_rate") or "").strip() == "")
            res = rules.update_instructor_profile(
                conn,
                actor_id=g.current_user["id"],
                instructor_user_id=instructor_id,
                name=data.get("name"),
                phone=data.get("phone"),
                gender=data.get("gender"),
                hourly_rate=data.get("hourly_rate"),
                hourly_rate_paise=data.get("hourly_rate_paise"),
                clear_rate=clear_rate,
                status=data.get("status"),
                licence_no=data.get("licence_no"),
                categories=cats,
                clock=utils.get_clock(),
            )
            if utils.wants_json():
                return jsonify(res), res["status"]
            if res["ok"]:
                flash(f"Updated instructor {res['instructor']['name']}.", "success")
                return redirect(url_for("owner.staff_page"))
            sticky = dict(data)
            if cats is not None:
                sticky["categories"] = cats
            return utils.render_form_error(
                "staff_edit.html",
                sticky,
                res["error"],
                status=400,
                **ctx,
            )
    finally:
        conn.close()
    return render_template("staff_edit.html", **ctx), 200


@owner_bp.route("/leave-approvals")
@utils.role_required("owner")
def leave_approvals_page():
    conn = utils.get_conn()
    try:
        ctx = _leave_approvals_context(conn)
    finally:
        conn.close()
    return render_template("leave_approvals.html", **ctx), 200


@owner_bp.route("/leave-approvals/<int:leave_id>/review", methods=["POST"])
@utils.role_required("owner")
def review_leave_route(leave_id):
    data, payload_err = utils.get_payload()
    if payload_err is not None:
        return payload_err
    conn = utils.get_conn()
    try:
        res = rules.review_instructor_leave(
            conn,
            actor_id=g.current_user["id"],
            leave_id=leave_id,
            decision=data.get("decision"),
            clock=utils.get_clock(),
        )
        if utils.wants_json():
            return jsonify(res), res["status"]
        if res["ok"]:
            if res["leave"]["status"] == "approved":
                flash(
                    f"Leave approved ({len(res['rescheduled'])} moved/reassigned, {len(res['needs_reschedule'])} sent to reschedule queue).",
                    "success",
                )
            else:
                flash("Leave request rejected.", "info")
            return redirect(url_for("owner.leave_approvals_page"))
        return utils.render_form_error(
            "leave_approvals.html",
            data,
            res["error"],
            error_field="decision",
            status=400,
            active_form=f"leave_{leave_id}",
            **_leave_approvals_context(conn),
        )
    finally:
        conn.close()


@owner_bp.route("/courses", methods=["GET", "POST"])
@utils.role_required("owner")
def courses_page():
    conn = utils.get_conn()
    try:
        if request.method == "POST":
            data, payload_err = utils.get_payload()
            if payload_err is not None:
                return payload_err
            try:
                course_id = utils.safe_int(data, "course_id", "course")
                raw_fee = (str(data.get("fee_rupees") or "")).strip()
                if not raw_fee:
                    raise ValueError("Course fee is required")
                try:
                    fee_paise = rules.to_paise(raw_fee)
                except Exception as exc:
                    raise ValueError("Invalid course fee") from exc
                raw_extra = (str(data.get("extra_rupees") or "")).strip()
                if raw_extra:
                    try:
                        extra_paise = rules.to_paise(raw_extra)
                    except Exception as exc:
                        raise ValueError("Invalid extra lesson fee") from exc
                else:
                    extra_paise = None
            except Exception as exc:
                res = {"ok": False, "status": 400, "error": str(exc)}
            else:
                res = rules.update_course_fee(
                    conn,
                    actor_id=g.current_user["id"],
                    course_id=course_id,
                    fee_paise=fee_paise,
                    extra_lesson_rate_paise=extra_paise,
                    clock=utils.get_clock(),
                )
            if utils.wants_json():
                return jsonify(res), res["status"]
            if res["ok"]:
                flash("Course fees updated.", "success")
                return redirect(url_for("owner.courses_page"))
            courses = [dict(r) for r in conn.execute("SELECT * FROM courses ORDER BY id").fetchall()]
            return utils.render_form_error(
                "courses.html",
                data,
                res["error"],
                error_field=utils.infer_error_field(res["error"]) or "fee_rupees",
                status=400,
                active_form=f"course_{data.get('course_id', '')}",
                user=g.current_user,
                courses=courses,
            )

        courses = [dict(r) for r in conn.execute("SELECT * FROM courses ORDER BY id").fetchall()]
    finally:
        conn.close()
    return render_template("courses.html", user=g.current_user, courses=courses), 200


@owner_bp.route("/vehicles")
@utils.role_required("owner", "office_staff")
def vehicles_page():
    today_str = utils.safe_query_date(request.args.get("today"), rules.today_ist(utils.get_clock()))
    conn = utils.get_conn()
    try:
        ctx = vehicles_context(conn, today_str)
    finally:
        conn.close()
    return render_template("vehicles.html", **ctx), 200


@owner_bp.route("/vehicles/<int:vehicle_id>/papers", methods=["POST"])
@utils.role_required("owner", "office_staff")
def update_vehicle_papers_route(vehicle_id):
    data, payload_err = utils.get_payload()
    if payload_err is not None:
        return payload_err
    conn = utils.get_conn()
    try:
        res = rules.update_vehicle_papers(
            conn,
            actor_id=g.current_user["id"],
            vehicle_id=vehicle_id,
            insurance_expiry=data.get("insurance_expiry"),
            next_service_date=data.get("next_service_date"),
            clock=utils.get_clock(),
        )
        if not res["ok"]:
            if utils.wants_json():
                return jsonify(res), res["status"]
            return utils.render_form_error(
                "vehicles.html",
                data,
                res["error"],
                error_field=utils.infer_error_field(res["error"]) or "insurance_expiry",
                status=400,
                active_form=f"papers_{vehicle_id}",
                **vehicles_context(conn),
            )
    finally:
        conn.close()
    if utils.wants_json():
        return jsonify(res), res["status"]
    flash("Vehicle papers updated.", "success")
    return redirect(url_for("owner.vehicles_page"))


@owner_bp.route("/vehicles/<int:vehicle_id>/maintenance", methods=["POST"])
@utils.role_required("owner", "office_staff")
def vehicle_maintenance_route(vehicle_id):
    return _handle_vehicle_maintenance(vehicle_id)


@owner_bp.route("/vehicles/<int:vehicle_id>/breakdown", methods=["POST"])
@utils.role_required("owner", "office_staff")
def vehicle_breakdown_route(vehicle_id):
    return _handle_vehicle_maintenance(vehicle_id)


@owner_bp.route("/vehicles/<int:vehicle_id>/activate", methods=["POST"])
@utils.role_required("owner", "office_staff")
def vehicle_activate_route(vehicle_id):
    conn = utils.get_conn()
    try:
        res = rules.reactivate_vehicle(conn, g.current_user["id"], vehicle_id, clock=utils.get_clock())
        if not res["ok"]:
            if utils.wants_json():
                return jsonify(res), res["status"]
            return utils.render_form_error(
                "vehicles.html",
                request.form,
                res["error"],
                status=400,
                **vehicles_context(conn),
            )
    finally:
        conn.close()
    if utils.wants_json():
        return jsonify(res), res["status"]
    flash("Vehicle returned to Active status.", "success")
    return redirect(url_for("owner.vehicles_page"))


def _parse_rupee_form_amount(raw_val, label):
    clean = (str(raw_val or "")).strip()
    if not clean:
        raise ValueError(f"{label} is required")
    try:
        return rules.to_paise(clean)
    except Exception as exc:
        raise ValueError(f"Invalid {label.lower()}") from exc


def _handle_vehicle_fuel(vehicle_id=None):
    data, payload_err = utils.get_payload()
    if payload_err is not None:
        return payload_err
    conn = utils.get_conn()
    try:
        try:
            vid = vehicle_id if vehicle_id is not None else utils.safe_int(data, "vehicle_id", "vehicle")
            amount_paise = _parse_rupee_form_amount(data.get("amount"), "Fuel amount")
            odo = data.get("odometer")
        except ValueError as exc:
            res = {"ok": False, "status": 400, "error": str(exc)}
        else:
            res = rules.add_vehicle_fuel_log(
                conn,
                actor_id=g.current_user["id"],
                vehicle_id=vid,
                log_date=(data.get("log_date") or "").strip(),
                litres=data.get("litres"),
                amount_paise=amount_paise,
                odometer=odo,
                clock=utils.get_clock(),
            )
        if not res["ok"]:
            if utils.wants_json():
                return jsonify(res), res["status"]
            err_msg = res["error"]
            low = err_msg.lower()
            err_field = (
                "vehicle_id"
                if "vehicle" in low
                else ("log_date" if "date" in low else ("litres" if "litre" in low else ("odometer" if "odometer" in low else "amount")))
            )
            return utils.render_form_error(
                "vehicles.html",
                data,
                err_msg,
                error_field=err_field,
                status=400 if res["status"] == 400 else res["status"],
                active_form="fuel",
                **vehicles_context(conn),
            )
    finally:
        conn.close()
    if utils.wants_json():
        return jsonify(res), res["status"]
    flash("Fuel log recorded.", "success")
    return redirect(url_for("owner.vehicles_page"))


def _handle_vehicle_expense(vehicle_id=None):
    data, payload_err = utils.get_payload()
    if payload_err is not None:
        return payload_err
    conn = utils.get_conn()
    try:
        try:
            vid = vehicle_id if vehicle_id is not None else utils.safe_int(data, "vehicle_id", "vehicle")
            amount_paise = _parse_rupee_form_amount(data.get("amount"), "Expense amount")
        except ValueError as exc:
            res = {"ok": False, "status": 400, "error": str(exc)}
        else:
            res = rules.add_vehicle_expense(
                conn,
                actor_id=g.current_user["id"],
                vehicle_id=vid,
                expense_date=(data.get("expense_date") or "").strip(),
                category=data.get("category"),
                amount_paise=amount_paise,
                note=data.get("note", ""),
                clock=utils.get_clock(),
            )
        if not res["ok"]:
            if utils.wants_json():
                return jsonify(res), res["status"]
            err_msg = res["error"]
            low = err_msg.lower()
            err_field = (
                "vehicle_id"
                if "vehicle" in low
                else ("expense_date" if "date" in low else ("category" if "category" in low else "amount"))
            )
            return utils.render_form_error(
                "vehicles.html",
                data,
                err_msg,
                error_field=err_field,
                status=400 if res["status"] == 400 else res["status"],
                active_form="expense",
                **vehicles_context(conn),
            )
    finally:
        conn.close()
    if utils.wants_json():
        return jsonify(res), res["status"]
    flash("Vehicle expense recorded.", "success")
    return redirect(url_for("owner.vehicles_page"))


def _handle_vehicle_insurance(vehicle_id=None):
    data, payload_err = utils.get_payload()
    if payload_err is not None:
        return payload_err
    conn = utils.get_conn()
    try:
        try:
            vid = vehicle_id if vehicle_id is not None else utils.safe_int(data, "vehicle_id", "vehicle")
            premium_paise = _parse_rupee_form_amount(data.get("premium"), "Premium amount")
        except ValueError as exc:
            res = {"ok": False, "status": 400, "error": str(exc)}
        else:
            res = rules.add_insurance_policy(
                conn,
                actor_id=g.current_user["id"],
                vehicle_id=vid,
                provider=data.get("provider"),
                policy_no=data.get("policy_no"),
                start_date=(data.get("start_date") or "").strip(),
                renewal_date=(data.get("renewal_date") or "").strip(),
                premium_paise=premium_paise,
                clock=utils.get_clock(),
            )
        if not res["ok"]:
            if utils.wants_json():
                return jsonify(res), res["status"]
            err_msg = res["error"]
            low = err_msg.lower()
            err_field = (
                "vehicle_id"
                if "vehicle" in low
                else (
                    "provider"
                    if "provider" in low
                    else (
                        "policy_no"
                        if "policy" in low
                        else ("start_date" if "start" in low else ("renewal_date" if "renewal" in low else "premium"))
                    )
                )
            )
            return utils.render_form_error(
                "vehicles.html",
                data,
                err_msg,
                error_field=err_field,
                status=400 if res["status"] == 400 else res["status"],
                active_form="insurance",
                **vehicles_context(conn),
            )
    finally:
        conn.close()
    if utils.wants_json():
        return jsonify(res), res["status"]
    flash("Insurance policy recorded.", "success")
    return redirect(url_for("owner.vehicles_page"))


@owner_bp.route("/vehicles/fuel", methods=["POST"])
@utils.role_required("owner", "office_staff")
def add_vehicle_fuel_generic_route():
    return _handle_vehicle_fuel()


@owner_bp.route("/vehicles/<int:vehicle_id>/fuel", methods=["POST"])
@utils.role_required("owner", "office_staff")
def add_vehicle_fuel_route(vehicle_id):
    return _handle_vehicle_fuel(vehicle_id)


@owner_bp.route("/vehicles/expenses", methods=["POST"])
@utils.role_required("owner", "office_staff")
def add_vehicle_expense_generic_route():
    return _handle_vehicle_expense()


@owner_bp.route("/vehicles/<int:vehicle_id>/expenses", methods=["POST"])
@utils.role_required("owner", "office_staff")
def add_vehicle_expense_route(vehicle_id):
    return _handle_vehicle_expense(vehicle_id)


@owner_bp.route("/vehicles/insurance", methods=["POST"])
@utils.role_required("owner", "office_staff")
def add_vehicle_insurance_generic_route():
    return _handle_vehicle_insurance()


@owner_bp.route("/vehicles/<int:vehicle_id>/insurance", methods=["POST"])
@utils.role_required("owner", "office_staff")
def add_vehicle_insurance_route(vehicle_id):
    return _handle_vehicle_insurance(vehicle_id)


@owner_bp.route("/challans", methods=["POST"])
@utils.role_required("owner", "office_staff")
def record_challan_route():
    data, payload_err = utils.get_payload()
    if payload_err is not None:
        return payload_err
    conn = utils.get_conn()
    try:
        try:
            vehicle_id = utils.safe_int(data, "vehicle_id", "vehicle")
            raw_amt = (str(data.get("amount") or "")).strip()
            if not raw_amt:
                raise ValueError("Challan amount is required")
            try:
                amount_paise = rules.to_paise(raw_amt)
            except Exception as exc:
                raise ValueError("Invalid challan amount") from exc
            if amount_paise < 0:
                raise ValueError("Challan amount cannot be negative")
            c_date = (data.get("challan_date") or "").strip()
            c_time = (data.get("challan_time") or "").strip()
            if not c_date or not c_time:
                raise ValueError("Challan date and time are required")
        except (TypeError, ValueError) as exc:
            res = {"ok": False, "status": 400, "error": str(exc)}
        else:
            res = rules.match_and_record_challan(
                conn,
                actor_id=g.current_user["id"],
                vehicle_id=vehicle_id,
                challan_date=c_date,
                challan_time=c_time,
                amount_paise=amount_paise,
                clock=utils.get_clock(),
            )
        if not res["ok"]:
            if utils.wants_json():
                return jsonify(res), res["status"]
            return utils.render_form_error(
                "rto.html",
                data,
                res["error"],
                error_field="amount" if "amount" in res["error"].lower() else None,
                status=400,
                active_form="challan",
                **rto_context(conn),
            )
    finally:
        conn.close()
    if utils.wants_json():
        return jsonify(res), res["status"]
    flash(f"Challan recorded: {res['match_status']}.", "info")
    return redirect(url_for("staff.rto_page"))


@owner_bp.route("/activity-logs")
@utils.role_required("owner")
def activity_logs_page():
    action_filter = (request.args.get("action") or "").strip()
    conn = utils.get_conn()
    try:
        if action_filter:
            rows = conn.execute(
                """
                SELECT a.*, u.name AS actor_name, u.role AS actor_role
                FROM activity_logs a
                LEFT JOIN users u ON u.id = a.actor_id
                WHERE a.action LIKE ?
                ORDER BY a.id DESC
                LIMIT 100
                """,
                (f"%{action_filter}%",),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT a.*, u.name AS actor_name, u.role AS actor_role
                FROM activity_logs a
                LEFT JOIN users u ON u.id = a.actor_id
                ORDER BY a.id DESC
                LIMIT 100
                """
            ).fetchall()
    finally:
        conn.close()
    return (
        render_template(
            "activity_logs.html",
            user=g.current_user,
            logs=[dict(r) for r in rows],
            action_filter=action_filter,
        ),
        200,
    )


@owner_bp.route("/instructors/<int:instructor_id>/payout")
@utils.role_required("owner")
def instructor_payout_route(instructor_id):
    month = request.args.get("month") or rules.today_ist(utils.get_clock())[:7]
    conn = utils.get_conn()
    try:
        res = rules.calculate_instructor_payout(conn, instructor_id, month)
    finally:
        conn.close()
    return jsonify(res), res["status"]


@owner_bp.route("/backups", methods=["GET", "POST"])
@utils.role_required("owner")
def backups_page():
    if request.method == "POST":
        res = rules.create_backup(
            db_path=current_app.config["DB_PATH"],
            backups_dir=current_app.config["BACKUPS_DIR"],
            actor_id=g.current_user["id"],
            clock=utils.get_clock(),
        )
        if utils.wants_json():
            return jsonify(res), res["status"]
        flash(f"Backup created: {res['filename']}", "success")
        return redirect(url_for("owner.backups_page"))

    backups = rules.list_backups(current_app.config["BACKUPS_DIR"])
    if utils.wants_json():
        return jsonify({"backups": backups}), 200
    return render_template("backups.html", user=g.current_user, backups=backups), 200
