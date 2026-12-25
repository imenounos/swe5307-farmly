"""Authentication API blueprint."""

import math

from flask import Blueprint, jsonify, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash

from constants import DEFAULT_LATITUDE, DEFAULT_LONGITUDE
from db import get_db
from security import role_home, rotate_csrf_token

bp = Blueprint("auth_api", __name__, url_prefix="/api/auth")


def _parse_coordinates(lat_value, lng_value):
    try:
        lat = float(lat_value)
        lng = float(lng_value)
    except (TypeError, ValueError):
        return DEFAULT_LATITUDE, DEFAULT_LONGITUDE
    if not (math.isfinite(lat) and math.isfinite(lng)):
        return DEFAULT_LATITUDE, DEFAULT_LONGITUDE
    if not (-90.0 <= lat <= 90.0 and -180.0 <= lng <= 180.0):
        return DEFAULT_LATITUDE, DEFAULT_LONGITUDE
    return lat, lng


@bp.route("/register", methods=["POST"])
def api_register():
    data = request.get_json(silent=True) or {}
    full_name = (data.get("full_name") or "").strip()
    email = (data.get("email") or "").strip().lower()
    password = data.get("password") or ""
    role = (data.get("role") or "member").strip().lower()

    if role not in ("member", "producer"):
        return jsonify({"error": "Self-registration is allowed only for members and producers."}), 400
    if not full_name or not email or "@" not in email or len(password) < 6:
        return jsonify({"error": "Provide a valid name, email, and password (at least 6 characters)."}), 400

    db = get_db()
    if db.execute("SELECT id FROM users WHERE email = ?", (email,)).fetchone():
        return jsonify({"error": "An account with this email already exists."}), 409

    pw_hash = generate_password_hash(password)
    cur = db.execute(
        "INSERT INTO users (full_name, email, password_hash, role) VALUES (?, ?, ?, ?)",
        (full_name, email, pw_hash, role),
    )
    user_id = cur.lastrowid

    if role == "producer":
        farm_name = (data.get("farm_name") or f"{full_name}'s Farm").strip()
        category = (data.get("category") or "Vegetables").strip()
        location_text = (data.get("location_text") or "Athens, Greece").strip()
        lat, lng = _parse_coordinates(
            data.get("latitude", DEFAULT_LATITUDE),
            data.get("longitude", DEFAULT_LONGITUDE),
        )
        db.execute(
            """INSERT INTO producer_profiles
            (user_id, farm_name, category, description, location_text, latitude, longitude, phone)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                user_id,
                farm_name,
                category,
                (data.get("description") or "").strip(),
                location_text,
                lat,
                lng,
                (data.get("phone") or "").strip(),
            ),
        )
    db.commit()

    session.clear()
    session["user"] = {"id": user_id, "full_name": full_name, "email": email, "role": role}
    rotate_csrf_token()
    return jsonify({"message": "Account created.", "redirect": role_home(role), "user": session["user"]}), 201


@bp.route("/login", methods=["POST"])
def api_login():
    data = request.get_json(silent=True) or {}
    email = (data.get("email") or "").strip().lower()
    password = data.get("password") or ""

    db = get_db()
    user = db.execute(
        "SELECT id, full_name, email, password_hash, role, is_blocked FROM users WHERE email = ?",
        (email,),
    ).fetchone()

    if not user or not check_password_hash(user["password_hash"], password):
        return jsonify({"error": "Invalid email or password."}), 401
    if user["is_blocked"]:
        return jsonify({"error": "Your account is currently blocked. Contact an administrator."}), 403

    session.clear()
    session["user"] = {
        "id": user["id"],
        "full_name": user["full_name"],
        "email": user["email"],
        "role": user["role"],
    }
    rotate_csrf_token()
    return jsonify({"user": session["user"], "redirect": role_home(user["role"])})


@bp.route("/logout", methods=["POST"])
def api_logout():
    session.clear()
    return jsonify({"redirect": url_for("pages.landing")})
