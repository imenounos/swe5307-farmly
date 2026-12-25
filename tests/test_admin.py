"""Admin user management, filtering, and account blocking tests."""

import pytest

from tests.helpers import assert_json_error


@pytest.mark.security
def test_admin_users_list_never_exposes_password_hashes(admin_client):
    users = admin_client.get("/api/admin/users").get_json()["users"]
    assert len(users) == 6
    for user in users:
        assert "password_hash" not in user
        assert "password" not in user


@pytest.mark.integration
def test_admin_users_search_and_role_filter(admin_client):
    producers = admin_client.get("/api/admin/users?role=producer").get_json()["users"]
    assert len(producers) == 3
    assert all(u["role"] == "producer" for u in producers)

    all_role = admin_client.get("/api/admin/users?role=all").get_json()["users"]
    assert len(all_role) == 6

    searched = admin_client.get("/api/admin/users?q=launchpad").get_json()["users"]
    assert len(searched) == 1
    assert searched[0]["email"] == "launchpad@farmly.gr"

    combined = admin_client.get("/api/admin/users?role=producer&q=daisy").get_json()["users"]
    assert [u["email"] for u in combined] == ["daisy@farmly.gr"]


@pytest.mark.integration
def test_admin_block_and_unblock_user(admin_client, make_client):
    donald = admin_client.get_user_by_email("donald@farmly.gr")

    # Block Donald
    resp = admin_client.post(f"/api/admin/users/{donald['id']}/toggle-block")
    assert resp.status_code == 200
    assert resp.get_json()["is_blocked"] == 1

    fresh = make_client()
    assert_json_error(fresh.login("donald@farmly.gr"), 403, "blocked")

    # Unblock Donald
    resp = admin_client.post(f"/api/admin/users/{donald['id']}/toggle-block")
    assert resp.status_code == 200
    assert resp.get_json()["is_blocked"] == 0
    assert fresh.login("donald@farmly.gr").status_code == 200


@pytest.mark.security
def test_admin_cannot_block_self_or_nonexistent_user(admin_client):
    admin = admin_client.get_user_by_email("admin@farmly.gr")
    assert_json_error(
        admin_client.post(f"/api/admin/users/{admin['id']}/toggle-block"),
        400,
        "cannot block your own",
    )
    assert_json_error(
        admin_client.post("/api/admin/users/99999/toggle-block"),
        404,
        "not found",
    )
