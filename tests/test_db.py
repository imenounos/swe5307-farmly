"""Tests for SQLite schema, constraints, foreign keys, and seeding."""

import sqlite3
import pytest

from db import get_db_connection, init_db
from tests.helpers import open_db


@pytest.mark.db
def test_init_db_without_seed_creates_empty_tables(db_path):
    init_db(db_path=db_path, seed=False)
    conn = open_db(db_path)
    try:
        tables = {
            row["name"]
            for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
        }
        expected = {
            "users",
            "producer_profiles",
            "products",
            "orders",
            "order_items",
            "favorites",
            "reviews",
        }
        assert expected.issubset(tables)
        assert conn.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0
    finally:
        conn.close()


@pytest.mark.db
def test_init_db_seeding_is_idempotent(db_path):
    init_db(db_path=db_path, seed=True)
    init_db(db_path=db_path, seed=True)
    conn = open_db(db_path)
    try:
        assert conn.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 6
        assert conn.execute("SELECT COUNT(*) FROM producer_profiles").fetchone()[0] == 3
        assert conn.execute("SELECT COUNT(*) FROM products").fetchone()[0] == 8
        assert conn.execute("SELECT COUNT(*) FROM orders").fetchone()[0] == 3
        assert conn.execute("SELECT COUNT(*) FROM reviews").fetchone()[0] == 1
        assert conn.execute("SELECT COUNT(*) FROM favorites").fetchone()[0] == 1
    finally:
        conn.close()


@pytest.mark.db
def test_get_db_connection_enables_foreign_keys(db_path):
    init_db(db_path=db_path, seed=False)
    conn = get_db_connection(db_path)
    try:
        fk_enabled = conn.execute("PRAGMA foreign_keys").fetchone()[0]
        assert fk_enabled == 1
    finally:
        conn.close()


@pytest.mark.db
def test_seed_includes_expected_order_states_and_out_of_stock_item(db_conn):
    statuses = {
        row["status"] for row in db_conn.execute("SELECT status FROM orders").fetchall()
    }
    assert statuses == {"Pending", "Ready", "Delivered"}
    zero_stock = db_conn.execute("SELECT COUNT(*) FROM products WHERE stock = 0").fetchone()[0]
    assert zero_stock >= 1


@pytest.mark.db
def test_user_role_check_and_unique_email_constraints(db_conn):
    with pytest.raises(sqlite3.IntegrityError):
        db_conn.execute(
            "INSERT INTO users (full_name, email, password_hash, role) VALUES (?, ?, ?, ?)",
            ("Bad Role", "badrole@test.gr", "hash", "superadmin"),
        )
    with pytest.raises(sqlite3.IntegrityError):
        db_conn.execute(
            "INSERT INTO users (full_name, email, password_hash, role) VALUES (?, ?, ?, ?)",
            ("Dup Donald", "donald@farmly.gr", "hash", "member"),
        )


@pytest.mark.db
@pytest.mark.parametrize("bad_price,bad_stock", [(-0.01, 5), (5.0, -1)])
def test_product_check_constraints(db_conn, bad_price, bad_stock):
    pid = db_conn.execute("SELECT id FROM producer_profiles LIMIT 1").fetchone()["id"]
    with pytest.raises(sqlite3.IntegrityError):
        db_conn.execute(
            "INSERT INTO products (producer_id, name, category, price, stock) VALUES (?, ?, ?, ?, ?)",
            (pid, "Invalid Item", "Vegetables", bad_price, bad_stock),
        )


@pytest.mark.db
def test_review_rating_and_unique_order_constraints(db_conn):
    delivered = db_conn.execute("SELECT id, member_id, producer_id FROM orders WHERE status = 'Delivered'").fetchone()
    ready = db_conn.execute("SELECT id, member_id, producer_id FROM orders WHERE status = 'Ready'").fetchone()

    # Duplicate review for same order
    with pytest.raises(sqlite3.IntegrityError):
        db_conn.execute(
            "INSERT INTO reviews (order_id, member_id, producer_id, rating, comment) VALUES (?, ?, ?, ?, ?)",
            (delivered["id"], delivered["member_id"], delivered["producer_id"], 4, "Duplicate"),
        )

    # Out-of-range rating
    for rating in (0, 6):
        with pytest.raises(sqlite3.IntegrityError):
            db_conn.execute(
                "INSERT INTO reviews (order_id, member_id, producer_id, rating, comment) VALUES (?, ?, ?, ?, ?)",
                (ready["id"], ready["member_id"], ready["producer_id"], rating, "Bad rating"),
            )


@pytest.mark.db
def test_favorite_unique_constraint_and_foreign_key_enforcement(db_conn):
    existing = db_conn.execute("SELECT member_id, producer_id FROM favorites LIMIT 1").fetchone()
    with pytest.raises(sqlite3.IntegrityError):
        db_conn.execute(
            "INSERT INTO favorites (member_id, producer_id) VALUES (?, ?)",
            (existing["member_id"], existing["producer_id"]),
        )
    with pytest.raises(sqlite3.IntegrityError):
        db_conn.execute("INSERT INTO favorites (member_id, producer_id) VALUES (99999, 99999)")


@pytest.mark.db
def test_order_status_and_item_quantity_constraints(db_conn):
    member_id = db_conn.execute("SELECT id FROM users WHERE role = 'member' LIMIT 1").fetchone()["id"]
    producer_id = db_conn.execute("SELECT id FROM producer_profiles LIMIT 1").fetchone()["id"]

    with pytest.raises(sqlite3.IntegrityError):
        db_conn.execute(
            """INSERT INTO orders
            (order_number, member_id, producer_id, delivery_address, subtotal, delivery_fee, total, status)
            VALUES ('FM-BAD', ?, ?, 'Addr', 10, 3, 13, 'Cancelled')""",
            (member_id, producer_id),
        )

    order_id = db_conn.execute("SELECT id FROM orders LIMIT 1").fetchone()["id"]
    product_id = db_conn.execute("SELECT id FROM products LIMIT 1").fetchone()["id"]
    with pytest.raises(sqlite3.IntegrityError):
        db_conn.execute(
            "INSERT INTO order_items (order_id, product_id, product_name, unit_price, quantity, line_total) VALUES (?, ?, 'X', 1, 0, 0)",
            (order_id, product_id),
        )
