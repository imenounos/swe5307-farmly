"""Farmly Flask application factory and entry point."""

import os
import sqlite3

from flask import Flask, jsonify, request, session

from db import close_db, init_db
from routes import admin_api, auth_api, discovery_api, orders_api, pages, producer_api, transporter_api
from security import add_security_headers, get_csrf_token, require_csrf

DEV_SECRET_KEY = "dev-farmly-secret-change-in-production"
CSRF_EXEMPT_PATHS = frozenset({"/api/auth/login", "/api/auth/register"})


def create_app(test_config=None):
    app = Flask(__name__)

    env = os.environ.get("FARMLY_ENV", "development").lower()
    secret_key = os.environ.get("FARMLY_SECRET_KEY")

    app.config.from_mapping(
        ENV=env,
        SECRET_KEY=secret_key or DEV_SECRET_KEY,
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=os.environ.get("FARMLY_COOKIE_SECURE", "0") == "1",
        CSRF_ENABLED=True,
        SHOW_DEMO_ACCOUNTS=(env != "production"),
        SEED_DB=True,
    )
    if test_config:
        app.config.update(test_config)

    if app.config.get("ENV") == "production" and app.config.get("SECRET_KEY") == DEV_SECRET_KEY:
        raise RuntimeError("FARMLY_SECRET_KEY must be set when FARMLY_ENV=production.")

    init_db(db_path=app.config.get("DB_PATH"), seed=app.config.get("SEED_DB", True))

    app.teardown_appcontext(close_db)
    app.after_request(add_security_headers)

    @app.context_processor
    def inject_globals():
        return {
            "current_user": session.get("user"),
            "csrf_token": get_csrf_token(),
        }

    @app.before_request
    def check_csrf_for_api():
        if request.path.startswith("/api/") and request.method in ("POST", "PUT", "PATCH", "DELETE"):
            if request.path in CSRF_EXEMPT_PATHS:
                return None
            if not require_csrf():
                return jsonify({"error": "Invalid CSRF token."}), 400
        return None

    @app.errorhandler(404)
    def handle_not_found(err):
        if request.path.startswith("/api/"):
            return jsonify({"error": "Endpoint not found."}), 404
        return err

    @app.errorhandler(405)
    def handle_method_not_allowed(err):
        if request.path.startswith("/api/"):
            return jsonify({"error": "Method not allowed."}), 405
        return err

    @app.errorhandler(sqlite3.IntegrityError)
    def handle_integrity_error(_err):
        if request.path.startswith("/api/"):
            return jsonify({"error": "Database constraint conflict."}), 409
        return "Database constraint conflict.", 409

    for module in (pages, auth_api, discovery_api, orders_api, producer_api, transporter_api, admin_api):
        app.register_blueprint(module.bp)

    return app


app = create_app()

if __name__ == "__main__":
    debug_mode = os.environ.get("FARMLY_DEBUG", "0") == "1"
    app.run(debug=debug_mode, host="127.0.0.1", port=5000)
