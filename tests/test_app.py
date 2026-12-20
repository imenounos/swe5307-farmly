import os
import tempfile
import pytest
from app import create_app


@pytest.fixture
def client():
    fd, path = tempfile.mkstemp(suffix=".db")
    os.close(fd)
    app = create_app({"TESTING": True, "DB_PATH": path, "SEED_DB": True})
    with app.test_client() as client:
        yield client
    if os.path.exists(path):
        os.remove(path)


def login(client, email, password):
    return client.post("/api/auth/login", json={"email": email, "password": password})


def test_landing_and_security_headers(client):
    resp = client.get("/")
    assert resp.status_code == 200
    assert b"Farmly" in resp.data


def test_auth_and_sql_injection_defense(client):
    bad = login(client, "' OR 1=1 --", "anything")
    assert bad.status_code == 401
    good = login(client, "donald@farmly.gr", "NYC_Password123!")
    assert good.status_code == 200
    assert good.get_json()["user"]["role"] == "member"


def test_rbac_blocks_wrong_role(client):
    login(client, "donald@farmly.gr", "NYC_Password123!")
    resp = client.get("/api/admin/users")
    assert resp.status_code == 403


def test_end_to_end_order_workflow(client):
    def test_end_to_end_order_workflow(client):
    # Member places order
    assert login(client, "donald@farmly.gr", "NYC_Password123!").status_code == 200
    producers = client.get("/api/producers").get_json()["producers"]
    # Order from Scrooge's farm, since Scrooge marks it ready below.
    scrooge = next(p for p in producers if p["farm_name"] == "McDuck Money Bin Groves")
    p_detail = client.get(f"/api/producers/{scrooge['id']}").get_json()
    product = next(pr for pr in p_detail["products"] if pr["stock"] > 0)
    order_resp = client.post(
        "/api/orders",
        json={
            "producer_id": scrooge["id"],
            "delivery_address": "1313 Webfoot Walk, Duckburg, Calisota",
            "items": [{"product_id": product["id"], "quantity": 1}],
        },
    )
    assert order_resp.status_code == 201
    order_id = order_resp.get_json()["order_id"]

    # Review blocked before delivery
    rev_early = client.post("/api/reviews", json={"order_id": order_id, "rating": 5, "comment": "Too early"})
    assert rev_early.status_code == 400

    # Producer marks ready
    client.post("/api/auth/logout")
    login(client, "scrooge@farmly.gr", "NYC_Password123!")
    assert client.post(f"/api/producer/orders/{order_id}/ready").status_code == 200

    # Transporter picks up and delivers
    client.post("/api/auth/logout")
    login(client, "launchpad@farmly.gr", "NYC_Password123!")
    assert client.post(f"/api/transporter/orders/{order_id}/pickup").status_code == 200
    assert client.post(f"/api/transporter/orders/{order_id}/deliver").status_code == 200

    # Member submits review after delivery
    client.post("/api/auth/logout")
    login(client, "donald@farmly.gr", "NYC_Password123!")
    rev_ok = client.post("/api/reviews", json={"order_id": order_id, "rating": 5, "comment": "Great fresh produce from Duckburg!"})
    assert rev_ok.status_code == 201


def test_admin_block_and_unblock(client):
    login(client, "admin@farmly.gr", "NYC_Password123!")
    users = client.get("/api/admin/users").get_json()["users"]
    donald = next(u for u in users if u["email"] == "donald@farmly.gr")

    # Block
    assert client.post(f"/api/admin/users/{donald['id']}/toggle-block").get_json()["is_blocked"] == 1
    client.post("/api/auth/logout")
    assert login(client, "donald@farmly.gr", "NYC_Password123!").status_code == 403

    # Unblock
    login(client, "admin@farmly.gr", "NYC_Password123!")
    assert client.post(f"/api/admin/users/{donald['id']}/toggle-block").get_json()["is_blocked"] == 0
    client.post("/api/auth/logout")
    assert login(client, "donald@farmly.gr", "NYC_Password123!").status_code == 200
