"""Shared pytest fixtures for Farmly's test framework."""

from __future__ import annotations

import itertools
import shutil
import pytest
from werkzeug.security import generate_password_hash

from app import create_app
from db import init_db
from tests.helpers import FarmlyClient, open_db


@pytest.fixture(scope="session")
def _seeded_db_template(tmp_path_factory) -> str:
    """Build and seed one template SQLite DB per test session for fast isolation."""
    path = str(tmp_path_factory.mktemp("db_template") / "seeded_template.db")
    init_db(db_path=path, seed=True)
    return path


@pytest.fixture(scope="session")
def _factory_password_hash() -> str:
    """Pre-hash the shared factory user password once per test session."""
    return generate_password_hash("FactoryPass123!")


@pytest.fixture
def db_path(tmp_path) -> str:
    """Return an isolated SQLite database path per test."""
    return str(tmp_path / "test_farmly.db")


@pytest.fixture
def seeded_db_path(tmp_path, _seeded_db_template) -> str:
    """Copy the seeded template DB so every test gets a fresh isolated database."""
    target = str(tmp_path / "seeded_farmly.db")
    shutil.copyfile(_seeded_db_template, target)
    return target


@pytest.fixture
def app(seeded_db_path):
    """Seeded Flask app in testing mode backed by an isolated temp SQLite DB."""
    return create_app({
        "TESTING": True,
        "CSRF_ENABLED": False,
        "DB_PATH": seeded_db_path,
        "SEED_DB": False,
        "SECRET_KEY": "test-secret-key",
    })


@pytest.fixture
def empty_app(db_path):
    """Unseeded Flask app with initialized schema only."""
    return create_app({
        "TESTING": True,
        "CSRF_ENABLED": False,
        "DB_PATH": db_path,
        "SEED_DB": False,
        "SECRET_KEY": "test-secret-key",
    })


@pytest.fixture
def csrf_app(seeded_db_path):
    """Seeded Flask app with CSRF checks strictly enforced."""
    return create_app({
        "TESTING": False,
        "CSRF_ENABLED": True,
        "DB_PATH": seeded_db_path,
        "SEED_DB": False,
        "SECRET_KEY": "test-csrf-secret-key",
    })


@pytest.fixture
def db_conn(app, seeded_db_path):
    """Direct SQLite connection to the test app's database."""
    conn = open_db(seeded_db_path)
    try:
        yield conn
    finally:
        conn.close()


@pytest.fixture
def client(app) -> FarmlyClient:
    """Unauthenticated FarmlyClient bound to the seeded test app."""
    return FarmlyClient(app.test_client())


@pytest.fixture
def csrf_client(csrf_app) -> FarmlyClient:
    """Unauthenticated FarmlyClient that enforces and sends CSRF tokens."""
    return FarmlyClient(csrf_app.test_client(), use_csrf=True)


@pytest.fixture
def make_client(app):
    """Factory returning independent FarmlyClient sessions against the same app/DB."""

    def _factory(account_key: str | None = None) -> FarmlyClient:
        fc = FarmlyClient(app.test_client())
        if account_key:
            fc.login_as(account_key)
        return fc

    return _factory


@pytest.fixture
def member_client(make_client) -> FarmlyClient:
    return make_client("member")


@pytest.fixture
def scrooge_client(make_client) -> FarmlyClient:
    return make_client("scrooge")


@pytest.fixture
def daisy_client(make_client) -> FarmlyClient:
    return make_client("daisy")


@pytest.fixture
def grandma_client(make_client) -> FarmlyClient:
    return make_client("grandma")


@pytest.fixture
def transporter_client(make_client) -> FarmlyClient:
    return make_client("transporter")


@pytest.fixture
def admin_client(make_client) -> FarmlyClient:
    return make_client("admin")


@pytest.fixture
def user_factory(db_conn):
    """Insert arbitrary users directly (useful for extra transporters/members/admins)."""
    counter = itertools.count(1)

    def _create(
        role: str = "member",
        full_name: str | None = None,
        email: str | None = None,
        password: str = "FactoryPass123!",
        is_blocked: int = 0,
    ) -> dict:
        n = next(counter)
        full_name = full_name or f"Test {role.title()} {n}"
        email = email or f"{role}{n}@example.test"
        pw_hash = generate_password_hash(password)
        cur = db_conn.execute(
            "INSERT INTO users (full_name, email, password_hash, role, is_blocked) VALUES (?, ?, ?, ?, ?)",
            (full_name, email, pw_hash, role, is_blocked),
        )
        db_conn.commit()
        return {
            "id": cur.lastrowid,
            "full_name": full_name,
            "email": email,
            "password": password,
            "role": role,
            "is_blocked": is_blocked,
        }

    return _create


@pytest.fixture
def order_factory(make_client):
    """Create a real order via the API for a member and producer."""

    def _create(
        farm_name: str = "McDuck Money Bin Groves",
        quantity: int = 1,
        member_key: str = "member",
        delivery_address: str = "1313 Webfoot Walk, Duckburg, Calisota",
    ) -> dict:
        member = make_client(member_key)
        producer = member.get_producer_by_name(farm_name)
        detail = member.get(f"/api/producers/{producer['id']}").get_json()
        product = next(p for p in detail["products"] if p["stock"] >= quantity)
        resp = member.place_order(
            producer_id=producer["id"],
            items=[{"product_id": product["id"], "quantity": quantity}],
            delivery_address=delivery_address,
        )
        assert resp.status_code == 201, resp.get_data(as_text=True)
        payload = resp.get_json()
        return {
            "order_id": payload["order_id"],
            "order_number": payload["order_number"],
            "total": payload["total"],
            "producer": producer,
            "product": product,
            "quantity": quantity,
        }

    return _create
