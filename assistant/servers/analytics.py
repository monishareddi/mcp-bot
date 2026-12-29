from typing import Any

from mcp.server import MCPServer

from .. import analysis
from .common import READ, friendly

mcp = MCPServer("analytics", log_level="WARNING")


@mcp.tool(annotations=READ)
@friendly
def sales_summary(period: str = "last_month") -> dict[str, Any]:
    """Revenue, order count and average order for a month: last_month, this_month or YYYY-MM."""
    return analysis.summary(period)


@mcp.tool(annotations=READ)
@friendly
def sales_breakdown(dimension: str, period: str = "last_month") -> dict[str, Any]:
    """Revenue split by product, category or region for a month, largest first."""
    return analysis.breakdown(period, dimension)


@mcp.tool(annotations=READ)
@friendly
def compare_with_previous_month(dimension: str = "region",
                                period: str = "last_month") -> dict[str, Any]:
    """Compare a month with the one before it, by product, category or region. Biggest falls first."""
    return analysis.compare(period, dimension)


@mcp.tool(annotations=READ)
@friendly
def find_unusual_days(period: str = "last_month") -> dict[str, Any]:
    """Find days in a month whose revenue was far from normal."""
    return analysis.unusual_days(period)


@mcp.tool(annotations=READ)
@friendly
def forecast_revenue() -> dict[str, Any]:
    """Estimate the current month's revenue from the trend of the last 12 full months."""
    return analysis.forecast()


if __name__ == "__main__":
    mcp.run()
