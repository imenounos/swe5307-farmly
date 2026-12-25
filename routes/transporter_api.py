"""Transporter deliveries API blueprint."""

from flask import Blueprint, jsonify, request, session

from db import attach_order_items, get_db
from security import roles_required

bp = Blueprint("transporter_api", __name__, url_prefix="/api/transporter")


@bp.route("/orders")
@roles_required("transporter")
def api_transporter_orders():
    scope = (request.args.get("scope") or "ready").strip()
    db = get_db()
    if scope == "mine":
        rows = db.execute(
            """SELECT o.*, p.farm_name, p.location_text AS pickup_location,
                      p.latitude, p.longitude, u.full_name AS member_name
               FROM orders o
               JOIN producer_profiles p ON p.id = o.producer_id
               JOIN users u ON u.id = o.member_id
               WHERE o.transporter_id = ?
               ORDER BY CASE o.status WHEN 'Picked up' THEN 0 ELSE 1 END, o.updated_at DESC""",
            (session["user"]["id"],),
        ).fetchall()
    else:
        rows = db.execute(
            """SELECT o.*, p.farm_name, p.location_text AS pickup_location,
                      p.latitude, p.longitude, u.full_name AS member_name
               FROM orders o
               JOIN producer_profiles p ON p.id = o.producer_id
               JOIN users u ON u.id = o.member_id
               WHERE o.status = 'Ready'
               ORDER BY o.updated_at ASC"""
        ).fetchall()
    orders = [dict(r) for r in rows]
    attach_order_items(db, orders)
    return jsonify({"orders": orders})


@bp.route("/orders/<int:order_id>/pickup", methods=["POST"])
@roles_required("transporter")
def api_pickup_order(order_id):
    db = get_db()
    updated = db.execute(
        """UPDATE orders
           SET status = 'Picked up', transporter_id = ?, updated_at = CURRENT_TIMESTAMP
           WHERE id = ? AND status = 'Ready'""",
        (session["user"]["id"], order_id),
    )
    if updated.rowcount != 1:
        return jsonify({"error": "Order is not ready for pickup."}), 400
    db.commit()
    return jsonify({"status": "Picked up"})


@bp.route("/orders/<int:order_id>/deliver", methods=["POST"])
@roles_required("transporter")
def api_deliver_order(order_id):
    db = get_db()
    updated = db.execute(
        """UPDATE orders
           SET status = 'Delivered', updated_at = CURRENT_TIMESTAMP
           WHERE id = ? AND status = 'Picked up' AND transporter_id = ?""",
        (order_id, session["user"]["id"]),
    )
    if updated.rowcount != 1:
        return jsonify({"error": "Order cannot be marked delivered."}), 400
    db.commit()
    return jsonify({"status": "Delivered"})
