"""Producer catalog and order-management API blueprint."""

import sqlite3

from flask import Blueprint, jsonify, request, session

from db import attach_order_items, get_db
from security import roles_required

bp = Blueprint("producer_api", __name__, url_prefix="/api/producer")


def _get_producer_profile_id(db, user_id):
    row = db.execute("SELECT id FROM producer_profiles WHERE user_id = ?", (user_id,)).fetchone()
    return row["id"] if row else None


def _parse_product_payload(data):
    name = (data.get("name") or "").strip()
    category = (data.get("category") or "Vegetables").strip()
    description = (data.get("description") or "").strip()
    unit = (data.get("unit") or "item").strip()
    try:
        price = float(data.get("price", -1))
        stock = int(data.get("stock", -1))
    except (TypeError, ValueError):
        return None, "Price and stock must be valid numbers."
    if not name or price < 0 or stock < 0:
        return None, "Name, non-negative price, and non-negative stock are required."
    return (name, category, description, round(price, 2), unit, stock), None


@bp.route("/products", methods=["GET", "POST"])
@roles_required("producer")
def api_producer_products():
    db = get_db()
    pid = _get_producer_profile_id(db, session["user"]["id"])
    if request.method == "GET":
        rows = [
            dict(r)
            for r in db.execute(
                "SELECT * FROM products WHERE producer_id = ? ORDER BY name ASC",
                (pid,),
            ).fetchall()
        ]
        return jsonify({"products": rows})

    parsed, err = _parse_product_payload(request.get_json(silent=True) or {})
    if err:
        return jsonify({"error": err}), 400
    name, category, description, price, unit, stock = parsed
    cur = db.execute(
        """INSERT INTO products (producer_id, name, category, description, price, unit, stock)
           VALUES (?, ?, ?, ?, ?, ?, ?)""",
        (pid, name, category, description, price, unit, stock),
    )
    db.commit()
    return jsonify({"id": cur.lastrowid, "message": "Product added."}), 201


@bp.route("/products/<int:product_id>", methods=["PUT", "DELETE"])
@roles_required("producer")
def api_producer_product_item(product_id):
    db = get_db()
    pid = _get_producer_profile_id(db, session["user"]["id"])
    existing = db.execute(
        "SELECT id FROM products WHERE id = ? AND producer_id = ?",
        (product_id, pid),
    ).fetchone()
    if not existing:
        return jsonify({"error": "Product not found."}), 404

    if request.method == "DELETE":
        try:
            db.execute("DELETE FROM products WHERE id = ?", (product_id,))
            db.commit()
        except sqlite3.IntegrityError:
            db.rollback()
            return jsonify({
                "error": "This product cannot be deleted because it appears in existing orders. Set its stock to 0 instead."
            }), 409
        return jsonify({"message": "Product deleted."})

    parsed, err = _parse_product_payload(request.get_json(silent=True) or {})
    if err:
        return jsonify({"error": err}), 400
    name, category, description, price, unit, stock = parsed
    db.execute(
        """UPDATE products
           SET name = ?, category = ?, description = ?, price = ?, unit = ?, stock = ?
           WHERE id = ?""",
        (name, category, description, price, unit, stock, product_id),
    )
    db.commit()
    return jsonify({"message": "Product updated."})


@bp.route("/orders")
@roles_required("producer")
def api_producer_orders():
    status_filter = (request.args.get("status") or "").strip()
    db = get_db()
    pid = _get_producer_profile_id(db, session["user"]["id"])
    sql = """SELECT o.*, u.full_name AS member_name
              FROM orders o JOIN users u ON u.id = o.member_id
              WHERE o.producer_id = ?"""
    params = [pid]
    if status_filter == "Pending":
        sql += " AND o.status = 'Pending'"
    elif status_filter == "history":
        sql += " AND o.status != 'Pending'"
    sql += " ORDER BY o.created_at DESC, o.id DESC"
    orders = [dict(r) for r in db.execute(sql, params).fetchall()]
    attach_order_items(db, orders)
    return jsonify({"orders": orders})


@bp.route("/orders/<int:order_id>/ready", methods=["POST"])
@roles_required("producer")
def api_mark_order_ready(order_id):
    db = get_db()
    pid = _get_producer_profile_id(db, session["user"]["id"])
    order = db.execute(
        "SELECT id, status FROM orders WHERE id = ? AND producer_id = ?",
        (order_id, pid),
    ).fetchone()
    if not order:
        return jsonify({"error": "Order not found."}), 404
    updated = db.execute(
        """UPDATE orders SET status = 'Ready', updated_at = CURRENT_TIMESTAMP
           WHERE id = ? AND producer_id = ? AND status = 'Pending'""",
        (order_id, pid),
    )
    if updated.rowcount != 1:
        return jsonify({"error": "Only pending orders can be marked ready."}), 400
    db.commit()
    return jsonify({"status": "Ready"})
