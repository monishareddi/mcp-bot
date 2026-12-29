# Simple predictions that the ML model has to beat.
# Run with: python -m ml.baseline
import json

from .data import load_deliveries, split
from .load_data import ROOT


def scores(actual, predicted):
    error = predicted - actual
    return {"mae_days": round(float(error.abs().mean()), 2),
            "average_error_days": round(float(error.mean()), 2),
            "within_3_days_percent": round(float((error.abs() <= 3).mean() * 100), 1)}


def baselines(train, orders):
    """Everything is learned from the training orders only."""
    median = train["actual_days"].median()
    # Olist promises late dates to be safe, so remove the usual extra days
    padding = (train["promised_days"] - train["actual_days"]).median()
    route = ["seller_state", "customer_state"]
    routes = train.groupby(route)["actual_days"].agg(["median", "size"]).reset_index()
    routes = routes[routes["size"] >= 30]
    by_route = orders[route].merge(routes, on=route, how="left")["median"].fillna(median)
    return {
        "olist_promise": orders["promised_days"],
        "olist_promise_without_padding": orders["promised_days"] - padding,
        "overall_median": orders["actual_days"] * 0 + median,
        "route_median": by_route.set_axis(orders.index),
    }


def main():
    parts = dict(zip(("train", "validation", "test"), split(load_deliveries())))
    results = {}
    for name, part in parts.items():
        results[name] = {"orders": len(part), "late_percent": round(float(part["late"].mean() * 100), 1),
                         "median_days": round(float(part["actual_days"].median()), 1),
                         "first_day": str(part["purchased"].min().date()),
                         "last_day": str(part["purchased"].max().date())}
        print(f"{name:12}{results[name]}")
    for name in ("validation", "test"):
        print(f"\n{name}: baseline, average miss (days), average error, within 3 days")
        results[name]["baselines"] = {}
        for baseline, predicted in baselines(parts["train"], parts[name]).items():
            score = scores(parts[name]["actual_days"], predicted)
            results[name]["baselines"][baseline] = score
            print(f"  {baseline:32}{score['mae_days']:>7}{score['average_error_days']:>8}"
                  f"{score['within_3_days_percent']:>7}%")
    path = ROOT / "results" / "baseline.json"
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps(results, indent=2), encoding="utf-8")
    print(f"\nSaved to {path}")


if __name__ == "__main__":
    main()
