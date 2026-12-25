"""Producer/product discovery and favorites API blueprint."""

from flask import Blueprint, jsonify, request, session

from db import get_db
from security import login_required, roles_required

bp = Blueprint("discovery_api", __name__, url_prefix="/api")


@bp.route("/producers")
@login_required
def api_list_producers():
    q = (request.args.get("q") or "").strip()
    category = (request.args.get("category") or "").strip()
    user_id = session["user"]["id"]
    like_q = f"%{q}%"

    sql = """
        SELECT p.id, p.farm_name, p.category, p.description, p.location_text,
               p.latitude, p.longitude, p.phone, u.full_name AS owner_name,
               ROUND(COALESCE(AVG(r.rating), 0), 1) AS avg_rating,
               COUNT(DISTINCT r.id) AS review_count,
               CASE WHEN f.id IS NOT NULL THEN 1 ELSE 0 END AS is_favorite
        FROM producer_profiles p
        JOIN users u ON u.id = p.user_id
        LEFT JOIN reviews r ON r.producer_id = p.id
        LEFT JOIN favorites f ON f.producer_id = p.id AND f.member_id = ?
        WHERE u.is_blocked = 0
    """
    params = [user_id]
    if q:
        sql += " AND (p.farm_name LIKE ? OR p.location_text LIKE ? OR p.category LIKE ? OR u.full_name LIKE ?)"
        params.extend([like_q, like_q, like_q, like_q])
    if category and category.lower() != "all":
        sql += " AND p.category = ?"
        params.append(category)
    sql += " GROUP BY p.id ORDER BY p.farm_name ASC"

    rows = [dict(r) for r in get_db().execute(sql, params).fetchall()]
    return jsonify({"producers": rows})


@bp.route("/products")
@login_required
def api_list_products():
    q = (request.args.get("q") or "").strip()
    category = (request.args.get("category") or "").strip()
    like_q = f"%{q}%"

    sql = """
        SELECT pr.id, pr.producer_id, pr.name, pr.category, pr.description,
               pr.price, pr.unit, pr.stock, p.farm_name, p.location_text
        FROM products pr
        JOIN producer_profiles p ON p.id = pr.producer_id
        JOIN users u ON u.id = p.user_id
        WHERE u.is_blocked = 0
    """
    params = []
    if q:
        sql += " AND (pr.name LIKE ? OR pr.category LIKE ? OR p.farm_name LIKE ?)"
        params.extend([like_q, like_q, like_q])
    if category and category.lower() != "all":
        sql += " AND pr.category = ?"
        params.append(category)
    sql += " ORDER BY pr.name ASC"

    rows = [dict(r) for r in get_db().execute(sql, params).fetchall()]
    return jsonify({"products": rows})


@bp.route("/producers/<int:producer_id>")
@login_required
def api_producer_detail(producer_id):
    user_id = session["user"]["id"]
    db = get_db()
    producer = db.execute(
        """SELECT p.id, p.farm_name, p.category, p.description, p.location_text,
                  p.latitude, p.longitude, p.phone, u.full_name AS owner_name,
                  ROUND(COALESCE(AVG(r.rating), 0), 1) AS avg_rating,
                  COUNT(DISTINCT r.id) AS review_count,
                  CASE WHEN f.id IS NOT NULL THEN 1 ELSE 0 END AS is_favorite
           FROM producer_profiles p
           JOIN users u ON u.id = p.user_id
           LEFT JOIN reviews r ON r.producer_id = p.id
           LEFT JOIN favorites f ON f.producer_id = p.id AND f.member_id = ?
           WHERE p.id = ? AND u.is_blocked = 0
           GROUP BY p.id""",
        (user_id, producer_id),
    ).fetchone()
    if not producer:
        return jsonify({"error": "Producer not found."}), 404

    products = [
        dict(r)
        for r in db.execute(
            """SELECT id, producer_id, name, category, description, price, unit, stock
               FROM products WHERE producer_id = ? ORDER BY name ASC""",
            (producer_id,),
        ).fetchall()
    ]
    reviews = [
        dict(r)
        for r in db.execute(
            """SELECT r.id, r.rating, r.comment, r.created_at, u.full_name AS member_name
               FROM reviews r JOIN users u ON u.id = r.member_id
               WHERE r.producer_id = ? ORDER BY r.created_at DESC""",
            (producer_id,),
        ).fetchall()
    ]
    return jsonify({"producer": dict(producer), "products": products, "reviews": reviews})


@bp.route("/favorites")
@roles_required("member")
def api_get_favorites():
    user_id = session["user"]["id"]
    rows = [
        dict(r)
        for r in get_db().execute(
            """SELECT p.id, p.farm_name, p.category, p.location_text, p.description,
                      ROUND(COALESCE(AVG(r.rating), 0), 1) AS avg_rating,
                      COUNT(DISTINCT r.id) AS review_count
               FROM favorites f
               JOIN producer_profiles p ON p.id = f.producer_id
               JOIN users u ON u.id = p.user_id
               LEFT JOIN reviews r ON r.producer_id = p.id
               WHERE f.member_id = ? AND u.is_blocked = 0
               GROUP BY p.id ORDER BY p.farm_name ASC""",
            (user_id,),
        ).fetchall()
    ]
    return jsonify({"favorites": rows})


@bp.route("/favorites/<int:producer_id>", methods=["POST"])
@roles_required("member")
def api_toggle_favorite(producer_id):
    user_id = session["user"]["id"]
    db = get_db()
    producer = db.execute(
        """SELECT p.id FROM producer_profiles p
           JOIN users u ON u.id = p.user_id
           WHERE p.id = ? AND u.is_blocked = 0""",
        (producer_id,),
    ).fetchone()
    if not producer:
        return jsonify({"error": "Producer not found."}), 404

    existing = db.execute(
        "SELECT id FROM favorites WHERE member_id = ? AND producer_id = ?",
        (user_id, producer_id),
    ).fetchone()
    if existing:
        db.execute("DELETE FROM favorites WHERE id = ?", (existing["id"],))
        is_fav = False
    else:
        db.execute("INSERT INTO favorites (member_id, producer_id) VALUES (?, ?)", (user_id, producer_id))
        is_fav = True
    db.commit()
    return jsonify({"is_favorite": is_fav})
