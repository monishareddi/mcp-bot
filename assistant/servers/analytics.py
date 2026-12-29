from typing import Any

from mcp.server import MCPServer

from .. import analysis
from .common import READ, friendly

mcp = MCPServer("analytics", log_level="WARNING")


@mcp.tool(annotations=READ)
@friendly
def sales_summary(period: str = "last_month") -> dict[str, Any]:
    """Total revenue, order count and average order. period: last_month, or a month as YYYY-MM
    (August 2017 is 2017-08). Use a year alone (2017) only for a question about the whole year."""
    return analysis.summary(period)


@mcp.tool(annotations=READ)
@friendly
def sales_breakdown(dimension: str, period: str = "last_month", limit: int = 10) -> dict[str, Any]:
    """Revenue, orders and share of each category, customer_state or seller_state (the dimension),
    highest revenue first. period: last_month, or a month as YYYY-MM
    (August 2017 is 2017-08). Use a year alone (2017) only for a question about the whole year."""
    return analysis.breakdown(period, dimension, limit)


@mcp.tool(annotations=READ)
@friendly
def compare_months(earlier_month: str, later_month: str, dimension: str = "category") -> dict[str, Any]:
    """How revenue changed between two months, in total and for each category, customer_state or
    seller_state (the dimension). From June to July 2018 is earlier_month=2018-06, later_month=2018-07."""
    result = analysis.compare(later_month, dimension, earlier_month)
    rows = result["rows"]

    def show(row):
        return {"name": row["name"], "change": row["revenue"] - row["previous"],
                "from": row["previous"], "to": row["revenue"]}
    rose = result["revenue"] >= result["previous_revenue"]
    answer = {
        "earlier_month": result["previous_month"], "later_month": result["month"],
        "earlier_revenue": result["previous_revenue"], "later_revenue": result["revenue"],
        "total_revenue": f"{'rose' if rose else 'fell'} by {abs(result['change_percent'])}%",
        "dimension": dimension,
        "fell_the_most_first": [show(r) for r in rows[:5] if r["revenue"] < r["previous"]],
        "rose_the_most_first": [show(r) for r in rows[:-6:-1] if r["revenue"] > r["previous"]]}
    return {**answer, "note": result["note"]} if "note" in result else answer


@mcp.tool(annotations=READ)
@friendly
def find_unusual_days(period: str = "last_month") -> dict[str, Any]:
    """Find days in a month whose revenue was far from normal."""
    return analysis.unusual_days(period)


if __name__ == "__main__":
    mcp.run()
