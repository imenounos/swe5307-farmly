"""Authentication, session cookie, CSRF, and mid-session revocation tests."""

import pytest

from tests.helpers import DEMO_ACCOUNTS, assert_json_error, assert_redirect_to


@pytest.mark.auth
@pytest.mark.integration
def test_register_member_success_and_password_hashed(client, db_conn):
    resp = client.register("  Huey Duck  ", "  HUEY@Farmly.GR ", "Secret123!", role="member")
    assert resp.status_code == 201
    data = resp.get_json()
    assert data["redirect"] == "/browse"
    assert data["user"]["email"] == "huey@farmly.gr"
    assert data["user"]["full_name"] == "Huey Duck"
    assert data["user"]["role"] == "member"

    row = db_conn.execute("SELECT password_hash FROM users WHERE email = 'huey@farmly.gr'").fetchone()
    assert row is not None
    assert row["password_hash"] != "Secret123!"
    assert "Secret123!" not in row["password_hash"]

    # Session is active immediately after registration
    assert client.get("/api/producers").status_code == 200


@pytest.mark.auth
@pytest.mark.integration
def test_register_producer_creates_profile_with_defaults_and_custom_fields(client, db_conn):
    resp = client.register(
        "Gladstone Gander",
        "gladstone@farmly.gr",
        "Lucky123!",
        role="producer",
        farm_name="Lucky Clover Orchards",
        category="Fruit",
        location_text="Crete",
        latitude="not-a-number",
        longitude="bad",
        phone="+30 210 000 0000",
        description="Always finds the best harvest.",
    )
    assert resp.status_code == 201
    assert resp.get_json()["redirect"] == "/producer/dashboard"

    profile = db_conn.execute(
        """SELECT p.* FROM producer_profiles p
        JOIN users u ON u.id = p.user_id WHERE u.email = 'gladstone@farmly.gr'"""
    ).fetchone()
    assert profile is not None
    assert profile["farm_name"] == "Lucky Clover Orchards"
    assert profile["category"] == "Fruit"
    assert profile["latitude"] == pytest.approx(37.9838)
    assert profile["longitude"] == pytest.approx(23.7275)


@pytest.mark.auth
@pytest.mark.security
@pytest.mark.parametrize("role", ["admin", "transporter", "owner"])
def test_register_blocks_privileged_or_unknown_roles(client, role):
    resp = client.register("Eve", f"{role}@evil.test", "Secret123!", role=role)
    assert_json_error(resp, 400, "members and producers")


@pytest.mark.auth
@pytest.mark.integration
@pytest.mark.parametrize(
    "name,email,password",
    [
        ("", "valid@test.gr", "Secret123!"),
        ("Valid", "no-at-sign", "Secret123!"),
        ("Valid", "valid@test.gr", "12345"),
        ("Valid", "", "Secret123!"),
    ],
)
def test_register_validation_errors(client, name, email, password):
    resp = client.register(name, email, password)
    assert_json_error(resp, 400)


@pytest.mark.auth
@pytest.mark.integration
def test_register_rejects_duplicate_email_case_insensitive(client):
    resp = client.register("Clone", "DONALD@farmly.gr", "Secret123!")
    assert_json_error(resp, 409, "already exists")


@pytest.mark.auth
@pytest.mark.integration
@pytest.mark.parametrize("account_key", ["admin", "member", "scrooge", "transporter"])
def test_login_all_roles_returns_expected_home(client, account_key):
    acct = DEMO_ACCOUNTS[account_key]
    resp = client.login(acct["email"].upper(), acct["password"])
    assert resp.status_code == 200
    assert resp.get_json()["redirect"] == acct["home"]


