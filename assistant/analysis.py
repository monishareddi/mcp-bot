# Sales calculations used by both the analytics server and the reports server.
import re
from datetime import date, timedelta

from . import db, engine

LAST_FULL_MONTH = "2018-07"
# Orders fade out from about 22 August 2018 because the data collection ends there.
INCOMPLETE = {"2018-08": "The data for August 2018 is incomplete: orders fade out after the 21st. "
                         "Don't read a fall in this month as a real drop in sales."}
DIMENSIONS = ("category", "customer_state", "seller_state")
SALES_SQL = ("SELECT order_id, order_date, category, customer_state, seller_state, revenue "
             "FROM sales WHERE month = ?")


def parse_period(period):
    """'last_month' or 'YYYY-MM' -> 'YYYY-MM'. Last month means the last full month in the data."""
    text = period.strip().lower().replace(" ", "_")
    if text == "last_month":
        return LAST_FULL_MONTH
    if re.fullmatch(r"20\d{2}-(0[1-9]|1[0-2])", text):
        return text
    raise ValueError("period must be 'last_month' or a month like '2018-07'")


def month_before(month):
    first = date.fromisoformat(month + "-01")
    return (first - timedelta(days=1)).isoformat()[:7]


def check_dimension(dimension):
    if dimension not in DIMENSIONS:
        raise ValueError(f"dimension must be one of: {', '.join(DIMENSIONS)}")


def load(month):
    columns, rows = db.query(SALES_SQL, (month,))
    if not rows:
        raise ValueError(f"There are no sales in {month}. The data covers 2016-09 to 2018-08")
    return [dict(zip(columns, row)) for row in rows]


def with_note(result):
    note = INCOMPLETE.get(result["month"])
    return {**result, "note": note} if note else result


def totals(sales, dimension):
    return dict(engine.group_sum([s[dimension] for s in sales], [s["revenue"] for s in sales]))


def change(new, old):
    return round((new - old) / old * 100, 1) if old else None


def summary(period):
    month = parse_period(period)
    orders = engine.summarize(list(totals(load(month), "order_id").values()))
    return with_note({
        "month": month, "orders": orders["count"], "revenue": round(orders["total"]),
        "average_order": round(orders["mean"], 2), "median_order": round(orders["median"], 2),
        "largest_order": round(orders["max"], 2)})


def breakdown(period, dimension, limit=10):
    check_dimension(dimension)
    month = parse_period(period)
    groups = totals(load(month), dimension)
    whole = sum(groups.values())
    return with_note({
        "month": month, "dimension": dimension, "groups_in_total": len(groups), "rows": [
            {"name": k, "revenue": round(v), "share_percent": round(v / whole * 100, 1)}
            for k, v in list(groups.items())[:max(1, min(limit, 100))]]})


def compare(period, dimension):
    """Rows are sorted from the biggest fall in revenue to the biggest rise."""
    check_dimension(dimension)
    month = parse_period(period)
    previous = month_before(month)
    now, old = totals(load(month), dimension), totals(load(previous), dimension)
    rows = [{"name": k, "revenue": round(now.get(k, 0)), "previous": round(old.get(k, 0)),
             "change_percent": change(now.get(k, 0), old.get(k, 0))} for k in sorted({*now, *old})]
    rows.sort(key=lambda r: r["revenue"] - r["previous"])
    return with_note({
        "month": month, "previous_month": previous, "dimension": dimension,
        "revenue": round(sum(now.values())), "previous_revenue": round(sum(old.values())),
        "change_percent": change(sum(now.values()), sum(old.values())), "rows": rows})


def unusual_days(period):
    month = parse_period(period)
    by_day = totals(load(month), "order_date")
    first = date.fromisoformat(month + "-01")
    days = [first + timedelta(days=n) for n in range(31)]
    series = [(d.isoformat(), by_day.get(d.isoformat(), 0.0)) for d in days if d.month == first.month]
    values = [v for _, v in series]
    return with_note({
        "month": month, "typical_day_revenue": round(engine.summarize(values)["median"]),
        "unusual_days": [{"date": series[i][0], "revenue": round(series[i][1])}
                         for i, _ in engine.find_outliers(values, 3.5)]})
