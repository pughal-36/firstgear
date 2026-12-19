from routes.auth import auth_bp
from routes.instructor import instructor_bp
from routes.learner import learner_bp
from routes.owner import owner_bp
from routes.parent import parent_bp
from routes.staff import staff_bp


def register_blueprints(app):
    """Register all modular route blueprints on the Flask application."""
    app.register_blueprint(auth_bp)
    app.register_blueprint(learner_bp)
    app.register_blueprint(parent_bp)
    app.register_blueprint(staff_bp)
    app.register_blueprint(instructor_bp)
    app.register_blueprint(owner_bp)