@pytest.mark.auth
@pytest.mark.security
@pytest.mark.parametrize(
    "email,password",
    [
        ("' OR 1=1 --", "anything"),
        ("donald@farmly.gr", "' OR '1'='1"),
        ("donald@farmly.gr", "WrongPassword!"),
        ("ghost@farmly.gr", "NYC_Password123!"),
        ("", ""),
    ],
)
def test_login_invalid_and_sql_injection_attempts_rejected(client, email, password):
    resp = client.login(email, password)
    assert_json_error(resp, 401, "invalid email or password")


@pytest.mark.auth
@pytest.mark.integration
def test_logout_clears_session(member_client):
    assert member_client.get("/api/orders/mine").status_code == 200
    resp = member_client.logout()
    assert resp.status_code == 200
    assert resp.get_json()["redirect"] == "/"
    assert_json_error(member_client.get("/api/orders/mine"), 401)


@pytest.mark.auth
@pytest.mark.security
def test_session_cookie_security_attributes(client):
    resp = client.login_as("member")
    set_cookie = resp.headers.get("Set-Cookie", "")
    assert "HttpOnly" in set_cookie
    assert "SameSite=Lax" in set_cookie


@pytest.mark.auth
@pytest.mark.security
def test_csrf_enforced_when_testing_flag_disabled(csrf_client):
    # Login & register are exempt from CSRF
    assert csrf_client.login_as("member").status_code == 200

    # GET requests are exempt
    assert csrf_client.get("/api/producers").status_code == 200

    # Missing CSRF token -> 400
    producers = csrf_client.get("/api/producers").get_json()["producers"]
    pid = producers[0]["id"]
    resp_missing = csrf_client.post(f"/api/favorites/{pid}", include_csrf=False)
    assert_json_error(resp_missing, 400, "csrf")

    # Wrong CSRF token -> 400
    resp_wrong = csrf_client.post(
        f"/api/favorites/{pid}",
        headers={"X-CSRF-Token": "wrong-token"},
        include_csrf=False,
    )
    assert_json_error(resp_wrong, 400, "csrf")

    # Valid CSRF token in X-CSRF-Token header -> 200
    resp_header = csrf_client.post(f"/api/favorites/{pid}", include_csrf=True)
    assert resp_header.status_code == 200

    # Valid CSRF token in JSON body -> 200
    resp_body = csrf_client.post(
        f"/api/favorites/{pid}",
        json={"csrf_token": csrf_client.csrf_token},
        include_csrf=False,
    )
    assert resp_body.status_code == 200


@pytest.mark.auth
@pytest.mark.security
def test_wrong_csrf_token_rejected_even_in_testing_mode(member_client):
    resp = member_client.post(
        "/api/auth/logout",
        headers={"X-CSRF-Token": "forged-token"},
    )
    assert_json_error(resp, 400, "csrf")


@pytest.mark.auth
@pytest.mark.security
def test_blocked_user_invalidated_mid_session(member_client, admin_client):
    donald = admin_client.get_user_by_email("donald@farmly.gr")
    assert member_client.get("/api/orders/mine").status_code == 200

    # Admin blocks Donald while Donald is still logged in
    assert admin_client.post(f"/api/admin/users/{donald['id']}/toggle-block").get_json()["is_blocked"] == 1

    # API request returns 403 and clears session
    assert_json_error(member_client.get("/api/orders/mine"), 403, "blocked")
    # Subsequent page request redirects to /login
    assert_redirect_to(member_client.get("/browse"), "/login")


@pytest.mark.auth
@pytest.mark.security
def test_deleted_user_invalidated_mid_session(member_client, db_conn):
    # Remove any dependent records so FK delete succeeds cleanly
    donald = db_conn.execute("SELECT id FROM users WHERE email = 'donald@farmly.gr'").fetchone()
    db_conn.execute("DELETE FROM orders WHERE member_id = ?", (donald["id"],))
    db_conn.execute("DELETE FROM users WHERE id = ?", (donald["id"],))
    db_conn.commit()

    assert_json_error(member_client.get("/api/orders/mine"), 403, "blocked or removed")
    assert_redirect_to(member_client.get("/browse"), "/login")
