import secrets

from flask import Flask

from config import Config


def create_app():
    app = Flask(__name__)
    app.config.from_object(Config)

    # Fallback secret key for dev environments where .env is absent
    if not app.config.get("SECRET_KEY"):
        app.config["SECRET_KEY"] = secrets.token_hex(32)

    from app import db
    db.init_app(app)

    from app.auth import bp as auth_bp, load_logged_in_user
    app.register_blueprint(auth_bp)
    app.before_request(load_logged_in_user)

    from app.main import main
    app.register_blueprint(main)

    from app.businesses import bp as businesses_bp
    app.register_blueprint(businesses_bp)

    from app.services import bp as services_bp
    app.register_blueprint(services_bp)

    from app.users import bp as users_bp
    app.register_blueprint(users_bp)

    from app.admin import bp as admin_bp
    app.register_blueprint(admin_bp)

    from app.employees import bp as employees_bp
    app.register_blueprint(employees_bp)

    from app.employee_reports import bp as employee_reports_bp
    app.register_blueprint(employee_reports_bp)

    from app.queues import bp as queues_bp
    app.register_blueprint(queues_bp)

    from app.appointments import bp as appointments_bp
    app.register_blueprint(appointments_bp)

    return app
