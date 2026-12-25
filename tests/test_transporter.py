"""Transporter queue, pickup/deliver state machine, and cross-transporter isolation tests."""

import pytest

from tests.helpers import assert_json_error


@pytest.mark.integration
def test_transporter_ready_and_mine_scopes(transporter_client):
    ready = transporter_client.get("/api/transporter/orders?scope=ready").get_json()["orders"]
    assert [o["order_number"] for o in ready] == ["FM-1002"]
    assert ready[0]["farm_name"] == "Daisy's Duckburg Garden"
    assert "latitude" in ready[0] and "longitude" in ready[0]
    assert len(ready[0]["items"]) >= 1

    mine = transporter_client.get("/api/transporter/orders?scope=mine").get_json()["orders"]
    assert [o["order_number"] for o in mine] == ["FM-1001"]
    assert mine[0]["status"] == "Delivered"


@pytest.mark.integration
def test_transporter_pickup_and_deliver_state_transitions(transporter_client, scrooge_client):
    ready_order = transporter_client.get("/api/transporter/orders?scope=ready").get_json()["orders"][0]
    pending_order = scrooge_client.get("/api/producer/orders?status=Pending").get_json()["orders"][0]

    # Cannot pick up pending or nonexistent order
    assert_json_error(transporter_client.post(f"/api/transporter/orders/{pending_order['id']}/pickup"), 400)
    assert_json_error(transporter_client.post("/api/transporter/orders/99999/pickup"), 400)

    # Cannot deliver before picking up
    assert_json_error(transporter_client.post(f"/api/transporter/orders/{ready_order['id']}/deliver"), 400)

    # Pick up Ready -> Picked up
    pickup = transporter_client.post(f"/api/transporter/orders/{ready_order['id']}/pickup")
    assert pickup.status_code == 200
    assert pickup.get_json()["status"] == "Picked up"

    # Picking up again fails
    assert_json_error(transporter_client.post(f"/api/transporter/orders/{ready_order['id']}/pickup"), 400)

    # Ready queue is now empty; mine queue puts 'Picked up' ahead of 'Delivered'
    assert transporter_client.get("/api/transporter/orders?scope=ready").get_json()["orders"] == []
    mine = transporter_client.get("/api/transporter/orders?scope=mine").get_json()["orders"]
    assert mine[0]["id"] == ready_order["id"]
    assert mine[0]["status"] == "Picked up"
    assert mine[1]["status"] == "Delivered"

    # Deliver Picked up -> Delivered
    deliver = transporter_client.post(f"/api/transporter/orders/{ready_order['id']}/deliver")
    assert deliver.status_code == 200
    assert deliver.get_json()["status"] == "Delivered"

    # Delivering again fails
    assert_json_error(transporter_client.post(f"/api/transporter/orders/{ready_order['id']}/deliver"), 400)


@pytest.mark.security
def test_second_transporter_cannot_deliver_another_transporters_order(
    transporter_client, make_client, user_factory
):
    second = user_factory(role="transporter", full_name="Fenton Crackshell", email="fenton@farmly.gr")
    second_client = make_client()
    assert second_client.login(second["email"], second["password"]).status_code == 200

    ready_order = transporter_client.get("/api/transporter/orders?scope=ready").get_json()["orders"][0]
    assert transporter_client.post(f"/api/transporter/orders/{ready_order['id']}/pickup").status_code == 200

    # Fenton cannot deliver Launchpad's order
    assert_json_error(
        second_client.post(f"/api/transporter/orders/{ready_order['id']}/deliver"),
        400,
        "cannot be marked delivered",
    )
    # And Fenton's 'mine' queue does not include it
    assert second_client.get("/api/transporter/orders?scope=mine").get_json()["orders"] == []
