"""FirstGear application factory, blueprint registration, CLI commands, and error handlers."""
import click
from flask import Flask, g, jsonify, render_template, request

import config
import db
import rules
import utils
from routes import register_blueprints

# Re-exported helper aliases for existing unit tests that reference app._*
_get_conn = utils.get_conn
_get_clock = utils.get_clock
_form_dict = utils.form_dict
_safe_int = utils.safe_int
_infer_error_field = utils.infer_error_field
_render_form_error = utils.render_form_error


def create_app(db_path=None, testing=False, demo_logins_enabled=None, backups_dir=None, uploads_dir=None, clock=None, csrf_enabled=None):
    """Create and configure the FirstGear Flask application."""
    app = Flask(__name__)
    app.config["SECRET_KEY"] = config.SECRET_KEY
    app.config["SESSION_COOKIE_HTTPONLY"] = True
    app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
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
    app.config["CSRF_ENABLED"] = (not testing) if csrf_enabled is None else bool(csrf_enabled)
    if app.config["DEMO_LOGINS_ENABLED"] and not testing:
        app.logger.warning("DEMO_LOGINS_ENABLED is ON (set FIRSTGEAR_DEMO_LOGINS=0 to disable).")

    app.jinja_env.filters["rupees"] = rules.rupees
    app.jinja_env.globals["rupees"] = rules.rupees
    app.jinja_env.globals["csrf_token"] = utils.get_csrf_token

    @app.before_request
    def verify_csrf():
        if not app.config.get("CSRF_ENABLED"):
            return None
        if request.method in ("POST", "PUT", "PATCH", "DELETE"):
            submitted = (
                request.form.get("csrf_token")
                or request.headers.get("X-CSRF-Token")
                or request.headers.get("X-CSRFToken")
                or (request.get_json(silent=True).get("csrf_token") if request.is_json and isinstance(request.get_json(silent=True), dict) else None)
            )
            if not utils.validate_csrf_token(submitted):
                if request.is_json:
                    return jsonify({"ok": False, "error": "Invalid or missing CSRF token"}), 403
                return render_template("error.html", code=403, message="Invalid or missing CSRF token."), 403
        return None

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
        base["nav_links"] = utils.get_nav_links(
            user["role"], demo_clock_enabled=app.config["DEMO_LOGINS_ENABLED"]
        )
        return base

    @app.errorhandler(404)
    def handle_404(_err):
        if request.is_json:
            return jsonify({"error": "Not found"}), 404
        return render_template("error.html", code=404, message="Page not found."), 404

    @app.errorhandler(413)
    def handle_413(_err):
        if request.is_json:
            return jsonify({"error": "Uploaded file exceeds 5 MB limit"}), 413
        return render_template("error.html", code=413, message="Uploaded file exceeds 5 MB limit."), 413

    @app.errorhandler(500)
    def handle_500(_err):
        if request.is_json:
            return jsonify({"error": "Internal server error"}), 500
        return render_template("error.html", code=500, message="Unexpected server error."), 500

    @app.cli.command("init-db")
    def init_db_command():
        """Initialize SQLite schema and indexes."""
        db.init_db(app.config["DB_PATH"])
        click.echo(f"Initialized database at {app.config['DB_PATH']}")

    @app.cli.command("reset-db")
    @click.option("--demo", is_flag=True, help="Load demo scenarios in addition to base seed data.")
    def reset_db_command(demo):
        """Reset and re-seed the SQLite database cleanly."""
        db.reset_db(app.config["DB_PATH"], with_demo=demo)
        click.echo(f"Reset database ({'demo' if demo else 'base'}) at {app.config['DB_PATH']}")

    register_blueprints(app)
    return app


app = create_app()


if __name__ == "__main__":
    app.run(debug=False)
