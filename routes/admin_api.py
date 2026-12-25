"""Admin user-management API blueprint."""

from flask import Blueprint, jsonify, request, session

from db import get_db
from security import roles_required

bp = Blueprint("admin_api", __name__, url_prefix="/api/admin")


@bp.route("/users")
@roles_required("admin")
def api_admin_users():
    q = (request.args.get("q") or "").strip()
    role = (request.args.get("role") or "").strip().lower()
    sql = "SELECT id, full_name, email, role, is_blocked, created_at FROM users WHERE 1=1"
    params = []
    if q:
        like_q = f"%{q}%"
        sql += " AND (full_name LIKE ? OR email LIKE ?)"
        params.extend([like_q, like_q])
    if role and role != "all":
        sql += " AND role = ?"
        params.append(role)
    sql += " ORDER BY role ASC, full_name ASC"
    users = [dict(r) for r in get_db().execute(sql, params).fetchall()]
    return jsonify({"users": users})


@bp.route("/users/<int:user_id>/toggle-block", methods=["POST"])
@roles_required("admin")
def api_admin_toggle_block(user_id):
    if user_id == session["user"]["id"]:
        return jsonify({"error": "You cannot block your own administrator account."}), 400
    db = get_db()
    target = db.execute("SELECT id, is_blocked FROM users WHERE id = ?", (user_id,)).fetchone()
    if not target:
        return jsonify({"error": "User not found."}), 404
    new_val = 0 if target["is_blocked"] else 1
    db.execute("UPDATE users SET is_blocked = ? WHERE id = ?", (new_val, user_id))
    db.commit()
    return jsonify({"id": user_id, "is_blocked": new_val})
