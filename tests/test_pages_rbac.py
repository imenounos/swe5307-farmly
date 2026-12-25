"""HTML page route rendering, navigation, and role-based access control matrix."""

import pytest

from tests.helpers import DEMO_ACCOUNTS, ROLE_HOME, assert_json_error, assert_redirect_to, extract_csrf_token

PAGE_ROLE_MATRIX = [
    ("/browse", "member"),
    ("/producers/1", "member"),
    ("/map", "member"),
    ("/favorites", "member"),
    ("/cart", "member"),
    ("/orders", "member"),
    ("/producer/dashboard", "producer"),
    ("/producer/products", "producer"),
    ("/producer/history", "producer"),
    ("/transporter", "transporter"),
    ("/admin", "admin"),
]

API_ROLE_MATRIX = [
    ("GET", "/api/favorites", "member"),
    ("POST", "/api/favorites/1", "member"),
    ("POST", "/api/orders", "member"),
    ("GET", "/api/orders/mine", "member"),
    ("POST", "/api/reviews", "member"),
    ("GET", "/api/producer/products", "producer"),
    ("POST", "/api/producer/products", "producer"),
    ("GET", "/api/producer/orders", "producer"),
    ("POST", "/api/producer/orders/1/ready", "producer"),
    ("GET", "/api/transporter/orders", "transporter"),
    ("POST", "/api/transporter/orders/1/pickup", "transporter"),
    ("POST", "/api/transporter/orders/1/deliver", "transporter"),
    ("GET", "/api/admin/users", "admin"),
    ("POST", "/api/admin/users/1/toggle-block", "admin"),
]

ALL_ROLES = [
    ("member", "member"),
    ("scrooge", "producer"),
    ("transporter", "transporter"),
    ("admin", "admin"),
]


@pytest.mark.integration
def test_landing_page_renders_featured_farms_and_csrf_meta(client):
    resp = client.get("/")
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)
    assert "Farmly" in html
    assert extract_csrf_token(html)
    assert "McDuck Money Bin Groves" in html
    assert "Daisy&#39;s Duckburg Garden" in html or "Daisy's Duckburg Garden" in html


@pytest.mark.integration
def test_landing_page_excludes_blocked_producers(client, admin_client):
    scrooge = admin_client.get_user_by_email("scrooge@farmly.gr")
    admin_client.post(f"/api/admin/users/{scrooge['id']}/toggle-block")

    html = client.get("/").get_data(as_text=True)
    assert "McDuck Money Bin Groves" not in html


@pytest.mark.integration
@pytest.mark.parametrize("account_key", ["member", "scrooge", "transporter", "admin"])
def test_authenticated_users_redirected_from_login_and_register(make_client, account_key):
    fc = make_client(account_key)
    expected = DEMO_ACCOUNTS[account_key]["home"]
    assert_redirect_to(fc.get("/login"), expected)
    assert_redirect_to(fc.get("/register"), expected)


@pytest.mark.security
@pytest.mark.parametrize("path,_role", PAGE_ROLE_MATRIX)
def test_unauthenticated_page_requests_redirect_to_login(client, path, _role):
    assert_redirect_to(client.get(path), "/login")


@pytest.mark.security
@pytest.mark.parametrize("path,allowed_role", PAGE_ROLE_MATRIX)
@pytest.mark.parametrize("account_key,actual_role", ALL_ROLES)
def test_page_rbac_matrix(make_client, path, allowed_role, account_key, actual_role):
    fc = make_client(account_key)
    resp = fc.get(path)
    if actual_role == allowed_role:
        assert resp.status_code == 200
        html = resp.get_data(as_text=True)
        assert extract_csrf_token(html)
    else:
        assert_redirect_to(resp, ROLE_HOME[actual_role])


@pytest.mark.security
@pytest.mark.parametrize("method,path,_role", API_ROLE_MATRIX)
def test_unauthenticated_api_requests_return_401(client, method, path, _role):
    resp = getattr(client, method.lower())(path)
    assert_json_error(resp, 401, "authentication required")


@pytest.mark.security
@pytest.mark.parametrize("method,path,allowed_role", API_ROLE_MATRIX)
@pytest.mark.parametrize("account_key,actual_role", ALL_ROLES)
def test_api_rbac_blocks_wrong_roles_with_403(make_client, method, path, allowed_role, account_key, actual_role):
    if actual_role == allowed_role:
        return
    fc = make_client(account_key)
    resp = getattr(fc, method.lower())(path)
    assert_json_error(resp, 403, "forbidden")


@pytest.mark.integration
def test_cart_page_displays_delivery_fee(member_client):
    html = member_client.get("/cart").get_data(as_text=True)
    assert "const DELIVERY_FEE = 3.0;" in html


@pytest.mark.integration
def test_public_login_and_register_pages_render_for_guests(client):
    for path in ("/login", "/register"):
        resp = client.get(path)
        assert resp.status_code == 200
        assert extract_csrf_token(resp.get_data(as_text=True))
