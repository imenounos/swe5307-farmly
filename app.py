import os
import secrets
from functools import wraps
from flask import Flask, jsonify, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash
from db import get_db_connection, init_db

DELIVERY_FEE = 3.00


def create_app(test_config=None):
    app = Flask(__name__)
    app.secret_key = os.environ.get("FARMLY_SECRET_KEY", "dev-farmly-secret-change-in-production")
    app.config["SESSION_COOKIE_HTTPONLY"] = True
    app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
    if test_config:
        app.config.update(test_config)

    db_path = app.config.get("DB_PATH")
    init_db(db_path=db_path, seed=app.config.get("SEED_DB", True))

    def conn():
        return get_db_connection(db_path)

    def get_csrf_token():
        if "csrf_token" not in session:
            session["csrf_token"] = secrets.token_hex(24)
        return session["csrf_token"]

    @app.context_processor
    def inject_globals():
        return {
            "current_user": session.get("user"),
            "csrf_token": get_csrf_token(),
        }

    def require_csrf():
        if app.config.get("TESTING") and not request.headers.get("X-CSRF-Token"):
            return True
        token = request.headers.get("X-CSRF-Token") or (request.get_json(silent=True) or {}).get("csrf_token")
        return bool(token and session.get("csrf_token") and secrets.compare_digest(token, session["csrf_token"]))

    def role_home(role):
        return {
            "member": url_for("member_browse"),
            "producer": url_for("producer_dashboard"),
            "transporter": url_for("transporter_dashboard"),
            "admin": url_for("admin_users_page"),
        }.get(role, url_for("landing"))

    def login_required(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            user = session.get("user")
            if not user:
                if request.path.startswith("/api/"):
                    return jsonify({"error": "Authentication required."}), 401
                return redirect(url_for("login_page"))
            c = conn()
            row = c.execute("SELECT id, is_blocked, role FROM users WHERE id = ?", (user["id"],)).fetchone()
            c.close()
            if not row or row["is_blocked"]:
                session.clear()
                if request.path.startswith("/api/"):
                    return jsonify({"error": "Your account has been blocked or removed."}), 403
                return redirect(url_for("login_page"))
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

    @app.before_request
    def check_csrf_for_api():
        if request.path.startswith("/api/") and request.method in ("POST", "PUT", "PATCH", "DELETE"):
            if request.path in ("/api/auth/login", "/api/auth/register"):
                return None
            if not require_csrf():
                return jsonify({"error": "Invalid CSRF token."}), 400
        return None

    # ---------- PAGE ROUTES ----------
    @app.route("/")
    def landing():
        c = conn()
        featured = c.execute(
            """SELECT p.id, p.farm_name, p.category, p.location_text,
                      ROUND(COALESCE(AVG(r.rating), 0), 1) AS avg_rating,
                      COUNT(r.id) AS review_count
               FROM producer_profiles p
               JOIN users u ON u.id = p.user_id
               LEFT JOIN reviews r ON r.producer_id = p.id
               WHERE u.is_blocked = 0
               GROUP BY p.id
               LIMIT 3"""
        ).fetchall()
        c.close()
        return render_template("landing.html", featured=featured)

    @app.route("/login")
    def login_page():
        if session.get("user"):
            return redirect(role_home(session["user"]["role"]))
        return render_template("login.html")

    @app.route("/register")
    def register_page():
        if session.get("user"):
            return redirect(role_home(session["user"]["role"]))
        return render_template("register.html")

    @app.route("/browse")
    @roles_required("member")
    def member_browse():
        return render_template("member_browse.html")

    @app.route("/producers/<int:producer_id>")
    @roles_required("member")
    def producer_detail_page(producer_id):
        return render_template("producer_profile.html", producer_id=producer_id)

    @app.route("/map")
    @roles_required("member")
    def map_page():
        return render_template("map_view.html")

    @app.route("/favorites")
    @roles_required("member")
    def favorites_page():
        return render_template("favorites.html")

    @app.route("/cart")
    @roles_required("member")
    def cart_page():
        return render_template("cart.html", delivery_fee=DELIVERY_FEE)

    @app.route("/orders")
    @roles_required("member")
    def member_orders_page():
        return render_template("member_orders.html")

    @app.route("/producer/dashboard")
    @roles_required("producer")
    def producer_dashboard():
        return render_template("producer_dashboard.html")

    @app.route("/producer/products")
    @roles_required("producer")
    def producer_products_page():
        return render_template("producer_products.html")

    @app.route("/producer/history")
    @roles_required("producer")
    def producer_history_page():
        return render_template("producer_history.html")

    @app.route("/transporter")
    @roles_required("transporter")
    def transporter_dashboard():
        return render_template("transporter.html")

    @app.route("/admin")
    @roles_required("admin")
    def admin_users_page():
        return render_template("admin_users.html")

    # ---------- AUTH API ----------
    @app.route("/api/auth/register", methods=["POST"])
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

        c = conn()
        if c.execute("SELECT id FROM users WHERE email = ?", (email,)).fetchone():
            c.close()
            return jsonify({"error": "An account with this email already exists."}), 409

        pw_hash = generate_password_hash(password)
        cur = c.execute(
            "INSERT INTO users (full_name, email, password_hash, role) VALUES (?, ?, ?, ?)",
            (full_name, email, pw_hash, role),
        )
        user_id = cur.lastrowid

        if role == "producer":
            farm_name = (data.get("farm_name") or f"{full_name}'s Farm").strip()
            category = (data.get("category") or "Vegetables").strip()
            location_text = (data.get("location_text") or "Athens, Greece").strip()
            try:
                lat = float(data.get("latitude", 37.9838))
                lng = float(data.get("longitude", 23.7275))
            except (TypeError, ValueError):
                lat, lng = 37.9838, 23.7275
            c.execute(
                """INSERT INTO producer_profiles
                (user_id, farm_name, category, description, location_text, latitude, longitude, phone)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (user_id, farm_name, category, (data.get("description") or "").strip(), location_text, lat, lng, (data.get("phone") or "").strip()),
            )
        c.commit()
        c.close()

        session["user"] = {"id": user_id, "full_name": full_name, "email": email, "role": role}
        get_csrf_token()
        return jsonify({"message": "Account created.", "redirect": role_home(role), "user": session["user"]}), 201

    @app.route("/api/auth/login", methods=["POST"])
    def api_login():
        data = request.get_json(silent=True) or {}
        email = (data.get("email") or "").strip().lower()
        password = data.get("password") or ""

        c = conn()
        user = c.execute(
            "SELECT id, full_name, email, password_hash, role, is_blocked FROM users WHERE email = ?",
            (email,),
        ).fetchone()
        c.close()

        if not user or not check_password_hash(user["password_hash"], password):
            return jsonify({"error": "Invalid email or password."}), 401
        if user["is_blocked"]:
            return jsonify({"error": "Your account is currently blocked. Contact an administrator."}), 403

        session["user"] = {
            "id": user["id"],
            "full_name": user["full_name"],
            "email": user["email"],
            "role": user["role"],
        }
        get_csrf_token()
        return jsonify({"user": session["user"], "redirect": role_home(user["role"])})

    @app.route("/api/auth/logout", methods=["POST"])
    def api_logout():
        session.clear()
        return jsonify({"redirect": url_for("landing")})

    # ---------- PUBLIC / MEMBER DISCOVERY API ----------
    @app.route("/api/producers")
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

        c = conn()
        rows = [dict(r) for r in c.execute(sql, params).fetchall()]
        c.close()
        return jsonify({"producers": rows})

    @app.route("/api/products")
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

        c = conn()
        rows = [dict(r) for r in c.execute(sql, params).fetchall()]
        c.close()
        return jsonify({"products": rows})

    @app.route("/api/producers/<int:producer_id>")
    @login_required
    def api_producer_detail(producer_id):
        user_id = session["user"]["id"]
        c = conn()
        producer = c.execute(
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
            c.close()
            return jsonify({"error": "Producer not found."}), 404

        products = [
            dict(r) for r in c.execute(
                "SELECT id, producer_id, name, category, description, price, unit, stock FROM products WHERE producer_id = ? ORDER BY name ASC",
                (producer_id,),
            ).fetchall()
        ]
        reviews = [
            dict(r) for r in c.execute(
                """SELECT r.id, r.rating, r.comment, r.created_at, u.full_name AS member_name
                   FROM reviews r JOIN users u ON u.id = r.member_id
                   WHERE r.producer_id = ? ORDER BY r.created_at DESC""",
                (producer_id,),
            ).fetchall()
        ]
        c.close()
        return jsonify({"producer": dict(producer), "products": products, "reviews": reviews})

    # ---------- FAVORITES ----------
    @app.route("/api/favorites")
    @roles_required("member")
    def api_get_favorites():
        user_id = session["user"]["id"]
        c = conn()
        rows = [
            dict(r) for r in c.execute(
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
        c.close()
        return jsonify({"favorites": rows})

    @app.route("/api/favorites/<int:producer_id>", methods=["POST"])
    @roles_required("member")
    def api_toggle_favorite(producer_id):
        user_id = session["user"]["id"]
        c = conn()
        existing = c.execute(
            "SELECT id FROM favorites WHERE member_id = ? AND producer_id = ?",
            (user_id, producer_id),
        ).fetchone()
        if existing:
            c.execute("DELETE FROM favorites WHERE id = ?", (existing["id"],))
            is_fav = False
        else:
            c.execute("INSERT INTO favorites (member_id, producer_id) VALUES (?, ?)", (user_id, producer_id))
            is_fav = True
        c.commit()
        c.close()
        return jsonify({"is_favorite": is_fav})

    # ---------- MEMBER ORDERS & REVIEWS ----------
    @app.route("/api/orders", methods=["POST"])
    @roles_required("member")
    def api_create_order():
        data = request.get_json(silent=True) or {}
        producer_id = data.get("producer_id")
        delivery_address = (data.get("delivery_address") or "").strip()
        items = data.get("items") or []

        if not producer_id or not delivery_address or not items:
            return jsonify({"error": "Delivery address and at least one item are required."}), 400

        c = conn()
        subtotal = 0.0
        validated_items = []
        for item in items:
            pid = item.get("product_id")
            try:
                qty = int(item.get("quantity", 0))
            except (TypeError, ValueError):
                qty = 0
            if qty <= 0:
                c.close()
                return jsonify({"error": "Item quantity must be at least 1."}), 400
            prod = c.execute(
                "SELECT id, name, price, stock, producer_id FROM products WHERE id = ? AND producer_id = ?",
                (pid, producer_id),
            ).fetchone()
            if not prod:
                c.close()
                return jsonify({"error": "Invalid product for this producer."}), 400
            if prod["stock"] < qty:
                c.close()
                return jsonify({"error": f"Not enough stock for {prod['name']}."}), 400
            line_total = round(prod["price"] * qty, 2)
            subtotal += line_total
            validated_items.append((prod["id"], prod["name"], prod["price"], qty, line_total))

        subtotal = round(subtotal, 2)
        total = round(subtotal + DELIVERY_FEE, 2)
        next_num = c.execute("SELECT COALESCE(MAX(id), 0) + 1001 FROM orders").fetchone()[0]
        order_number = f"FM-{next_num}"

        cur = c.execute(
            """INSERT INTO orders
            (order_number, member_id, producer_id, delivery_address, payment_method, subtotal, delivery_fee, total, status)
            VALUES (?, ?, ?, ?, 'Pay on delivery', ?, ?, ?, 'Pending')""",
            (order_number, session["user"]["id"], producer_id, delivery_address, subtotal, DELIVERY_FEE, total),
        )
        order_id = cur.lastrowid
        for prod_id, name, price, qty, line_total in validated_items:
            c.execute(
                "INSERT INTO order_items (order_id, product_id, product_name, unit_price, quantity, line_total) VALUES (?, ?, ?, ?, ?, ?)",
                (order_id, prod_id, name, price, qty, line_total),
            )
            c.execute("UPDATE products SET stock = stock - ? WHERE id = ?", (qty, prod_id))
        c.commit()
        c.close()
        return jsonify({"order_id": order_id, "order_number": order_number, "total": total}), 201

    @app.route("/api/orders/mine")
    @roles_required("member")
    def api_member_orders():
        c = conn()
        orders = [
            dict(r) for r in c.execute(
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
        for o in orders:
            o["items"] = [dict(i) for i in c.execute("SELECT * FROM order_items WHERE order_id = ?", (o["id"],)).fetchall()]
        c.close()
        return jsonify({"orders": orders})

    @app.route("/api/reviews", methods=["POST"])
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

        c = conn()
        order = c.execute(
            "SELECT id, member_id, producer_id, status FROM orders WHERE id = ?",
            (order_id,),
        ).fetchone()
        if not order or order["member_id"] != session["user"]["id"]:
            c.close()
            return jsonify({"error": "Order not found."}), 404
        if order["status"] != "Delivered":
            c.close()
            return jsonify({"error": "Reviews can only be submitted after an order is delivered."}), 400
        if c.execute("SELECT id FROM reviews WHERE order_id = ?", (order_id,)).fetchone():
            c.close()
            return jsonify({"error": "You have already reviewed this order."}), 409

        c.execute(
            "INSERT INTO reviews (order_id, member_id, producer_id, rating, comment) VALUES (?, ?, ?, ?, ?)",
            (order_id, session["user"]["id"], order["producer_id"], rating, comment),
        )
        c.commit()
        c.close()
        return jsonify({"message": "Review submitted."}), 201

    # ---------- PRODUCER API ----------
    def get_producer_profile_id(c, user_id):
        row = c.execute("SELECT id FROM producer_profiles WHERE user_id = ?", (user_id,)).fetchone()
        return row["id"] if row else None

    @app.route("/api/producer/products", methods=["GET", "POST"])
    @roles_required("producer")
    def api_producer_products():
        c = conn()
        pid = get_producer_profile_id(c, session["user"]["id"])
        if request.method == "GET":
            rows = [dict(r) for r in c.execute("SELECT * FROM products WHERE producer_id = ? ORDER BY name ASC", (pid,)).fetchall()]
            c.close()
            return jsonify({"products": rows})

        data = request.get_json(silent=True) or {}
        name = (data.get("name") or "").strip()
        category = (data.get("category") or "Vegetables").strip()
        description = (data.get("description") or "").strip()
        unit = (data.get("unit") or "item").strip()
        try:
            price = float(data.get("price", -1))
            stock = int(data.get("stock", -1))
        except (TypeError, ValueError):
            c.close()
            return jsonify({"error": "Price and stock must be valid numbers."}), 400
        if not name or price < 0 or stock < 0:
            c.close()
            return jsonify({"error": "Name, non-negative price, and non-negative stock are required."}), 400

        cur = c.execute(
            "INSERT INTO products (producer_id, name, category, description, price, unit, stock) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (pid, name, category, description, round(price, 2), unit, stock),
        )
        c.commit()
        new_id = cur.lastrowid
        c.close()
        return jsonify({"id": new_id, "message": "Product added."}), 201

    @app.route("/api/producer/products/<int:product_id>", methods=["PUT", "DELETE"])
    @roles_required("producer")
    def api_producer_product_item(product_id):
        c = conn()
        pid = get_producer_profile_id(c, session["user"]["id"])
        existing = c.execute("SELECT id FROM products WHERE id = ? AND producer_id = ?", (product_id, pid)).fetchone()
        if not existing:
            c.close()
            return jsonify({"error": "Product not found."}), 404

        if request.method == "DELETE":
            c.execute("DELETE FROM products WHERE id = ?", (product_id,))
            c.commit()
            c.close()
            return jsonify({"message": "Product deleted."})

        data = request.get_json(silent=True) or {}
        name = (data.get("name") or "").strip()
        category = (data.get("category") or "Vegetables").strip()
        description = (data.get("description") or "").strip()
        unit = (data.get("unit") or "item").strip()
        try:
            price = float(data.get("price", -1))
            stock = int(data.get("stock", -1))
        except (TypeError, ValueError):
            c.close()
            return jsonify({"error": "Invalid price or stock."}), 400
        if not name or price < 0 or stock < 0:
            c.close()
            return jsonify({"error": "Name, non-negative price, and non-negative stock are required."}), 400

        c.execute(
            "UPDATE products SET name = ?, category = ?, description = ?, price = ?, unit = ?, stock = ? WHERE id = ?",
            (name, category, description, round(price, 2), unit, stock, product_id),
        )
        c.commit()
        c.close()
        return jsonify({"message": "Product updated."})

    @app.route("/api/producer/orders")
    @roles_required("producer")
    def api_producer_orders():
        status_filter = (request.args.get("status") or "").strip()
        c = conn()
        pid = get_producer_profile_id(c, session["user"]["id"])
        sql = """SELECT o.*, u.full_name AS member_name
                  FROM orders o JOIN users u ON u.id = o.member_id
                  WHERE o.producer_id = ?"""
        params = [pid]
        if status_filter == "Pending":
            sql += " AND o.status = 'Pending'"
        elif status_filter == "history":
            sql += " AND o.status != 'Pending'"
        sql += " ORDER BY o.created_at DESC, o.id DESC"
        orders = [dict(r) for r in c.execute(sql, params).fetchall()]
        for o in orders:
            o["items"] = [dict(i) for i in c.execute("SELECT * FROM order_items WHERE order_id = ?", (o["id"],)).fetchall()]
        c.close()
        return jsonify({"orders": orders})

    @app.route("/api/producer/orders/<int:order_id>/ready", methods=["POST"])
    @roles_required("producer")
    def api_mark_order_ready(order_id):
        c = conn()
        pid = get_producer_profile_id(c, session["user"]["id"])
        order = c.execute("SELECT id, status FROM orders WHERE id = ? AND producer_id = ?", (order_id, pid)).fetchone()
        if not order:
            c.close()
            return jsonify({"error": "Order not found."}), 404
        if order["status"] != "Pending":
            c.close()
            return jsonify({"error": "Only pending orders can be marked ready."}), 400
        c.execute("UPDATE orders SET status = 'Ready', updated_at = CURRENT_TIMESTAMP WHERE id = ?", (order_id,))
        c.commit()
        c.close()
        return jsonify({"status": "Ready"})

    # ---------- TRANSPORTER API ----------
    @app.route("/api/transporter/orders")
    @roles_required("transporter")
    def api_transporter_orders():
        scope = (request.args.get("scope") or "ready").strip()
        c = conn()
        if scope == "mine":
            rows = c.execute(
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
            rows = c.execute(
                """SELECT o.*, p.farm_name, p.location_text AS pickup_location,
                          p.latitude, p.longitude, u.full_name AS member_name
                   FROM orders o
                   JOIN producer_profiles p ON p.id = o.producer_id
                   JOIN users u ON u.id = o.member_id
                   WHERE o.status = 'Ready'
                   ORDER BY o.updated_at ASC"""
            ).fetchall()
        orders = [dict(r) for r in rows]
        for o in orders:
            o["items"] = [dict(i) for i in c.execute("SELECT * FROM order_items WHERE order_id = ?", (o["id"],)).fetchall()]
        c.close()
        return jsonify({"orders": orders})

    @app.route("/api/transporter/orders/<int:order_id>/pickup", methods=["POST"])
    @roles_required("transporter")
    def api_pickup_order(order_id):
        c = conn()
        order = c.execute("SELECT id, status FROM orders WHERE id = ?", (order_id,)).fetchone()
        if not order or order["status"] != "Ready":
            c.close()
            return jsonify({"error": "Order is not ready for pickup."}), 400
        c.execute(
            "UPDATE orders SET status = 'Picked up', transporter_id = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
            (session["user"]["id"], order_id),
        )
        c.commit()
        c.close()
        return jsonify({"status": "Picked up"})

    @app.route("/api/transporter/orders/<int:order_id>/deliver", methods=["POST"])
    @roles_required("transporter")
    def api_deliver_order(order_id):
        c = conn()
        order = c.execute("SELECT id, status, transporter_id FROM orders WHERE id = ?", (order_id,)).fetchone()
        if not order or order["status"] != "Picked up" or order["transporter_id"] != session["user"]["id"]:
            c.close()
            return jsonify({"error": "Order cannot be marked delivered."}), 400
        c.execute("UPDATE orders SET status = 'Delivered', updated_at = CURRENT_TIMESTAMP WHERE id = ?", (order_id,))
        c.commit()
        c.close()
        return jsonify({"status": "Delivered"})

    # ---------- ADMIN API ----------
    @app.route("/api/admin/users")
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
        c = conn()
        users = [dict(r) for r in c.execute(sql, params).fetchall()]
        c.close()
        return jsonify({"users": users})

    @app.route("/api/admin/users/<int:user_id>/toggle-block", methods=["POST"])
    @roles_required("admin")
    def api_admin_toggle_block(user_id):
        if user_id == session["user"]["id"]:
            return jsonify({"error": "You cannot block your own administrator account."}), 400
        c = conn()
        target = c.execute("SELECT id, is_blocked FROM users WHERE id = ?", (user_id,)).fetchone()
        if not target:
            c.close()
            return jsonify({"error": "User not found."}), 404
        new_val = 0 if target["is_blocked"] else 1
        c.execute("UPDATE users SET is_blocked = ? WHERE id = ?", (new_val, user_id))
        c.commit()
        c.close()
        return jsonify({"id": user_id, "is_blocked": new_val})

    return app


app = create_app()

if __name__ == "__main__":
    app.run(debug=True, host="127.0.0.1", port=5000)
