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
td.graph{width:30%}pre{background:#f3f5f7;padding:12px;white-space:pre-wrap}"""


def money(value):
    return f"R$ {value:,.0f}"


def percent(value):
    return "new" if value is None else f"{value:+.1f}%"


def comparison_table(result, title):
    rows = sorted(result["rows"], key=lambda r: -r["revenue"])[:10]
    top = max(r["revenue"] for r in rows) or 1
    lines = "".join(
        f"<tr><td>{escape(r['name'].replace('_', ' '))}</td><td class=graph><div class=bar style='width:"
        f"{r['revenue'] / top * 100:.1f}%'></div></td><td>{money(r['revenue'])}</td>"
        f"<td>{money(r['previous'])}</td><td>{percent(r['change_percent'])}</td></tr>" for r in rows)
    return (f"<h2>{title}</h2><table><tr><th>Name</th><th></th><th>{result['month']}</th>"
            f"<th>{result['previous_month']}</th><th>Change</th></tr>{lines}</table>")


@mcp.tool(annotations=LOCAL_WRITE)
@friendly
def create_sales_report(insights: list[str], period: str = "last_month") -> dict[str, Any]:
    """Save an HTML sales report for a month. The tables and figures are filled in for you;
    pass 3 to 5 short insights based on what the other tools returned."""
    insights = [i.strip() for i in insights if i.strip()]
    if not insights:
        raise ValueError("Pass at least one insight")
    period = analysis.parse_period(period)
    summary = analysis.summary(period)
    categories = analysis.compare(period, "category")
    states = analysis.compare(period, "customer_state")
    unusual = analysis.unusual_days(period)
    month = summary["period"]
    tiles = "".join(f"<div><span class=muted>{name}</span><b>{value}</b></div>" for name, value in [
        ("Revenue", money(summary["revenue"])), ("Orders", f"{summary['orders']:,}"),
        ("Average order", money(summary["average_order"])),
        (f"Change from {categories['previous_month']}", percent(categories["change_percent"]))])
    days = "".join(f"<li>{d['date']}: {money(d['revenue'])}</li>" for d in unusual["unusual_days"])
    note = f"<p><b>Note:</b> {escape(summary['note'])}</p>" if "note" in summary else ""
    sql = escape(analysis.SALES_SQL.replace("?", f"'{month}%'"))
    page = f"""<!DOCTYPE html><html lang=en><meta charset=utf-8>
<meta name=viewport content="width=device-width"><title>Sales report {month}</title>
<style>{STYLE}</style><h1>Sales report: {month}</h1>
<p class=muted>Olist data. Created {date.today().isoformat()}</p>{note}<div class=tiles>{tiles}</div>
<h2>Insights</h2><ul>{''.join(f'<li>{escape(i)}</li>' for i in insights)}</ul>
{comparison_table(categories, "Top 10 categories")}{comparison_table(states, "Top 10 customer states")}
<h2>Unusual days</h2><p>A typical day brought in {money(unusual['typical_day_revenue'])}.</p>
<ul>{days or '<li>None found.</li>'}</ul>
<h2>How this was calculated</h2><p>Revenue is the price of the items sold, without freight. Cancelled
and unavailable orders are left out. The figures come from this query, and the same one for
{categories['previous_month']}:</p><pre>{sql}</pre></html>"""
    config.REPORTS.mkdir(parents=True, exist_ok=True)
    path = config.REPORTS / f"sales-report-{month}.html"
    path.write_text(page, encoding="utf-8")
    return {"report": str(path), "month": month, "revenue": money(summary["revenue"])}


@mcp.tool(annotations=READ)
@friendly
def list_reports() -> dict[str, Any]:
    """List the saved reports."""
    return {"reports": sorted(p.name for p in config.REPORTS.glob("*.html"))}


if __name__ == "__main__":
    mcp.run()
