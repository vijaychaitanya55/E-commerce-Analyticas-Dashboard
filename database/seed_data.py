"""
Generates a realistic synthetic e-commerce dataset and loads it into the
`ecommerce_analytics` MySQL database created by schema.sql.

Why synthetic instead of a downloaded dataset? It's fully reproducible
(seeded), has no licensing ambiguity, and — more importantly — I can bake
in the exact patterns the dashboard's queries are meant to surface:
  - a Pareto-ish split where a minority of customers drive most of the
    revenue (so the RFM/customer-segment query in queries.sql has
    something real to find)
  - a Nov/Dec holiday seasonality bump (so the month-over-month growth
    window-function query has a genuine trend, not just noise)
  - a few clearly dominant product categories (so "top products" isn't
    a coin flip)

Run with:  python database/seed_data.py
"""

import random
from datetime import date, timedelta

import mysql.connector
from faker import Faker

fake = Faker()
Faker.seed(42)
random.seed(42)

DB_CONFIG = {
    "host": "localhost",
    "user": "dashboard_user",
    "password": "dashboard_pass",
    "database": "ecommerce_analytics",
}

NUM_CUSTOMERS = 400
NUM_PRODUCTS_PER_CATEGORY = 25
NUM_ORDERS = 6000
DATE_RANGE_DAYS = 730  # 2 years of order history, ending today

CATEGORIES = {
    "Electronics": (25, 900),
    "Home & Kitchen": (10, 250),
    "Clothing": (8, 150),
    "Books": (5, 60),
    "Sports & Outdoors": (10, 300),
    "Beauty": (5, 120),
}

US_STATES_CITIES = [
    ("California", "Los Angeles"), ("California", "San Francisco"),
    ("Texas", "Austin"), ("Texas", "Houston"),
    ("New York", "New York City"), ("New York", "Buffalo"),
    ("Illinois", "Chicago"), ("Washington", "Seattle"),
    ("Florida", "Miami"), ("Georgia", "Atlanta"),
    ("Colorado", "Denver"), ("Massachusetts", "Boston"),
    ("Arizona", "Phoenix"), ("Ohio", "Columbus"), ("Oregon", "Portland"),
]


def gen_customers(cursor, n: int) -> list[int]:
    ids = []
    for _ in range(n):
        state, city = random.choice(US_STATES_CITIES)
        signup = fake.date_between(start_date=f"-{DATE_RANGE_DAYS + 200}d", end_date="-30d")
        cursor.execute(
            "INSERT INTO customers (full_name, email, city, state, signup_date) VALUES (%s, %s, %s, %s, %s)",
            (fake.name(), fake.unique.email(), city, state, signup),
        )
        ids.append(cursor.lastrowid)
    return ids


def gen_products(cursor) -> list[tuple[int, float]]:
    """Returns list of (product_id, unit_price)."""
    products = []
    for category, (lo, hi) in CATEGORIES.items():
        for _ in range(NUM_PRODUCTS_PER_CATEGORY):
            name = f"{fake.word().capitalize()} {category.split(' ')[0]} {fake.word().capitalize()}"
            price = round(random.uniform(lo, hi), 2)
            cursor.execute(
                "INSERT INTO products (product_name, category, unit_price) VALUES (%s, %s, %s)",
                (name, category, price),
            )
            products.append((cursor.lastrowid, price))
    return products


def seasonal_weight(d: date) -> float:
    """Holiday-season bump: November and December order dates are
    weighted heavier so the monthly-trend query has a real seasonal
    pattern to detect."""
    if d.month in (11, 12):
        return 2.5
    if d.month == 1:
        return 0.7  # post-holiday lull
    return 1.0


def gen_orders_and_items(cursor, customer_ids: list[int], products: list[tuple[int, float]], n_orders: int) -> None:
    # Pareto split: 20% of customers ("VIPs") are weighted to place far
    # more orders than the rest, so customer-segment queries have a real
    # signal instead of near-uniform noise.
    n_vip = max(1, len(customer_ids) // 5)
    vip_ids = set(random.sample(customer_ids, n_vip))
    weights = [8.0 if cid in vip_ids else 1.0 for cid in customer_ids]

    today = date.today()
    candidate_dates = [today - timedelta(days=i) for i in range(DATE_RANGE_DAYS)]
    date_weights = [seasonal_weight(d) for d in candidate_dates]

    status_choices = ["completed"] * 90 + ["cancelled"] * 5 + ["returned"] * 5

    for _ in range(n_orders):
        customer_id = random.choices(customer_ids, weights=weights, k=1)[0]
        order_date = random.choices(candidate_dates, weights=date_weights, k=1)[0]
        status = random.choice(status_choices)

        cursor.execute(
            "INSERT INTO orders (customer_id, order_date, status) VALUES (%s, %s, %s)",
            (customer_id, order_date, status),
        )
        order_id = cursor.lastrowid

        n_items = random.randint(1, 5)
        chosen_products = random.sample(products, k=min(n_items, len(products)))
        for product_id, price in chosen_products:
            quantity = random.randint(1, 4)
            cursor.execute(
                "INSERT INTO order_items (order_id, product_id, quantity, unit_price) VALUES (%s, %s, %s, %s)",
                (order_id, product_id, quantity, price),
            )


def main() -> None:
    conn = mysql.connector.connect(**DB_CONFIG)
    cursor = conn.cursor()

    print("Clearing existing data...")
    for table in ("order_items", "orders", "products", "customers"):
        cursor.execute(f"DELETE FROM {table}")
        cursor.execute(f"ALTER TABLE {table} AUTO_INCREMENT = 1")
    conn.commit()

    print(f"Generating {NUM_CUSTOMERS} customers...")
    customer_ids = gen_customers(cursor, NUM_CUSTOMERS)
    conn.commit()

    print(f"Generating {len(CATEGORIES) * NUM_PRODUCTS_PER_CATEGORY} products...")
    products = gen_products(cursor)
    conn.commit()

    print(f"Generating {NUM_ORDERS} orders with line items...")
    gen_orders_and_items(cursor, customer_ids, products, NUM_ORDERS)
    conn.commit()

    cursor.execute("SELECT COUNT(*) FROM order_items")
    item_count = cursor.fetchone()[0]
    print(f"Done. {NUM_ORDERS} orders, {item_count} order_items rows.")

    cursor.close()
    conn.close()


if __name__ == "__main__":
    main()
