from typing import Any

from mcp.server import MCPServer

from .. import analysis
from .common import READ, friendly

mcp = MCPServer("analytics", log_level="WARNING")


@mcp.tool(annotations=READ)
@friendly
def sales_summary(period: str = "last_month") -> dict[str, Any]:
    """Revenue, order count and average order for one month: last_month or YYYY-MM."""
    return analysis.summary(period)


@mcp.tool(annotations=READ)
@friendly
def sales_breakdown(dimension: str, period: str = "last_month", limit: int = 10) -> dict[str, Any]:
    """Top groups by revenue in one month. dimension: category, customer_state or seller_state."""
    return analysis.breakdown(period, dimension, limit)


@mcp.tool(annotations=READ)
@friendly
def compare_with_previous_month(dimension: str = "category",
                                period: str = "last_month") -> dict[str, Any]:
    """Compare a month with the one before it, to see why revenue rose or fell.
    dimension: category, customer_state or seller_state."""
    result = analysis.compare(period, dimension)
    rows = result.pop("rows")
    return {**result, "biggest_falls": [r for r in rows[:5] if r["revenue"] < r["previous"]],
            "biggest_rises": [r for r in rows[:-6:-1] if r["revenue"] > r["previous"]]}


@mcp.tool(annotations=READ)
@friendly
def find_unusual_days(period: str = "last_month") -> dict[str, Any]:
    """Find days in a month whose revenue was far from normal."""
    return analysis.unusual_days(period)


if __name__ == "__main__":
    mcp.run()
