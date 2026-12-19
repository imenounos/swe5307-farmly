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
    users = [
        ("Maria Stavrou", "admin@farmly.gr", generate_password_hash("Admin123!"), "admin"),
        ("Nikos Georgiou", "nikos@farmly.gr", generate_password_hash("Member123!"), "member"),
        ("Eleni Papadaki", "eleni@farmly.gr", generate_password_hash("Producer123!"), "producer"),
        ("Kostas Farm", "kostas@farmly.gr", generate_password_hash("Producer123!"), "producer"),
        ("Maria's Dairy", "maria@farmly.gr", generate_password_hash("Producer123!"), "producer"),
        ("Dimitris Karras", "dimitris@farmly.gr", generate_password_hash("Courier123!"), "transporter"),
    ]
    conn.executemany(
        "INSERT INTO users (full_name, email, password_hash, role) VALUES (?, ?, ?, ?)",
        users,
    )

    def uid(email):
        return conn.execute("SELECT id FROM users WHERE email = ?", (email,)).fetchone()["id"]

    profiles = [
        (
            uid("eleni@farmly.gr"),
            "Papadaki Family Grove",
            "Olive Oil & Honey",
            "Cold-pressed extra virgin olive oil and wild Cretan thyme honey harvested by hand in Chania.",
            "Chania, Crete",
            35.5138,
            24.0180,
            "+30 28210 55510",
        ),
        (
            uid("kostas@farmly.gr"),
            "Kostas Farm",
            "Vegetables",
            "Seasonal pesticide-free vegetables picked every morning in Marathon, Attica.",
            "Marathon, Attica",
            38.1526,
            23.9628,
            "+30 22940 55520",
        ),
        (
            uid("maria@farmly.gr"),
            "Maria's Dairy",
            "Dairy",
            "Traditional sheep yogurt, aged graviera, and fresh farm dairy from Arachova.",
            "Arachova, Boeotia",
            38.4810,
            22.5877,
            "+30 22670 55530",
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

    eleni_pid = pid("eleni@farmly.gr")
    kostas_pid = pid("kostas@farmly.gr")
    maria_pid = pid("maria@farmly.gr")

    products = [
        (eleni_pid, "Extra virgin olive oil 500 ml", "Olive Oil & Honey", "First cold press, Koroneiki variety.", 9.50, "bottle", 40),
        (eleni_pid, "Thyme honey 450 g", "Olive Oil & Honey", "Unheated wild Cretan thyme honey.", 8.00, "jar", 25),
        (eleni_pid, "Green cracked olives 500 g", "Olive Oil & Honey", "Cured with lemon and oregano.", 5.20, "jar", 0),
        (kostas_pid, "Vine-ripened tomatoes 1 kg", "Vegetables", "Picked fresh at dawn.", 3.40, "kg", 30),
        (kostas_pid, "Organic cucumbers 1 kg", "Vegetables", "Crisp greenhouse cucumbers.", 2.60, "kg", 22),
        (kostas_pid, "Baby spinach 500 g", "Vegetables", "Washed and ready for salads.", 2.90, "bag", 15),
        (maria_pid, "Strained sheep yogurt 500 g", "Dairy", "Rich, traditional clay-pot yogurt.", 4.80, "tub", 18),
        (maria_pid, "Aged graviera cheese 350 g", "Dairy", "Matured 12 months in mountain cellars.", 7.50, "pack", 12),
    ]
    conn.executemany(
        """INSERT INTO products (producer_id, name, category, description, price, unit, stock)
        VALUES (?, ?, ?, ?, ?, ?, ?)""",
        products,
    )

    nikos_id = uid("nikos@farmly.gr")
    dimitris_id = uid("dimitris@farmly.gr")

    conn.execute("INSERT OR IGNORE INTO favorites (member_id, producer_id) VALUES (?, ?)", (nikos_id, eleni_pid))

    # Delivered order (allows existing review)
    cur = conn.execute(
        """INSERT INTO orders
        (order_number, member_id, producer_id, transporter_id, delivery_address, payment_method, subtotal, delivery_fee, total, status)
        VALUES (?, ?, ?, ?, ?, 'Pay on delivery', ?, ?, ?, ?)""",
        ("FM-1001", nikos_id, eleni_pid, dimitris_id, "Charilaou Trikoupi 45, Pagrati, Athens", 27.00, 3.00, 30.00, "Delivered"),
    )
    o1_id = cur.lastrowid
    p_oil = conn.execute("SELECT id, name, price FROM products WHERE name LIKE 'Extra virgin%'").fetchone()
    p_honey = conn.execute("SELECT id, name, price FROM products WHERE name LIKE 'Thyme honey%'").fetchone()
    conn.executemany(
        "INSERT INTO order_items (order_id, product_id, product_name, unit_price, quantity, line_total) VALUES (?, ?, ?, ?, ?, ?)",
        [
            (o1_id, p_oil["id"], p_oil["name"], p_oil["price"], 2, 19.00),
            (o1_id, p_honey["id"], p_honey["name"], p_honey["price"], 1, 8.00),
        ],
    )
    conn.execute(
        "INSERT INTO reviews (order_id, member_id, producer_id, rating, comment) VALUES (?, ?, ?, ?, ?)",
        (o1_id, nikos_id, eleni_pid, 5, "Outstanding olive oil and fragrant honey. Fast delivery!"),
    )

    # Ready order (for transporter to pick up)
    cur2 = conn.execute(
        """INSERT INTO orders
        (order_number, member_id, producer_id, delivery_address, payment_method, subtotal, delivery_fee, total, status)
        VALUES (?, ?, ?, ?, 'Pay on delivery', ?, ?, ?, ?)""",
        ("FM-1002", nikos_id, kostas_pid, "Charilaou Trikoupi 45, Pagrati, Athens", 8.90, 3.00, 11.90, "Ready"),
    )
    o2_id = cur2.lastrowid
    p_tom = conn.execute("SELECT id, name, price FROM products WHERE name LIKE 'Vine-ripened%'").fetchone()
    p_spin = conn.execute("SELECT id, name, price FROM products WHERE name LIKE 'Baby spinach%'").fetchone()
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
        ("FM-1003", nikos_id, eleni_pid, "Charilaou Trikoupi 45, Pagrati, Athens", 9.50, 3.00, 12.50, "Pending"),
    )
    o3_id = cur3.lastrowid
    conn.execute(
        "INSERT INTO order_items (order_id, product_id, product_name, unit_price, quantity, line_total) VALUES (?, ?, ?, ?, ?, ?)",
        (o3_id, p_oil["id"], p_oil["name"], p_oil["price"], 1, 9.50),
    )
