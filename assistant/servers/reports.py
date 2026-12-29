from datetime import date
from html import escape
from typing import Any

from mcp.server import MCPServer

from .. import analysis, config
from .common import LOCAL_WRITE, READ, friendly

mcp = MCPServer("reports", log_level="WARNING")
STYLE = """
body{font:16px/1.55 system-ui,sans-serif;color:#1d2733;background:#fff;max-width:820px;margin:40px auto;padding:0 20px}
h1{margin:0 0 4px}h2{margin:36px 0 10px;font-size:20px}.muted{color:#5b6875}
.tiles{display:flex;flex-wrap:wrap;gap:32px;margin:28px 0}.tiles b{display:block;font-size:26px}
table{border-collapse:collapse;width:100%}td,th{padding:8px;border-bottom:1px solid #dde3e8;text-align:right}
td:first-child,th:first-child{text-align:left}.bar{height:12px;background:#2468a8;border-radius:2px}
td.graph{width:35%}"""


def rupees(value):
    """Indian digit grouping: 1234567 -> ₹12,34,567"""
    digits, sign = str(abs(round(value))), "-" if round(value) < 0 else ""
    head, tail = digits[:-3], digits[-3:]
    parts = []
    while head:
        parts.insert(0, head[-2:])
        head = head[:-2]
    return f"{sign}₹{','.join([*parts, tail])}"


def percent(value):
    return "new" if value is None else f"{value:+.1f}%"


def comparison_table(result):
    top = max([r["revenue"] for r in result["rows"]] + [1])
    rows = "".join(
        f"<tr><td>{escape(r['name'])}</td><td class=graph><div class=bar style='width:"
        f"{max(0, r['revenue']) / top * 100:.1f}%'></div></td><td>{rupees(r['revenue'])}</td>"
        f"<td>{rupees(r['previous'])}</td><td>{percent(r['change_percent'])}</td></tr>"
        for r in sorted(result["rows"], key=lambda r: -r["revenue"]))
    return (f"<table><tr><th>{result['dimension'].title()}</th><th></th><th>{result['month']}</th>"
            f"<th>{result['previous_month']}</th><th>Change</th></tr>{rows}</table>")


@mcp.tool(annotations=LOCAL_WRITE)
@friendly
def create_sales_report(insights: list[str], period: str = "last_month") -> dict[str, Any]:
    """Save an HTML sales report for a month. The tables and figures are filled in for you;
    pass 3 to 5 short insights based on what the other tools returned."""
    insights = [i.strip() for i in insights if i.strip()]
    if not insights:
        raise ValueError("Pass at least one insight")
    summary = analysis.summary(period)
    regions = analysis.compare(period, "region")
    products = analysis.compare(period, "product")
    unusual = analysis.unusual_days(period)
    month = summary["month"]
    tiles = "".join(f"<div><span class=muted>{name}</span><b>{value}</b></div>" for name, value in [
        ("Revenue", rupees(summary["revenue"])), ("Orders", f"{summary['orders']:,}"),
        ("Average order", rupees(summary["average_order"])),
        (f"Change from {regions['previous_month']}", percent(regions["change_percent"]))])
    days = "".join(f"<li>{d['date']}: {rupees(d['revenue'])}</li>" for d in unusual["unusual_days"])
    note = f"<p class=muted>{escape(regions['note'])}</p>" if "note" in regions else ""
    page = f"""<!DOCTYPE html><html lang=en><meta charset=utf-8>
<meta name=viewport content="width=device-width"><title>Sales report {month}</title>
<style>{STYLE}</style><h1>Sales report: {month}</h1>
<p class=muted>Created {date.today().isoformat()}</p>{note}<div class=tiles>{tiles}</div>
<h2>Insights</h2><ul>{''.join(f'<li>{escape(i)}</li>' for i in insights)}</ul>
<h2>Regions</h2>{comparison_table(regions)}<h2>Products</h2>{comparison_table(products)}
<h2>Unusual days</h2><p>A typical day brought in {rupees(unusual['typical_day_revenue'])}.</p>
<ul>{days or '<li>None found.</li>'}</ul></html>"""
    config.REPORTS.mkdir(parents=True, exist_ok=True)
    path = config.REPORTS / f"sales-report-{month}.html"
    path.write_text(page, encoding="utf-8")
    return {"report": str(path), "month": month, "revenue": rupees(summary["revenue"])}


@mcp.tool(annotations=READ)
@friendly
def list_reports() -> dict[str, Any]:
    """List the saved reports."""
    return {"reports": sorted(p.name for p in config.REPORTS.glob("*.html"))}


if __name__ == "__main__":
    mcp.run()
