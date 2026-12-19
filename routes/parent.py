from flask import Blueprint, g, render_template, request

import rules
import utils

parent_bp = Blueprint("parent", __name__)


@parent_bp.route("/track", methods=["GET", "POST"])
def track_progress():
    """Public/parent 'Track Your Progress' lookup by 4-digit learner_code (no phone/address/notes)."""
    code = ""
    if request.method == "POST":
        code = (request.form.get("learner_code") or "").strip()
    elif "learner_code" in request.args:
        code = (request.args.get("learner_code") or "").strip()

    if not code and request.method == "GET":
        return render_template("track.html", user=g.get("current_user"), code="", progress=None), 200

    conn = utils.get_conn()
    try:
        res = rules.get_public_learner_progress(
            conn,
            code,
            today=rules.today_ist(utils.get_clock()),
        )
    finally:
        conn.close()

    if not res["ok"]:
        return utils.render_form_error(
            "track.html",
            {"learner_code": code},
            res["error"],
            error_field="learner_code",
            status=400 if res["status"] == 400 else 404,
            user=g.get("current_user"),
            code=code,
            progress=None,
        )

    return render_template(
        "track.html",
        user=g.get("current_user"),
        code=code,
        progress=res["progress"],
    ), 200
