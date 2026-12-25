"""HTML page routes."""

from flask import Blueprint, current_app, redirect, render_template, session

from constants import CATEGORIES, DELIVERY_FEE
from db import get_db
from security import role_home, roles_required

bp = Blueprint("pages", __name__)


@bp.route("/")
def landing():
    db = get_db()
    featured = db.execute(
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
    return render_template("landing.html", featured=featured)


@bp.route("/login")
def login_page():
    if session.get("user"):
        return redirect(role_home(session["user"]["role"]))
    return render_template(
        "login.html",
        show_demo_accounts=current_app.config.get("SHOW_DEMO_ACCOUNTS", True),
    )


@bp.route("/register")
def register_page():
    if session.get("user"):
        return redirect(role_home(session["user"]["role"]))
    return render_template("register.html", categories=CATEGORIES)


@bp.route("/browse")
@roles_required("member")
def member_browse():
    return render_template("member_browse.html", categories=CATEGORIES)


@bp.route("/producers/<int:producer_id>")
@roles_required("member")
def producer_detail_page(producer_id):
    return render_template("producer_profile.html", producer_id=producer_id)


@bp.route("/map")
@roles_required("member")
def map_page():
    return render_template("map_view.html")


@bp.route("/favorites")
@roles_required("member")
def favorites_page():
    return render_template("favorites.html")


@bp.route("/cart")
@roles_required("member")
def cart_page():
    return render_template("cart.html", delivery_fee=DELIVERY_FEE)


@bp.route("/orders")
@roles_required("member")
def member_orders_page():
    return render_template("member_orders.html")


@bp.route("/producer/dashboard")
@roles_required("producer")
def producer_dashboard():
    return render_template("producer_dashboard.html")


@bp.route("/producer/products")
@roles_required("producer")
def producer_products_page():
    return render_template("producer_products.html", categories=CATEGORIES)


@bp.route("/producer/history")
@roles_required("producer")
def producer_history_page():
    return render_template("producer_history.html")


@bp.route("/transporter")
@roles_required("transporter")
def transporter_dashboard():
    return render_template("transporter.html")


@bp.route("/admin")
@roles_required("admin")
def admin_users_page():
    return render_template("admin_users.html")
