"""Producer catalog CRUD, isolation, order queue filtering, and mark-ready tests."""

import pytest

from tests.helpers import assert_json_error


@pytest.mark.integration
def test_producer_product_crud_lifecycle(scrooge_client):
    initial = scrooge_client.get("/api/producer/products").get_json()["products"]
    assert len(initial) == 3

    # Create
    create = scrooge_client.post(
        "/api/producer/products",
        json={
            "name": "Klondike Truffle Honey",
            "category": "Olive Oil & Honey",
            "description": "Limited batch",
            "price": 12.349,
            "unit": "jar",
            "stock": 10,
        },
    )
    assert create.status_code == 201
    pid = create.get_json()["id"]

    after_create = scrooge_client.get("/api/producer/products").get_json()["products"]
    created = next(p for p in after_create if p["id"] == pid)
    assert created["price"] == pytest.approx(12.35)
    assert created["stock"] == 10

    # Update
    upd = scrooge_client.put(
        f"/api/producer/products/{pid}",
        json={
            "name": "Klondike Reserve Honey",
            "category": "Olive Oil & Honey",
            "description": "Updated",
            "price": 14.0,
            "unit": "jar",
            "stock": 5,
        },
    )
    assert upd.status_code == 200
    updated = next(p for p in scrooge_client.get("/api/producer/products").get_json()["products"] if p["id"] == pid)
    assert updated["name"] == "Klondike Reserve Honey"
    assert updated["stock"] == 5

    # Delete (unreferenced product)
    dele = scrooge_client.delete(f"/api/producer/products/{pid}")
    assert dele.status_code == 200
    assert all(p["id"] != pid for p in scrooge_client.get("/api/producer/products").get_json()["products"])


@pytest.mark.integration
@pytest.mark.parametrize(
    "payload",
    [
        {"name": "", "price": 5, "stock": 1},
        {"name": "Bad Price", "price": -1, "stock": 1},
        {"name": "Bad Stock", "price": 5, "stock": -1},
        {"name": "NaN Price", "price": "free", "stock": 1},
        {"name": "NaN Stock", "price": 5, "stock": "lots"},
    ],
)
def test_producer_product_validation_errors(scrooge_client, payload):
    assert_json_error(scrooge_client.post("/api/producer/products", json=payload), 400)


@pytest.mark.integration
def test_producer_update_validation_errors(scrooge_client):
    pid = scrooge_client.get("/api/producer/products").get_json()["products"][0]["id"]
    assert_json_error(
        scrooge_client.put(f"/api/producer/products/{pid}", json={"name": "", "price": -5, "stock": 1}),
        400,
    )
    assert_json_error(
        scrooge_client.put(f"/api/producer/products/{pid}", json={"name": "Bad", "price": "x", "stock": 1}),
        400,
    )


@pytest.mark.security
def test_producer_cannot_modify_or_delete_other_producers_product(scrooge_client, daisy_client):
    daisy_prod = daisy_client.get("/api/producer/products").get_json()["products"][0]
    assert_json_error(
        scrooge_client.put(
            f"/api/producer/products/{daisy_prod['id']}",
            json={"name": "Stolen", "price": 1.0, "stock": 1},
        ),
        404,
    )
    assert_json_error(scrooge_client.delete(f"/api/producer/products/{daisy_prod['id']}"), 404)
    assert_json_error(scrooge_client.delete("/api/producer/products/99999"), 404)


@pytest.mark.integration
def test_producer_orders_filtering_and_isolation(scrooge_client, daisy_client):
    all_scrooge = scrooge_client.get("/api/producer/orders").get_json()["orders"]
    pending_scrooge = scrooge_client.get("/api/producer/orders?status=Pending").get_json()["orders"]
    history_scrooge = scrooge_client.get("/api/producer/orders?status=history").get_json()["orders"]

    assert {o["order_number"] for o in all_scrooge} == {"FM-1001", "FM-1003"}
    assert [o["order_number"] for o in pending_scrooge] == ["FM-1003"]
    assert [o["order_number"] for o in history_scrooge] == ["FM-1001"]
    assert pending_scrooge[0]["member_name"] == "Donald Duck"
    assert len(pending_scrooge[0]["items"]) >= 1

    daisy_orders = daisy_client.get("/api/producer/orders").get_json()["orders"]
    assert [o["order_number"] for o in daisy_orders] == ["FM-1002"]


@pytest.mark.integration
def test_producer_mark_order_ready_rules(scrooge_client, daisy_client):
    scrooge_orders = scrooge_client.get("/api/producer/orders").get_json()["orders"]
    pending = next(o for o in scrooge_orders if o["status"] == "Pending")
    delivered = next(o for o in scrooge_orders if o["status"] == "Delivered")

    daisy_ready = daisy_client.get("/api/producer/orders").get_json()["orders"][0]

    # Scrooge cannot mark Daisy's order ready or a nonexistent order
    assert_json_error(scrooge_client.post(f"/api/producer/orders/{daisy_ready['id']}/ready"), 404)
    assert_json_error(scrooge_client.post("/api/producer/orders/99999/ready"), 404)

    # Cannot mark already-delivered order ready
    assert_json_error(scrooge_client.post(f"/api/producer/orders/{delivered['id']}/ready"), 400)

    # Pending -> Ready succeeds
    resp = scrooge_client.post(f"/api/producer/orders/{pending['id']}/ready")
    assert resp.status_code == 200
    assert resp.get_json()["status"] == "Ready"

    # Marking Ready a second time fails
    assert_json_error(scrooge_client.post(f"/api/producer/orders/{pending['id']}/ready"), 400)
