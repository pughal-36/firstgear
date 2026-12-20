from flask import Blueprint, current_app, g, jsonify, render_template, request

import rules
import utils

parent_bp = Blueprint("parent", __name__)


@parent_bp.route("/parent-lookup", methods=["POST"])
def parent_lookup():
    """Read-only parent lookup on login page via learner_code + access_code (D-66, REQ-PAR-01)."""
    data, payload_err = utils.get_payload()
    if payload_err is not None:
        return payload_err
    l_code = (data.get("learner_code") or "").strip()
    a_code = (data.get("access_code") or "").strip()

    conn = utils.get_conn()
    try:
        res = rules.lookup_parent_progress(conn, l_code, a_code, clock=utils.get_clock())
    finally:
        conn.close()

    if not res["ok"]:
        if utils.wants_json():
            return jsonify({"ok": False, "status": res["status"], "error": res["error"]}), res["status"]
        return utils.render_form_error(
            "login.html",
            {"learner_code": l_code},
            res["error"],
            error_field="learner_code",
            status=400,
            active_form="parent_lookup",
            demo_logins_enabled=current_app.config["DEMO_LOGINS_ENABLED"],
            demo_roles=list(current_app.config["DEMO_ACCOUNTS"].keys()),
        )

    if utils.wants_json():
        return jsonify(res), 200
    return render_template("parent_lookup.html", user=g.get("current_user"), data=res["projection"]), 200
