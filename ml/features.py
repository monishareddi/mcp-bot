# Turns orders into numbers for the model.
# Rule: a feature may only use what was known at the moment the order was placed.
import sqlite3

import numpy as np
import pandas as pd

from .load_data import DB_FILE

# All features are plain numbers (locations instead of state names),
# which also keeps the C++ version of the model simple.
FEATURES = [
    "distance_km", "customer_lat", "customer_lng", "seller_lat", "seller_lng", "same_state",
    "items", "sellers", "price", "freight", "weight_kg", "volume_litres",
    "pays_by_boleto", "installments", "weekday", "hour", "month", "promised_days",
    "seller_orders_so_far", "seller_past_days", "seller_past_handling_days",
    "route_recent_days", "state_recent_days", "all_recent_days",
]

DETAILS_SQL = """
WITH ranked AS (
    SELECT i.*, p.product_weight_g AS grams,
           p.product_length_cm * p.product_height_cm * p.product_width_cm AS cm3
    FROM order_items i JOIN products p ON p.product_id = i.product_id
), basket AS (
    SELECT order_id, COUNT(*) AS items, COUNT(DISTINCT seller_id) AS sellers, SUM(price) AS price,
           SUM(freight_value) AS freight, SUM(grams) / 1000.0 AS weight_kg,
           SUM(cm3) / 1000.0 AS volume_litres
    FROM ranked GROUP BY order_id
), paid AS (
    SELECT order_id, MAX(payment_type = 'boleto') AS pays_by_boleto,
           MAX(payment_installments) AS installments
    FROM payments GROUP BY order_id
)
SELECT o.order_id, o.order_delivered_carrier_date AS shipped, f.seller_id, b.items, b.sellers,
       b.price, b.freight, b.weight_kg, b.volume_litres, paid.pays_by_boleto, paid.installments,
       cz.lat AS customer_lat, cz.lng AS customer_lng, sz.lat AS seller_lat, sz.lng AS seller_lng
FROM orders o
JOIN customers c ON c.customer_id = o.customer_id
JOIN basket b ON b.order_id = o.order_id
JOIN order_items f ON f.order_id = o.order_id AND f.order_item_id = 1
JOIN sellers s ON s.seller_id = f.seller_id
LEFT JOIN paid ON paid.order_id = o.order_id
LEFT JOIN zip_locations cz ON cz.zip_code_prefix = c.customer_zip_code_prefix
LEFT JOIN zip_locations sz ON sz.zip_code_prefix = s.seller_zip_code_prefix
"""


def distance_km(lat1, lng1, lat2, lng2):
    """Straight-line distance over the earth's surface (haversine formula)."""
    lat1, lng1, lat2, lng2 = (np.radians(v) for v in (lat1, lng1, lat2, lng2))
    a = (np.sin((lat2 - lat1) / 2) ** 2
         + np.cos(lat1) * np.cos(lat2) * np.sin((lng2 - lng1) / 2) ** 2)
    return 6371 * 2 * np.arcsin(np.sqrt(a))


def past_average(orders, finished_at, value, keys, days=None):
    """For each order: count and average of `value` over earlier orders with the same keys
    that had already finished when this order was placed. `days` keeps only recent ones."""
    events = orders[keys].assign(time=orders[finished_at], value=orders[value], everyone=0)
    events = events.dropna(subset=["time", "value"]).sort_values("time")
    by = keys or ["everyone"]
    groups = events.groupby(by)["value"]
    events["count"], events["total"] = groups.cumcount() + 1, groups.cumsum()

    def totals_before(moment):
        wanted = orders[keys].assign(time=moment, everyone=0, row=np.arange(len(orders)))
        found = pd.merge_asof(wanted.sort_values("time"), events[[*by, "time", "count", "total"]],
                              on="time", by=by, allow_exact_matches=False)
        return found.sort_values("row")[["count", "total"]].fillna(0).to_numpy()

    totals = totals_before(orders["purchased"])
    if days:
        totals = totals - totals_before(orders["purchased"] - pd.Timedelta(days=days))
    count = totals[:, 0]
    return count, np.where(count > 0, totals[:, 1] / np.maximum(count, 1), np.nan)


def add_features(orders, db_file=DB_FILE):
    connection = sqlite3.connect(db_file)
    try:
        details = pd.read_sql(DETAILS_SQL, connection, parse_dates=["shipped"])
    finally:
        connection.close()
    out = orders.merge(details, on="order_id", how="left", validate="one_to_one")

    out["distance_km"] = distance_km(out["customer_lat"], out["customer_lng"],
                                     out["seller_lat"], out["seller_lng"])
    out["same_state"] = (out["customer_state"] == out["seller_state"]).astype(int)
    out["weekday"] = out["purchased"].dt.dayofweek
    out["hour"] = out["purchased"].dt.hour
    out["month"] = out["purchased"].dt.month
    # some shipping dates are before the purchase, which is impossible
    handling = (out["shipped"] - out["purchased"]) / pd.Timedelta(days=1)
    out["handling_days"] = handling.where(handling >= 0)

    out["seller_orders_so_far"], out["seller_past_days"] = past_average(
        out, "delivered", "actual_days", ["seller_id"])
    out["seller_past_handling_days"] = past_average(out, "shipped", "handling_days", ["seller_id"])[1]
    out["route_recent_days"] = past_average(
        out, "delivered", "actual_days", ["seller_state", "customer_state"], days=60)[1]
    out["state_recent_days"] = past_average(
        out, "delivered", "actual_days", ["customer_state"], days=30)[1]
    out["all_recent_days"] = past_average(out, "delivered", "actual_days", [], days=14)[1]
    out[FEATURES] = out[FEATURES].astype(float)
    return out
