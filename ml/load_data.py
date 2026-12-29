# Stage 1: cleans the Olist CSV files and puts them into data/olist.db
# Run with: python -m ml.load_data
import os
import sqlite3
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
CSV_DIR = ROOT / "data" / "olist"
DB_FILE = ROOT / "data" / "olist.db"

FILES = {
    "orders": "olist_orders_dataset.csv",
    "order_items": "olist_order_items_dataset.csv",
    "customers": "olist_customers_dataset.csv",
    "sellers": "olist_sellers_dataset.csv",
    "products": "olist_products_dataset.csv",
    "payments": "olist_order_payments_dataset.csv",
    "reviews": "olist_order_reviews_dataset.csv",
    "geolocation": "olist_geolocation_dataset.csv",
    "categories": "product_category_name_translation.csv",
}


# One row per item sold. Everything about sales uses this view, so "revenue" always means the same
# thing: item prices without freight, leaving out cancelled and unavailable orders.
SALES_VIEW = """
CREATE VIEW sales AS
SELECT i.order_id, substr(o.order_purchase_timestamp, 1, 10) AS order_date,
       substr(o.order_purchase_timestamp, 1, 7) AS month, p.category,
       c.customer_state, s.seller_state, i.price AS revenue, i.freight_value AS freight
FROM order_items i
JOIN orders o ON o.order_id = i.order_id
JOIN products p ON p.product_id = i.product_id
JOIN customers c ON c.customer_id = o.customer_id
JOIN sellers s ON s.seller_id = i.seller_id
WHERE o.order_status NOT IN ('canceled', 'unavailable')
"""


def read_csvs(folder):
    missing = [name for name in FILES.values() if not (folder / name).exists()]
    if missing:
        raise SystemExit(f"Missing files in {folder}: {', '.join(missing)}")
    return {table: pd.read_csv(folder / name, encoding="utf-8-sig") for table, name in FILES.items()}


def clean(tables):
    tables = dict(tables)

    # use the English category names and fix the spelling mistakes in the column names
    products = tables["products"].merge(tables.pop("categories"), on="product_category_name", how="left")
    products["category"] = (products["product_category_name_english"]
                            .fillna(products["product_category_name"]).fillna("unknown"))
    products = products.drop(columns=["product_category_name", "product_category_name_english"])
    tables["products"] = products.rename(columns={
        "product_name_lenght": "product_name_length",
        "product_description_lenght": "product_description_length"})

    # one location per zip code. Some points are outside Brazil, so remove those first.
    geo = tables.pop("geolocation")
    in_brazil = geo["geolocation_lat"].between(-34, 6) & geo["geolocation_lng"].between(-74, -34)
    tables["zip_locations"] = (
        geo[in_brazil].groupby("geolocation_zip_code_prefix")[["geolocation_lat", "geolocation_lng"]]
        .median().reset_index().set_axis(["zip_code_prefix", "lat", "lng"], axis=1))
    return tables


def save(tables, db_file):
    # write to a temporary file first, so a crash can't leave a half finished database
    temp = db_file.with_suffix(".tmp")
    for old in (temp, temp.with_name(temp.name + "-journal")):  # left over from a crash
        old.unlink(missing_ok=True)
    connection = sqlite3.connect(temp)
    try:
        for name, table in tables.items():
            table.to_sql(name, connection, index=False)
        for table, column in [("orders", "order_id"), ("orders", "customer_id"),
                              ("order_items", "order_id"), ("customers", "customer_id"),
                              ("products", "product_id"), ("sellers", "seller_id")]:
            connection.execute(f"CREATE INDEX idx_{table}_{column} ON {table}({column})")
        connection.execute(SALES_VIEW)
        connection.commit()
    finally:
        connection.close()
    os.replace(temp, db_file)


def main():
    tables = clean(read_csvs(CSV_DIR))
    save(tables, DB_FILE)
    for name, table in tables.items():
        print(f"{name:15}{len(table):>10,} rows")
    print(f"Saved to {DB_FILE}")


if __name__ == "__main__":
    main()
