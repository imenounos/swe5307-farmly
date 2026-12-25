"""Member orders and reviews API blueprint."""

import sqlite3
import uuid

from flask import Blueprint, jsonify, request, session

from constants import DELIVERY_FEE
from db import attach_order_items, get_db
from security import roles_required

bp = Blueprint("orders_api", __name__, url_prefix="/api")


@bp.route("/orders", methods=["POST"])
@roles_required("member")
def api_create_order():
    data = request.get_json(silent=True) or {}
    producer_id = data.get("producer_id")
    delivery_address = (data.get("delivery_address") or "").strip()
    items = data.get("items") or []

    if not producer_id or not delivery_address or not items:
        return jsonify({"error": "Delivery address and at least one item are required."}), 400

    db = get_db()
    # Reject orders targeting missing or blocked producers
    producer = db.execute(
        """SELECT p.id FROM producer_profiles p
           JOIN users u ON u.id = p.user_id
           WHERE p.id = ? AND u.is_blocked = 0""",
        (producer_id,),
    ).fetchone()
    if not producer:
        return jsonify({"error": "Producer not found."}), 404

    subtotal = 0.0
    validated_items = []
    for item in items:
        pid = item.get("product_id")
        try:
            qty = int(item.get("quantity", 0))
        except (TypeError, ValueError):
            qty = 0
        if qty <= 0:
            return jsonify({"error": "Item quantity must be at least 1."}), 400
        prod = db.execute(
            "SELECT id, name, price, stock, producer_id FROM products WHERE id = ? AND producer_id = ?",
            (pid, producer_id),
        ).fetchone()
        if not prod:
            return jsonify({"error": "Invalid product for this producer."}), 400
        if prod["stock"] < qty:
            return jsonify({"error": f"Not enough stock for {prod['name']}."}), 400
        line_total = round(prod["price"] * qty, 2)
        subtotal += line_total
        validated_items.append((prod["id"], prod["name"], prod["price"], qty, line_total))

    subtotal = round(subtotal, 2)
    total = round(subtotal + DELIVERY_FEE, 2)
    placeholder_number = f"TMP-{uuid.uuid4().hex}"

    try:
        db.execute("BEGIN IMMEDIATE")
        cur = db.execute(
            """INSERT INTO orders
            (order_number, member_id, producer_id, delivery_address, payment_method, subtotal, delivery_fee, total, status)
            VALUES (?, ?, ?, ?, 'Pay on delivery', ?, ?, ?, 'Pending')""",
            (placeholder_number, session["user"]["id"], producer_id, delivery_address, subtotal, DELIVERY_FEE, total),
        )
        order_id = cur.lastrowid
        order_number = f"FM-{1000 + order_id}"
        db.execute("UPDATE orders SET order_number = ? WHERE id = ?", (order_number, order_id))

        for prod_id, name, price, qty, line_total in validated_items:
            updated = db.execute(
                "UPDATE products SET stock = stock - ? WHERE id = ? AND stock >= ?",
                (qty, prod_id, qty),
            )
            if updated.rowcount != 1:
                db.rollback()
                return jsonify({"error": f"Not enough stock for {name}."}), 400
            db.execute(
                """INSERT INTO order_items
                (order_id, product_id, product_name, unit_price, quantity, line_total)
                VALUES (?, ?, ?, ?, ?, ?)""",
                (order_id, prod_id, name, price, qty, line_total),
            )
        db.commit()
    except sqlite3.Error:
        db.rollback()
        raise

    return jsonify({"order_id": order_id, "order_number": order_number, "total": total}), 201


@bp.route("/orders/mine")
@roles_required("member")
def api_member_orders():
    db = get_db()
    orders = [
        dict(r)
        for r in db.execute(
            """SELECT o.*, p.farm_name, p.location_text AS pickup_location,
                      CASE WHEN r.id IS NOT NULL THEN 1 ELSE 0 END AS has_review
               FROM orders o
               JOIN producer_profiles p ON p.id = o.producer_id
               LEFT JOIN reviews r ON r.order_id = o.id
               WHERE o.member_id = ?
               ORDER BY o.created_at DESC, o.id DESC""",
            (session["user"]["id"],),
        ).fetchall()
    ]
    attach_order_items(db, orders)
    return jsonify({"orders": orders})


@bp.route("/reviews", methods=["POST"])
@roles_required("member")
def api_create_review():
    data = request.get_json(silent=True) or {}
    order_id = data.get("order_id")
    try:
        rating = int(data.get("rating", 0))
    except (TypeError, ValueError):
        rating = 0
    comment = (data.get("comment") or "").strip()

    if not order_id or not (1 <= rating <= 5) or not comment:
        return jsonify({"error": "Provide a rating (1-5) and a comment."}), 400

    db = get_db()
    order = db.execute(
        "SELECT id, member_id, producer_id, status FROM orders WHERE id = ?",
        (order_id,),
    ).fetchone()
    if not order or order["member_id"] != session["user"]["id"]:
        return jsonify({"error": "Order not found."}), 404
    if order["status"] != "Delivered":
        return jsonify({"error": "Reviews can only be submitted after an order is delivered."}), 400
    if db.execute("SELECT id FROM reviews WHERE order_id = ?", (order_id,)).fetchone():
        return jsonify({"error": "You have already reviewed this order."}), 409

    db.execute(
        "INSERT INTO reviews (order_id, member_id, producer_id, rating, comment) VALUES (?, ?, ?, ?, ?)",
        (order_id, session["user"]["id"], order["producer_id"], rating, comment),
    )
    db.commit()
    return jsonify({"message": "Review submitted."}), 201
