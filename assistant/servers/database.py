from typing import Any

from mcp.server import MCPServer

from .. import db
from .common import READ, friendly

mcp = MCPServer("database", log_level="WARNING")


def table_names():
    sql = ("SELECT table_name FROM information_schema.tables WHERE table_schema = 'public' ORDER BY 1"
           if db.is_postgres() else "SELECT name FROM sqlite_master WHERE type IN ('table', 'view') ORDER BY 1")
    return [row[0] for row in db.query(sql)[1]]


@mcp.tool(annotations=READ)
@friendly
def list_tables() -> dict[str, Any]:
    """List the tables. The `sales` table has one row per item sold and is the easiest for sales questions."""
    return {"database": "PostgreSQL" if db.is_postgres() else "SQLite", "tables": table_names()}


@mcp.tool(annotations=READ)
@friendly
def describe_table(table: str) -> dict[str, Any]:
    """Show a table's columns and three sample rows."""
    if table not in table_names():
        raise ValueError(f"No table called {table}. Tables: {', '.join(table_names())}")
    columns, rows = db.query(f'SELECT * FROM "{table}" LIMIT 3')
    return {"table": table, "columns": columns, "sample": rows}


@mcp.tool(annotations=READ)
@friendly
def run_query(sql: str) -> dict[str, Any]:
    """Answer any other question about the data with one read-only SQL SELECT. Returns at most 100 rows.
    Tables:
    sales (one row per item sold, use it for revenue): order_id, order_date, month, category,
    customer_state, seller_state, revenue, freight.
    orders: order_id, customer_id, order_status, order_purchase_timestamp,
    order_delivered_customer_date, order_estimated_delivery_date.
    order_items: order_id, product_id, seller_id, price, freight_value.
    customers: customer_id, customer_unique_id, customer_city, customer_state.
    sellers: seller_id, seller_city, seller_state.
    products: product_id, category, product_weight_g.
    payments: order_id, payment_type, payment_installments, payment_value.
    reviews: review_id, order_id, review_score.
    An order can have several rows, so count orders with COUNT(DISTINCT order_id)."""
    columns, rows = db.query(sql, limit=101)
    return {"columns": columns, "rows": rows[:100], "more_rows_exist": len(rows) > 100}


if __name__ == "__main__":
    mcp.run()
