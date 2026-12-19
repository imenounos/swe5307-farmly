import os
import sqlite3
from pathlib import Path
from werkzeug.security import generate_password_hash

DEFAULT_DB_PATH = os.environ.get("FARMLY_DB_PATH", str(Path(__file__).parent / "farmly.db"))
SCHEMA_PATH = Path(__file__).parent / "schema.sql"


def get_db_connection(db_path=None):
    conn = sqlite3.connect(db_path or DEFAULT_DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def init_db(db_path=None, seed=True):
    conn = get_db_connection(db_path)
    with open(SCHEMA_PATH, "r", encoding="utf-8") as f:
        conn.executescript(f.read())
    if seed:
        existing = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
        if existing == 0:
            seed_db(conn)
    conn.commit()
    conn.close()


def seed_db(conn):
    pw = generate_password_hash("NYC_Password123!")

    users = [
        ("John Menounos", "admin@farmly.gr", pw, "admin"),
        ("Donald Duck", "donald@farmly.gr", pw, "member"),
        ("Scrooge McDuck", "scrooge@farmly.gr", pw, "producer"),
        ("Daisy Duck", "daisy@farmly.gr", pw, "producer"),
        ("Grandma Duck", "grandma@farmly.gr", pw, "producer"),
        ("Launchpad McQuack", "launchpad@farmly.gr", pw, "transporter"),
    ]
    conn.executemany(
        "INSERT INTO users (full_name, email, password_hash, role) VALUES (?, ?, ?, ?)",
        users,
    )

    def uid(email):
        return conn.execute("SELECT id FROM users WHERE email = ?", (email,)).fetchone()["id"]

    profiles = [
        (
            uid("scrooge@farmly.gr"),
            "McDuck Money Bin Groves",
            "Olive Oil & Honey",
            "Golden extra virgin olive oil and wild Klondike honey harvested by hand near Killmotor Hill, Duckburg.",
            "Killmotor Hill, Duckburg",
            35.5138,
            24.0180,
            "+1 555 0101",
        ),
        (
            uid("daisy@farmly.gr"),
            "Daisy's Duckburg Garden",
            "Vegetables",
            "Seasonal pesticide-free vegetables picked every morning in Webfoot Meadows, Duckburg.",
            "Webfoot Meadows, Duckburg",
            38.1526,
            23.9628,
            "+1 555 0102",
        ),
        (
            uid("grandma@farmly.gr"),
            "Grandma Duck's Farm",
            "Dairy",
            "Traditional farm yogurt, aged Calisota cheeses, and fresh dairy straight from Grandma Duck's barn.",
            "1212 Country Road, Duckburg",
            38.4810,
            22.5877,
            "+1 555 0103",
        ),
    ]
    conn.executemany(
        """INSERT INTO producer_profiles
        (user_id, farm_name, category, description, location_text, latitude, longitude, phone)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
        profiles,
    )

    def pid(email):
        return conn.execute(
            """SELECT p.id FROM producer_profiles p
            JOIN users u ON u.id = p.user_id WHERE u.email = ?""",
            (email,),
        ).fetchone()["id"]

    scrooge_pid = pid("scrooge@farmly.gr")
    daisy_pid = pid("daisy@farmly.gr")
    grandma_pid = pid("grandma@farmly.gr")

    products = [
        (scrooge_pid, "Number One Dime Olive Oil 500 ml", "Olive Oil & Honey", "First cold press, golden harvest from Killmotor Hill.", 9.50, "bottle", 40),
        (scrooge_pid, "Golden Klondike Honey 450 g", "Olive Oil & Honey", "Raw wildflower honey inspired by the Klondike creeks.", 8.00, "jar", 25),
        (scrooge_pid, "Junior Woodchuck Green Olives 500 g", "Olive Oil & Honey", "Cured with lemon and mountain oregano.", 5.20, "jar", 0),
        (daisy_pid, "Duckburg Vine Tomatoes 1 kg", "Vegetables", "Picked fresh at dawn near Tulebug River.", 3.40, "kg", 30),
        (daisy_pid, "Gyro's Greenhouse Cucumbers 1 kg", "Vegetables", "Crisp cucumbers grown with Little Helper irrigation.", 2.60, "kg", 22),
        (daisy_pid, "Webfoot Baby Spinach 500 g", "Vegetables", "Washed and ready for Duckburg salads.", 2.90, "bag", 15),
        (grandma_pid, "Grandma's Barn Yogurt 500 g", "Dairy", "Rich, traditional strained farm yogurt.", 4.80, "tub", 18),
        (grandma_pid, "Calisota Aged Cheese 350 g", "Dairy", "Matured 12 months in Grandma Duck's cellar.", 7.50, "pack", 12),
    ]
    conn.executemany(
        """INSERT INTO products (producer_id, name, category, description, price, unit, stock)
        VALUES (?, ?, ?, ?, ?, ?, ?)""",
        products,
    )

    donald_id = uid("donald@farmly.gr")
    launchpad_id = uid("launchpad@farmly.gr")

    conn.execute("INSERT OR IGNORE INTO favorites (member_id, producer_id) VALUES (?, ?)", (donald_id, scrooge_pid))

    # Delivered order (allows existing review)
    cur = conn.execute(
        """INSERT INTO orders
        (order_number, member_id, producer_id, transporter_id, delivery_address, payment_method, subtotal, delivery_fee, total, status)
        VALUES (?, ?, ?, ?, ?, 'Pay on delivery', ?, ?, ?, ?)""",
        ("FM-1001", donald_id, scrooge_pid, launchpad_id, "1313 Webfoot Walk, Duckburg, Calisota", 27.00, 3.00, 30.00, "Delivered"),
    )
    o1_id = cur.lastrowid
    p_oil = conn.execute("SELECT id, name, price FROM products WHERE name LIKE 'Number One Dime%'").fetchone()
    p_honey = conn.execute("SELECT id, name, price FROM products WHERE name LIKE 'Golden Klondike%'").fetchone()
    conn.executemany(
        "INSERT INTO order_items (order_id, product_id, product_name, unit_price, quantity, line_total) VALUES (?, ?, ?, ?, ?, ?)",
        [
            (o1_id, p_oil["id"], p_oil["name"], p_oil["price"], 2, 19.00),
            (o1_id, p_honey["id"], p_honey["name"], p_honey["price"], 1, 8.00),
        ],
    )
    conn.execute(
        "INSERT INTO reviews (order_id, member_id, producer_id, rating, comment) VALUES (?, ?, ?, ?, ?)",
        (o1_id, donald_id, scrooge_pid, 5, "Outstanding golden olive oil and Klondike honey. Quacking fast delivery by Launchpad!"),
    )

    # Ready order (for transporter to pick up)
    cur2 = conn.execute(
        """INSERT INTO orders
        (order_number, member_id, producer_id, delivery_address, payment_method, subtotal, delivery_fee, total, status)
        VALUES (?, ?, ?, ?, 'Pay on delivery', ?, ?, ?, ?)""",
        ("FM-1002", donald_id, daisy_pid, "1313 Webfoot Walk, Duckburg, Calisota", 6.30, 3.00, 9.30, "Ready"),
    )
    o2_id = cur2.lastrowid
    p_tom = conn.execute("SELECT id, name, price FROM products WHERE name LIKE 'Duckburg Vine%'").fetchone()
    p_spin = conn.execute("SELECT id, name, price FROM products WHERE name LIKE 'Webfoot Baby%'").fetchone()
    conn.executemany(
        "INSERT INTO order_items (order_id, product_id, product_name, unit_price, quantity, line_total) VALUES (?, ?, ?, ?, ?, ?)",
        [
            (o2_id, p_tom["id"], p_tom["name"], p_tom["price"], 1, 3.40),
            (o2_id, p_spin["id"], p_spin["name"], p_spin["price"], 1, 2.90),
        ],
    )

    # Pending order (for producer to mark ready)
    cur3 = conn.execute(
        """INSERT INTO orders
        (order_number, member_id, producer_id, delivery_address, payment_method, subtotal, delivery_fee, total, status)
        VALUES (?, ?, ?, ?, 'Pay on delivery', ?, ?, ?, ?)""",
        ("FM-1003", donald_id, scrooge_pid, "1313 Webfoot Walk, Duckburg, Calisota", 9.50, 3.00, 12.50, "Pending"),
    )
    o3_id = cur3.lastrowid
    conn.execute(
        "INSERT INTO order_items (order_id, product_id, product_name, unit_price, quantity, line_total) VALUES (?, ?, ?, ?, ?, ?)",
        (o3_id, p_oil["id"], p_oil["name"], p_oil["price"], 1, 9.50),
    )
