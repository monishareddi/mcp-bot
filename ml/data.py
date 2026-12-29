# Loads the delivered orders and splits them by time.
import sqlite3

import pandas as pd

from .load_data import DB_FILE

# Older orders are for training and newer ones for testing. A random split would let
# the model learn from the future.
FIRST_DAY = "2017-01-01"   # only a few hundred orders before this
VAL_START = "2018-05-01"
TEST_START = "2018-07-01"
END = "2018-09-01"         # almost no orders after this

ORDERS_SQL = """
SELECT o.order_id, o.order_purchase_timestamp AS purchased,
       o.order_delivered_customer_date AS delivered,
       o.order_estimated_delivery_date AS promised,
       c.customer_state,
       (SELECT s.seller_state FROM order_items i JOIN sellers s ON s.seller_id = i.seller_id
        WHERE i.order_id = o.order_id ORDER BY i.order_item_id LIMIT 1) AS seller_state
FROM orders o JOIN customers c ON c.customer_id = o.customer_id
WHERE o.order_status = 'delivered' AND o.order_delivered_customer_date IS NOT NULL
  AND o.order_purchase_timestamp >= ? AND o.order_purchase_timestamp < ?
"""


def load_deliveries(db_file=DB_FILE):
    connection = sqlite3.connect(db_file)
    try:
        orders = pd.read_sql(ORDERS_SQL, connection, params=(FIRST_DAY, END),
                             parse_dates=["purchased", "delivered", "promised"])
    finally:
        connection.close()
    day = pd.Timedelta(days=1)
    orders["actual_days"] = (orders["delivered"] - orders["purchased"]) / day
    orders["promised_days"] = (orders["promised"] - orders["purchased"]) / day
    # the promise is a date with no time, so arriving on that day is still on time
    orders["late"] = orders["delivered"].dt.normalize() > orders["promised"]
    return orders.sort_values("purchased").reset_index(drop=True)


def split(orders):
    train = orders[orders["purchased"] < VAL_START]
    val = orders[(orders["purchased"] >= VAL_START) & (orders["purchased"] < TEST_START)]
    test = orders[orders["purchased"] >= TEST_START]
    return train, val, test
