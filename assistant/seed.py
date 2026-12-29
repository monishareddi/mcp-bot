# Makes fake sales data for the last 12 full months, up to yesterday.
import csv
import json
import os
import random
import sqlite3
from datetime import date, timedelta

from . import config

PRODUCTS = {  # product: (category, unit price in rupees, popularity)
    "Laptop Pro": ("Computers", 72000, 3), "Laptop Air": ("Computers", 48000, 5),
    "Monitor 27": ("Accessories", 18500, 6), "Keyboard": ("Accessories", 2400, 10),
    "Headset": ("Accessories", 3900, 9), "Cloud Backup": ("Services", 6000, 6),
    "Support Plan": ("Services", 9500, 4),
}
COMPANIES = ["Aster Foods", "Bluepeak Logistics", "Cobalt Studios", "Dune Textiles",
             "Everline Health", "Fernway Schools", "Granite Works", "Harbor Retail",
             "Indigo Farms", "Juniper Travels", "Kite Robotics", "Lumen Energy"]
REGIONS = ["North", "South", "East", "West"]
SCHEMA = [
    "CREATE TABLE customers (id INTEGER PRIMARY KEY, company TEXT, region TEXT, segment TEXT)",
    "CREATE TABLE orders (id INTEGER PRIMARY KEY, order_date DATE, customer_id INTEGER, "
    "product TEXT, category TEXT, region TEXT, quantity INTEGER, "
    "unit_price DOUBLE PRECISION, revenue DOUBLE PRECISION)",
]


def month_start(day, back=0):
    index = day.year * 12 + day.month - 1 - back
    return date(index // 12, index % 12 + 1, 1)


def make_rows(today):
    rng = random.Random(42)
    customers = [(i, name, REGIONS[i % 4], ["Small", "Medium", "Large"][i % 3])
                 for i, name in enumerate(COMPANIES, 1)]
    names, weights = list(PRODUCTS), [p[2] for p in PRODUCTS.values()]
    orders, first, last_month = [], month_start(today, 12), month_start(today, 1)

    def add(day, customer, product, qty):
        category, price, _ = PRODUCTS[product]
        orders.append((len(orders) + 1, day.isoformat(), customer[0], product, category,
                       customer[2], qty, float(price), float(price * qty)))

    day = first
    while day < today:
        age = (day.year - first.year) * 12 + day.month - first.month
        for _ in range(rng.randint(3, 5) + age // 4):
            customer = rng.choice(customers)
            # West gets fewer orders last month, so there is something to find
            if month_start(day) == last_month and customer[2] == "West" and rng.random() < 0.6:
                continue
            add(day, customer, rng.choices(names, weights)[0], rng.randint(1, 4))
        if day == last_month + timedelta(days=17):  # one very big order
            add(day, customers[0], "Laptop Pro", 25)
        day += timedelta(days=1)
    return customers, orders


def write_database(connection, customers, orders, mark="?"):
    cursor = connection.cursor()
    for statement in SCHEMA:
        cursor.execute(statement)
    cursor.executemany(f"INSERT INTO customers VALUES ({','.join([mark] * 4)})", customers)
    cursor.executemany(f"INSERT INTO orders VALUES ({','.join([mark] * 9)})", orders)
    connection.commit()


def seed(today=None):
    today = today or date.today()
    config.DATA.mkdir(parents=True, exist_ok=True)
    (config.DATA / "sheets").mkdir(exist_ok=True)
    customers, orders = make_rows(today)
    rng = random.Random(7)

    stages = ["Lead", "Qualified", "Proposal", "Won", "Lost"]
    crm = {
        "customers": [{"id": i, "company": c, "region": r, "segment": s,
                       "contact": f"accounts@{c.split()[0].lower()}.example"}
                      for i, c, r, s in customers],
        "deals": [{"id": n, "customer_id": rng.randint(1, len(customers)),
                   "title": f"{rng.choice(list(PRODUCTS))} rollout", "stage": rng.choice(stages),
                   "value": rng.randrange(50, 900) * 1000} for n in range(1, 25)],
    }
    (config.DATA / "crm.json").write_text(json.dumps(crm, indent=1), encoding="utf-8")

    actual = {}
    for order in orders:
        actual[order[1][:7]] = actual.get(order[1][:7], 0) + order[8]
    with open(config.DATA / "sheets" / "targets.csv", "w", newline="", encoding="utf-8") as f:
        out = csv.writer(f)
        out.writerow(["month", "revenue_target"])
        for back in range(12, -1, -1):
            month = month_start(today, back).isoformat()[:7]
            base = actual.get(month) if back else actual.get(month_start(today, 1).isoformat()[:7])
            out.writerow([month, round((base or 0) * rng.uniform(0.92, 1.1), -4)])
    with open(config.DATA / "sheets" / "follow_ups.csv", "w", newline="", encoding="utf-8") as f:
        csv.writer(f).writerow(["date", "owner", "action"])

    # The database goes last, so its presence means the whole seed finished.
    partial = config.DATA / f"sales.{os.getpid()}.tmp"
    partial.unlink(missing_ok=True)
    connection = sqlite3.connect(partial)
    try:
        write_database(connection, customers, orders)
    finally:
        connection.close()
    os.replace(partial, config.DB_FILE)
    return len(orders)


def ensure():
    if not config.DB_FILE.exists():
        seed()


def seed_postgres():
    """Creates the demo tables in DATABASE_URL. Fails if they already exist."""
    import psycopg
    with psycopg.connect(os.environ["DATABASE_URL"]) as connection:
        write_database(connection, *make_rows(date.today()), mark="%s")
