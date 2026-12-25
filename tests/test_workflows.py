"""End-to-end multi-role workflow tests for Farmly."""

import pytest

from tests.helpers import FarmlyClient, assert_json_error


@pytest.mark.e2e
def test_full_order_to_review_lifecycle(
    member_client, scrooge_client, transporter_client, order_factory
):
    order = order_factory(farm_name="McDuck Money Bin Groves", quantity=2)
    order_id = order["order_id"]
    producer_id = order["producer"]["id"]

    # Review blocked before delivery
    assert_json_error(
        member_client.post("/api/reviews", json={"order_id": order_id, "rating": 3, "comment": "Too early"}),
        400,
    )

    # Producer marks Ready
    assert scrooge_client.post(f"/api/producer/orders/{order_id}/ready").status_code == 200

    # Transporter picks up (review still blocked while Picked up)
    assert transporter_client.post(f"/api/transporter/orders/{order_id}/pickup").status_code == 200
    assert_json_error(
        member_client.post("/api/reviews", json={"order_id": order_id, "rating": 3, "comment": "Still en route"}),
        400,
    )

    # Transporter delivers
    assert transporter_client.post(f"/api/transporter/orders/{order_id}/deliver").status_code == 200

    # Member reviews with rating 3 -> Scrooge's average shifts from 5.0 (1 review) to 4.0 (2 reviews)
    rev = member_client.post(
        "/api/reviews",
        json={"order_id": order_id, "rating": 3, "comment": "Good olive oil, slightly delayed."},
    )
    assert rev.status_code == 201

    detail = member_client.get(f"/api/producers/{producer_id}").get_json()
    assert detail["producer"]["review_count"] == 2
    assert detail["producer"]["avg_rating"] == pytest.approx(4.0)

    # Order now shows has_review = 1 in member's orders
    mine = member_client.get("/api/orders/mine").get_json()["orders"]
    this_order = next(o for o in mine if o["id"] == order_id)
    assert this_order["status"] == "Delivered"
    assert this_order["has_review"] == 1


@pytest.mark.e2e
@pytest.mark.auth
def test_new_producer_registers_lists_product_and_receives_order_with_csrf(csrf_app):
    producer = FarmlyClient(csrf_app.test_client(), use_csrf=True)
    member = FarmlyClient(csrf_app.test_client(), use_csrf=True)
    transporter = FarmlyClient(csrf_app.test_client(), use_csrf=True)

    # New producer registers and adds a product
    reg_p = producer.register(
        "Gyro Gearloose",
        "gyro.farm@farmly.gr",
        "Invention1!",
        role="producer",
        farm_name="Gyro's Solar Orchards",
        category="Fruit",
        location_text="Duckburg Hills",
        latitude=38.01,
        longitude=23.75,
    )
    assert reg_p.status_code == 201
    prod_resp = producer.post(
        "/api/producer/products",
        json={"name": "Solar Oranges 1 kg", "category": "Fruit", "price": 4.5, "unit": "kg", "stock": 5},
    )
    assert prod_resp.status_code == 201
    product_id = prod_resp.get_json()["id"]

    # Member registers, discovers the farm, favorites it, and places an order
    assert member.register("Huey Duck", "huey.e2e@farmly.gr", "Woodchuck1!").status_code == 201
    farm = member.get_producer_by_name("Gyro's Solar Orchards")
    assert member.post(f"/api/favorites/{farm['id']}").get_json()["is_favorite"] is True

    order_resp = member.place_order(
        producer_id=farm["id"],
        items=[{"product_id": product_id, "quantity": 2}],
    )
    assert order_resp.status_code == 201
    order_id = order_resp.get_json()["order_id"]
    assert order_resp.get_json()["total"] == pytest.approx(12.00)  # 2 * 4.5 + 3.0 delivery

    # Producer marks ready -> Transporter claims & delivers -> Member leaves 5-star review
    assert producer.post(f"/api/producer/orders/{order_id}/ready").status_code == 200
    assert transporter.login_as("transporter").status_code == 200
    assert transporter.post(f"/api/transporter/orders/{order_id}/pickup").status_code == 200
    assert transporter.post(f"/api/transporter/orders/{order_id}/deliver").status_code == 200
    assert member.post(
        "/api/reviews",
        json={"order_id": order_id, "rating": 5, "comment": "Genius citrus!"},
    ).status_code == 201

    detail = member.get(f"/api/producers/{farm['id']}").get_json()
    assert detail["producer"]["avg_rating"] == pytest.approx(5.0)
    assert detail["products"][0]["stock"] == 3
