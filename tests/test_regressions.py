"""Regression tests covering fixes from the code review."""

import sqlite3
import pytest

from app import DEV_SECRET_KEY, create_app
from constants import CATEGORIES
from tests.helpers import assert_json_error, extract_csrf_token


@pytest.mark.security
def test_baseline_security_headers_present(client):
    resp = client.get("/")
    assert resp.headers.get("X-Content-Type-Options") == "nosniff"
    assert resp.headers.get("X-Frame-Options") == "DENY"
    assert resp.headers.get("Referrer-Policy") == "strict-origin-when-cross-origin"


@pytest.mark.security
def test_api_unknown_route_and_wrong_method_return_json(client):
    assert_json_error(client.get("/api/does-not-exist"), 404, "not found")
    assert_json_error(client.delete("/api/producers"), 405, "method not allowed")


@pytest.mark.security
def test_csrf_token_rotates_on_login(csrf_client):
    token_before = csrf_client.refresh_csrf()
    assert csrf_client.login_as("member").status_code == 200
    token_after = csrf_client.csrf_token
    assert token_after != token_before


@pytest.mark.security
def test_production_env_requires_non_default_secret_key(db_path):
    with pytest.raises(RuntimeError, match="FARMLY_SECRET_KEY"):
        create_app({"ENV": "production", "SECRET_KEY": DEV_SECRET_KEY, "DB_PATH": db_path, "SEED_DB": False})


@pytest.mark.integration
def test_login_hides_demo_accounts_when_configured(db_path):
    prod_app = create_app({
        "ENV": "production",
        "SECRET_KEY": "real-production-secret",
        "SHOW_DEMO_ACCOUNTS": False,
        "DB_PATH": db_path,
        "SEED_DB": False,
    })
    html = prod_app.test_client().get("/login").get_data(as_text=True)
    assert "donald@farmly.gr" not in html


@pytest.mark.security
def test_templates_do_not_embed_json_in_inline_onclick(member_client, admin_client):
    for path in ("/browse", "/producers/1"):
        html = member_client.get(path).get_data(as_text=True)
        assert "onclick='Farmly.addToCart" not in html
        assert "JSON.stringify" not in html
    admin_html = admin_client.get("/admin").get_data(as_text=True)
    assert "onclick='askToggle" not in admin_html
    assert "JSON.stringify" not in admin_html


@pytest.mark.integration
def test_categories_consistent_across_browse_register_and_producer_products(
    client, member_client, scrooge_client
):
    browse_html = member_client.get("/browse").get_data(as_text=True)
    register_html = client.get("/register").get_data(as_text=True)
    prod_html = scrooge_client.get("/producer/products").get_data(as_text=True)

    for cat in CATEGORIES:
        escaped = cat.replace("&", "&amp;")
        assert cat in browse_html or escaped in browse_html
        assert cat in register_html or escaped in register_html
        assert cat in prod_html or escaped in prod_html


@pytest.mark.integration
def test_delete_referenced_product_returns_409_conflict(scrooge_client):
    # Number One Dime Olive Oil appears in seeded orders FM-1001 and FM-1003
    products = scrooge_client.get("/api/producer/products").get_json()["products"]
    oil = next(p for p in products if p["name"].startswith("Number One Dime"))
    resp = scrooge_client.delete(f"/api/producer/products/{oil['id']}")
    assert_json_error(resp, 409, "existing orders")


@pytest.mark.integration
def test_favorite_nonexistent_or_blocked_producer_returns_404(member_client, admin_client):
    assert_json_error(member_client.post("/api/favorites/99999"), 404, "not found")

    daisy_user = admin_client.get_user_by_email("daisy@farmly.gr")
    daisy = member_client.get_producer_by_name("Daisy's Duckburg Garden")
    admin_client.post(f"/api/admin/users/{daisy_user['id']}/toggle-block")
    assert_json_error(member_client.post(f"/api/favorites/{daisy['id']}"), 404, "not found")


@pytest.mark.integration
def test_order_for_blocked_producer_returns_404(member_client, admin_client):
    daisy_user = admin_client.get_user_by_email("daisy@farmly.gr")
    daisy = member_client.get_producer_by_name("Daisy's Duckburg Garden")
    product = member_client.get(f"/api/producers/{daisy['id']}").get_json()["products"][0]
    admin_client.post(f"/api/admin/users/{daisy_user['id']}/toggle-block")

    resp = member_client.place_order(
        producer_id=daisy["id"],
        items=[{"product_id": product["id"], "quantity": 1}],
    )
    assert_json_error(resp, 404, "not found")


@pytest.mark.integration
def test_order_number_derived_from_inserted_order_id(member_client, order_factory):
    order = order_factory()
    assert order["order_number"] == f"FM-{1000 + order['order_id']}"
    assert extract_csrf_token(member_client.get("/orders").get_data(as_text=True))


@pytest.mark.auth
@pytest.mark.integration
@pytest.mark.parametrize("bad_lat,bad_lng", [(95.0, 23.0), (-91.0, 23.0), (38.0, 181.0), ("nan", "inf")])
def test_register_producer_clamps_invalid_coordinates_to_defaults(client, db_conn, bad_lat, bad_lng):
    email = f"coords-{abs(hash((bad_lat, bad_lng)))}@farmly.gr"
    resp = client.register(
        "Coord Tester",
        email,
        "Valid123!",
        role="producer",
        latitude=bad_lat,
        longitude=bad_lng,
    )
    assert resp.status_code == 201
    row = db_conn.execute(
        """SELECT p.latitude, p.longitude FROM producer_profiles p
           JOIN users u ON u.id = p.user_id WHERE u.email = ?""",
        (email,),
    ).fetchone()
    assert row["latitude"] == pytest.approx(37.9838)
    assert row["longitude"] == pytest.approx(23.7275)


@pytest.mark.db
def test_schema_indexes_and_coordinate_checks_exist(db_conn):
    indexes = {
        row["name"]
        for row in db_conn.execute("SELECT name FROM sqlite_master WHERE type='index'").fetchall()
    }
    expected = {
        "idx_products_producer_id",
        "idx_orders_member_id",
        "idx_orders_producer_status",
        "idx_orders_transporter_status",
        "idx_order_items_order_id",
        "idx_favorites_member_id",
        "idx_reviews_producer_id",
    }
    assert expected.issubset(indexes)

    uid = db_conn.execute("SELECT id FROM users WHERE role = 'member' LIMIT 1").fetchone()["id"]
    with pytest.raises(sqlite3.IntegrityError):
        db_conn.execute(
            """INSERT INTO producer_profiles
               (user_id, farm_name, category, location_text, latitude, longitude)
               VALUES (?, 'Bad Coords', 'Dairy', 'Nowhere', 120.0, 23.0)""",
            (uid,),
        )
