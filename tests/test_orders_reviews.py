"""Order creation, stock atomicity, pricing integrity, and review tests."""

import pytest

from tests.helpers import assert_json_error


@pytest.mark.integration
def test_create_order_computes_totals_decrements_stock_and_sets_number(member_client):
    scrooge = member_client.get_producer_by_name("McDuck Money Bin Groves")
    products = member_client.get(f"/api/producers/{scrooge['id']}").get_json()["products"]
    oil = next(p for p in products if p["name"].startswith("Number One Dime"))
    honey = next(p for p in products if p["name"].startswith("Golden Klondike"))

    resp = member_client.place_order(
        producer_id=scrooge["id"],
        items=[
            {"product_id": oil["id"], "quantity": 2},
            {"product_id": honey["id"], "quantity": 1},
        ],
    )
    assert resp.status_code == 201
    data = resp.get_json()
    expected_subtotal = round(oil["price"] * 2 + honey["price"] * 1, 2)
    assert data["total"] == pytest.approx(round(expected_subtotal + 3.00, 2))
    assert data["order_number"].startswith("FM-")

    # Stock decremented
    updated = member_client.get(f"/api/producers/{scrooge['id']}").get_json()["products"]
    oil_after = next(p for p in updated if p["id"] == oil["id"])
    honey_after = next(p for p in updated if p["id"] == honey["id"])
    assert oil_after["stock"] == oil["stock"] - 2
    assert honey_after["stock"] == honey["stock"] - 1


@pytest.mark.security
def test_create_order_ignores_client_supplied_prices(member_client):
    grandma = member_client.get_producer_by_name("Grandma Duck's Farm")
    cheese = member_client.get(f"/api/producers/{grandma['id']}").get_json()["products"][0]

    resp = member_client.post(
        "/api/orders",
        json={
            "producer_id": grandma["id"],
            "delivery_address": "1313 Webfoot Walk",
            "total": 0.01,
            "items": [{"product_id": cheese["id"], "quantity": 1, "price": 0.01}],
        },
    )
    assert resp.status_code == 201
    assert resp.get_json()["total"] == pytest.approx(round(cheese["price"] + 3.00, 2))


@pytest.mark.integration
@pytest.mark.parametrize(
    "payload",
    [
        {"producer_id": None, "delivery_address": "Addr", "items": [{"product_id": 1, "quantity": 1}]},
        {"producer_id": 1, "delivery_address": "   ", "items": [{"product_id": 1, "quantity": 1}]},
        {"producer_id": 1, "delivery_address": "Addr", "items": []},
        {"producer_id": 1, "delivery_address": "Addr", "items": [{"product_id": 1, "quantity": 0}]},
        {"producer_id": 1, "delivery_address": "Addr", "items": [{"product_id": 1, "quantity": -2}]},
        {"producer_id": 1, "delivery_address": "Addr", "items": [{"product_id": 1, "quantity": "abc"}]},
    ],
)
def test_create_order_validation_errors(member_client, payload):
    assert_json_error(member_client.post("/api/orders", json=payload), 400)


@pytest.mark.integration
def test_create_order_rejects_cross_producer_product(member_client):
    scrooge = member_client.get_producer_by_name("McDuck Money Bin Groves")
    daisy = member_client.get_producer_by_name("Daisy's Duckburg Garden")
    daisy_product = member_client.get(f"/api/producers/{daisy['id']}").get_json()["products"][0]

    resp = member_client.place_order(
        producer_id=scrooge["id"],
        items=[{"product_id": daisy_product["id"], "quantity": 1}],
    )
    assert_json_error(resp, 400, "invalid product")


@pytest.mark.integration
def test_create_order_insufficient_stock_rolls_back_atomically(member_client):
    scrooge = member_client.get_producer_by_name("McDuck Money Bin Groves")
    products = member_client.get(f"/api/producers/{scrooge['id']}").get_json()["products"]
    in_stock = next(p for p in products if p["stock"] > 0)
    out_of_stock = next(p for p in products if p["stock"] == 0)

    resp = member_client.place_order(
        producer_id=scrooge["id"],
        items=[
            {"product_id": in_stock["id"], "quantity": 1},
            {"product_id": out_of_stock["id"], "quantity": 1},
        ],
    )
    assert_json_error(resp, 400, "not enough stock")

    # Verify the first item's stock was NOT decremented
    after = member_client.get(f"/api/producers/{scrooge['id']}").get_json()["products"]
    in_stock_after = next(p for p in after if p["id"] == in_stock["id"])
    assert in_stock_after["stock"] == in_stock["stock"]


@pytest.mark.security
def test_member_orders_are_isolated_per_user(member_client, make_client):
    donald_orders = member_client.get("/api/orders/mine").get_json()["orders"]
    assert len(donald_orders) == 3
    assert all(len(o["items"]) >= 1 for o in donald_orders)

    delivered = next(o for o in donald_orders if o["order_number"] == "FM-1001")
    assert delivered["has_review"] == 1

    louie = make_client()
    assert louie.register("Louie Duck", "louie@farmly.gr", "Valid123!").status_code == 201
    assert louie.get("/api/orders/mine").get_json()["orders"] == []


@pytest.mark.integration
def test_review_validation_and_duplicate_and_ownership_guards(member_client, make_client):
    orders = member_client.get("/api/orders/mine").get_json()["orders"]
    delivered = next(o for o in orders if o["status"] == "Delivered")
    pending = next(o for o in orders if o["status"] == "Pending")
    ready = next(o for o in orders if o["status"] == "Ready")

    # Invalid rating / missing comment / missing order_id
    for bad in (
        {"order_id": delivered["id"], "rating": 0, "comment": "Low"},
        {"order_id": delivered["id"], "rating": 6, "comment": "High"},
        {"order_id": delivered["id"], "rating": "five", "comment": "Text"},
        {"order_id": delivered["id"], "rating": 5, "comment": "   "},
        {"rating": 5, "comment": "No order"},
    ):
        assert_json_error(member_client.post("/api/reviews", json=bad), 400)

    # Not yet delivered
    assert_json_error(
        member_client.post("/api/reviews", json={"order_id": pending["id"], "rating": 4, "comment": "Early"}),
        400,
        "delivered",
    )
    assert_json_error(
        member_client.post("/api/reviews", json={"order_id": ready["id"], "rating": 4, "comment": "Early"}),
        400,
        "delivered",
    )

    # Duplicate review on already-reviewed FM-1001
    assert_json_error(
        member_client.post("/api/reviews", json={"order_id": delivered["id"], "rating": 4, "comment": "Again"}),
        409,
        "already reviewed",
    )

    # Nonexistent order
    assert_json_error(
        member_client.post("/api/reviews", json={"order_id": 99999, "rating": 5, "comment": "Ghost"}),
        404,
    )

    # Another member cannot review Donald's order
    other = make_client()
    other.register("Gyro Gearloose", "gyro@farmly.gr", "Valid123!")
    assert_json_error(
        other.post("/api/reviews", json={"order_id": delivered["id"], "rating": 5, "comment": "Hijack"}),
        404,
    )
