"""Discovery API tests: producers, products, producer details, and favorites."""

import pytest

from tests.helpers import assert_json_error


@pytest.mark.security
@pytest.mark.parametrize("endpoint", ["/api/producers", "/api/products", "/api/producers/1"])
def test_discovery_endpoints_require_login(client, endpoint):
    assert_json_error(client.get(endpoint), 401)


@pytest.mark.integration
def test_list_producers_search_filter_and_metadata(member_client):
    all_resp = member_client.get("/api/producers")
    assert all_resp.status_code == 200
    producers = all_resp.get_json()["producers"]
    assert len(producers) == 3
    names = [p["farm_name"] for p in producers]
    assert names == sorted(names)

    scrooge = next(p for p in producers if p["farm_name"] == "McDuck Money Bin Groves")
    assert scrooge["is_favorite"] == 1
    assert scrooge["review_count"] == 1
    assert scrooge["avg_rating"] == 5.0

    # Filter by category
    veg = member_client.get("/api/producers?category=Vegetables").get_json()["producers"]
    assert len(veg) == 1
    assert veg[0]["farm_name"] == "Daisy's Duckburg Garden"

    # category=all returns all
    all_cat = member_client.get("/api/producers?category=all").get_json()["producers"]
    assert len(all_cat) == 3

    # Search by owner name / location / farm name
    by_owner = member_client.get("/api/producers?q=Grandma").get_json()["producers"]
    assert [p["farm_name"] for p in by_owner] == ["Grandma Duck's Farm"]

    by_loc = member_client.get("/api/producers?q=Killmotor").get_json()["producers"]
    assert [p["farm_name"] for p in by_loc] == ["McDuck Money Bin Groves"]


@pytest.mark.integration
def test_list_products_search_and_category_filter(member_client):
    products = member_client.get("/api/products").get_json()["products"]
    assert len(products) == 8

    # Matches product name specifically
    klondike = member_client.get("/api/products?q=Klondike").get_json()["products"]
    assert [p["name"] for p in klondike] == ["Golden Klondike Honey 450 g"]
    assert klondike[0]["farm_name"] == "McDuck Money Bin Groves"

    # Matches category across producer catalog
    honey_cat = member_client.get("/api/products?q=Honey").get_json()["products"]
    assert len(honey_cat) == 3
    assert all(p["category"] == "Olive Oil & Honey" for p in honey_cat)

    dairy = member_client.get("/api/products?category=Dairy").get_json()["products"]
    assert len(dairy) == 2
    assert all(p["category"] == "Dairy" for p in dairy)


@pytest.mark.integration
def test_producer_detail_returns_products_and_reviews(member_client):
    scrooge = member_client.get_producer_by_name("McDuck Money Bin Groves")
    resp = member_client.get(f"/api/producers/{scrooge['id']}")
    assert resp.status_code == 200
    data = resp.get_json()
    assert data["producer"]["farm_name"] == "McDuck Money Bin Groves"
    assert len(data["products"]) == 3
    assert len(data["reviews"]) == 1
    assert data["reviews"][0]["member_name"] == "Donald Duck"


@pytest.mark.integration
def test_producer_detail_404_for_missing_or_blocked(member_client, admin_client):
    assert_json_error(member_client.get("/api/producers/99999"), 404, "not found")

    daisy_user = admin_client.get_user_by_email("daisy@farmly.gr")
    daisy = member_client.get_producer_by_name("Daisy's Duckburg Garden")
    admin_client.post(f"/api/admin/users/{daisy_user['id']}/toggle-block")

    assert_json_error(member_client.get(f"/api/producers/{daisy['id']}"), 404)
    assert all(p["id"] != daisy["id"] for p in member_client.get("/api/producers").get_json()["producers"])
    assert all(p["producer_id"] != daisy["id"] for p in member_client.get("/api/products").get_json()["products"])


@pytest.mark.integration
def test_favorites_toggle_and_isolation_and_blocked_filtering(member_client, make_client, admin_client):
    daisy = member_client.get_producer_by_name("Daisy's Duckburg Garden")

    # Initially Donald favorites Scrooge only
    favs = member_client.get("/api/favorites").get_json()["favorites"]
    assert [f["farm_name"] for f in favs] == ["McDuck Money Bin Groves"]

    # Toggle Daisy ON
    on_resp = member_client.post(f"/api/favorites/{daisy['id']}")
    assert on_resp.status_code == 200
    assert on_resp.get_json()["is_favorite"] is True

    favs = member_client.get("/api/favorites").get_json()["favorites"]
    assert {f["farm_name"] for f in favs} == {"McDuck Money Bin Groves", "Daisy's Duckburg Garden"}

    # Another member has independent favorites
    other = make_client()
    assert other.register("Dewey Duck", "dewey@farmly.gr", "Valid123!").status_code == 201
    assert other.get("/api/favorites").get_json()["favorites"] == []

    # Blocking Daisy hides her from favorites list
    daisy_user = admin_client.get_user_by_email("daisy@farmly.gr")
    admin_client.post(f"/api/admin/users/{daisy_user['id']}/toggle-block")
    favs_after_block = member_client.get("/api/favorites").get_json()["favorites"]
    assert [f["farm_name"] for f in favs_after_block] == ["McDuck Money Bin Groves"]

    # Unblock and toggle OFF
    admin_client.post(f"/api/admin/users/{daisy_user['id']}/toggle-block")
    off_resp = member_client.post(f"/api/favorites/{daisy['id']}")
    assert off_resp.status_code == 200
    assert off_resp.get_json()["is_favorite"] is False
