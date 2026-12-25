"""Authentication, RBAC, CSRF, and HTTP security header helpers."""

import secrets
from functools import wraps

from flask import current_app, jsonify, redirect, request, session, url_for

from constants import ROLE_HOME_ENDPOINTS
from db import get_db


def role_home(role):
    """Resolve the home URL for a given role."""
    endpoint = ROLE_HOME_ENDPOINTS.get(role, "pages.landing")
    return url_for(endpoint)


def get_csrf_token():
    """Return the active session's CSRF token, generating one if absent."""
    if "csrf_token" not in session:
        session["csrf_token"] = secrets.token_hex(24)
    return session["csrf_token"]


def rotate_csrf_token():
    """Generate a fresh CSRF token (e.g. after login to prevent fixation)."""
    session["csrf_token"] = secrets.token_hex(24)
    return session["csrf_token"]


def require_csrf():
    """Validate CSRF token from X-CSRF-Token header or JSON body."""
    token = request.headers.get("X-CSRF-Token")
    if token is None:
        if not current_app.config.get("CSRF_ENABLED", True):
            return True
        token = (request.get_json(silent=True) or {}).get("csrf_token")
    expected = session.get("csrf_token")
    return bool(token and expected and secrets.compare_digest(token, expected))


def add_security_headers(response):
    """Attach baseline HTTP security headers to every response."""
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    return response


def login_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        user = session.get("user")
        if not user:
            if request.path.startswith("/api/"):
                return jsonify({"error": "Authentication required."}), 401
            return redirect(url_for("pages.login_page"))
        db = get_db()
        row = db.execute("SELECT id, is_blocked, role FROM users WHERE id = ?", (user["id"],)).fetchone()
        if not row or row["is_blocked"]:
            session.clear()
            if request.path.startswith("/api/"):
                return jsonify({"error": "Your account has been blocked or removed."}), 403
            return redirect(url_for("pages.login_page"))
        return fn(*args, **kwargs)

    return wrapper


def roles_required(*roles):
    def decorator(fn):
        @wraps(fn)
        @login_required
        def wrapper(*args, **kwargs):
            user = session.get("user")
            if user["role"] not in roles:
                if request.path.startswith("/api/"):
                    return jsonify({"error": "Forbidden for your role."}), 403
                return redirect(role_home(user["role"]))
            return fn(*args, **kwargs)

        return wrapper

    return decorator
