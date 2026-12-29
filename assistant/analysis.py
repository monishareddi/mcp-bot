# Sales calculations used by both the analytics server and the reports server.
import re
from datetime import date, timedelta

from . import db, engine
from .seed import month_start

DIMENSIONS = ("product", "category", "region")


def parse_period(period, today=None):
    """'last_month', 'this_month' or 'YYYY-MM' -> (label, first day, day after the last)."""
    today = today or date.today()
    text = period.strip().lower().replace(" ", "_")
    if text in ("last_month", "this_month"):
        start = month_start(today, 1 if text == "last_month" else 0)
    elif re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", text) and text[:4] != "0000":
        start = date(int(text[:4]), int(text[5:]), 1)
    else:
        raise ValueError("period must be 'last_month', 'this_month' or a month like '2026-11'")
    return start.isoformat()[:7], start, month_start(start, -1)


def check_dimension(dimension):
    if dimension not in DIMENSIONS:
        raise ValueError(f"dimension must be one of: {', '.join(DIMENSIONS)}")


def load(period, today=None):
    label, start, end = parse_period(period, today)
    orders = db.orders_between(start, end)
    if not orders:
        raise ValueError(f"There are no orders in {label}")
    return label, start, end, orders


def totals(orders, dimension):
    return dict(engine.group_sum([o[dimension] for o in orders], [o["revenue"] for o in orders]))


def change(new, old):
    return round((new - old) / old * 100, 1) if old else None


def summary(period, today=None):
    label, _, _, orders = load(period, today)
    stats = engine.summarize([o["revenue"] for o in orders])
    return {"month": label, "orders": stats["count"], "revenue": round(stats["total"]),
            "average_order": round(stats["mean"]), "median_order": round(stats["median"]),
            "largest_order": round(stats["max"])}


def breakdown(period, dimension, today=None):
    check_dimension(dimension)
    label, _, _, orders = load(period, today)
    groups = totals(orders, dimension)
    whole = sum(groups.values())
    return {"month": label, "dimension": dimension, "rows": [
        {"name": k, "revenue": round(v), "share_percent": round(v / whole * 100, 1) if whole else 0}
        for k, v in groups.items()]}


def compare(period, dimension, today=None):
    check_dimension(dimension)
    today = today or date.today()
    label, start, end, orders = load(period, today)
    previous_start = month_start(start, 1)
    before = db.orders_between(previous_start, start)
    if not before:
        raise ValueError(f"There are no orders in the month before {label}")
    now, old = totals(orders, dimension), totals(before, dimension)
    rows = [{"name": k, "revenue": round(now.get(k, 0)), "previous": round(old.get(k, 0)),
             "change_percent": change(now.get(k, 0), old.get(k, 0))} for k in sorted({*now, *old})]
    rows.sort(key=lambda r: r["revenue"] - r["previous"])
    result = {"month": label, "previous_month": previous_start.isoformat()[:7],
              "revenue": round(sum(now.values())), "previous_revenue": round(sum(old.values())),
              "change_percent": change(sum(now.values()), sum(old.values())),
              "dimension": dimension, "rows": rows}
    if end > today:
        result["note"] = f"{label} is not finished, so it is being compared with a full month"
    return result


def daily(orders, start, end):
    by_day = dict(engine.group_sum([str(o["order_date"])[:10] for o in orders],
                                   [o["revenue"] for o in orders]))
    days = [(start + timedelta(days=n)).isoformat() for n in range((end - start).days)]
    return [(d, by_day.get(d, 0.0)) for d in days]


def unusual_days(period, today=None):
    today = today or date.today()
    label, start, end, orders = load(period, today)
    series = daily(orders, start, min(end, today))
    values = [v for _, v in series]
    return {"month": label,
            "typical_day_revenue": round(engine.summarize(values)["median"]) if values else 0,
            "unusual_days": [{"date": series[i][0], "revenue": round(series[i][1]),
                              "score": round(z, 1)}
                             for i, z in engine.find_outliers(values, 3.5)]}


def forecast(today=None):
    today = today or date.today()
    orders = db.orders_between(month_start(today, 12), month_start(today))
    monthly = sorted(engine.group_sum([str(o["order_date"])[:7] for o in orders],
                                      [o["revenue"] for o in orders]))
    if len(monthly) < 3:
        raise ValueError("A forecast needs at least 3 full months of orders")
    fit = engine.linear_fit([v for _, v in monthly])
    return {"forecast_month": month_start(today).isoformat()[:7],
            "forecast_revenue": round(max(0, fit["intercept"] + fit["slope"] * len(monthly))),
            "monthly_trend": round(fit["slope"]), "fit_r2": round(fit["r2"], 2),
            "history": [{"month": m, "revenue": round(v)} for m, v in monthly],
            "note": "Straight-line trend only; it ignores seasons. A low fit_r2 means a weak guess."}
