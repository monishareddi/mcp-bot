"""Delivery time predictions for the real Olist orders of July-August 2018."""
import functools
import json
import math
import sqlite3
from typing import Any

from mcp.server import MCPServer

from .. import config
from .common import READ, friendly

mcp = MCPServer("predictions", log_level="WARNING")

LABELS = {
    "distance_km": "distance in km", "customer_lat": "customer location (north-south)",
    "customer_lng": "customer location (east-west)", "seller_lat": "seller location (north-south)",
    "seller_lng": "seller location (east-west)", "same_state": "seller in the same state (1 = yes)",
    "items": "number of items", "sellers": "number of sellers", "price": "price",
    "freight": "freight cost", "weight_kg": "weight in kg", "volume_litres": "volume in litres",
    "pays_by_boleto": "paid by boleto (1 = yes)", "installments": "payment installments",
    "weekday": "weekday (0 = Monday)", "hour": "hour of purchase", "month": "month",
    "promised_days": "days promised to the customer", "seller_orders_so_far": "seller's past orders",
    "seller_past_days": "seller's past delivery days",
    "seller_past_handling_days": "seller's past days to hand over a parcel",
    "route_recent_days": "recent days on this route", "state_recent_days": "recent days to this state",
    "all_recent_days": "recent days for all orders",
}


def rows(sql, params=()):
    path = config.DATA / "predictions.db"
    if not path.exists():
        raise ValueError("There are no predictions yet. Run: python -m ml.score")
    connection = sqlite3.connect(f"{path.as_uri()}?mode=ro", uri=True)
    connection.row_factory = sqlite3.Row
    try:
        return [dict(r) for r in connection.execute(sql, params)]
    finally:
        connection.close()


def find_order(order_id):
    found = rows("SELECT * FROM predictions WHERE order_id = ?", (order_id.strip().lower(),))
    if not found:
        raise ValueError("Order not found. Only delivered orders from July and August 2018 are "
                         "available. Use find_risky_orders to get some order ids.")
    return found[0]


@functools.cache
def load_model():
    import lightgbm  # slow to import, so only when it is needed
    folder = config.ROOT / "models"
    settings = json.loads((folder / "settings.json").read_text(encoding="utf-8"))
    return lightgbm.Booster(model_str=(folder / "days.txt").read_text(encoding="utf-8")), settings["features"]


def overview(order):
    return {"order_id": order["order_id"], "purchased": order["purchased"],
            "route": f"{order['seller_state']} to {order['customer_state']}",
            "predicted_days": round(order["predicted_days"], 1),
            "likely_range_days": [round(order["low_days"], 1), round(order["high_days"], 1)],
            "promised_days": round(order["promised_days"], 1)}


@mcp.tool(annotations=READ)
@friendly
def predict_delivery(order_id: str) -> dict[str, Any]:
    """Predict how many days an order takes to arrive, with a likely range.
    Also returns what really happened, which the model did not know."""
    order = find_order(order_id)
    return {**overview(order), "really_took_days": round(order["actual_days"], 1),
            "was_late": bool(order["late"])}


@mcp.tool(annotations=READ)
@friendly
def explain_prediction(order_id: str) -> dict[str, Any]:
    """Show the 5 things that changed an order's predicted delivery time the most."""
    order = find_order(order_id)
    model, features = load_model()
    values = [[math.nan if order[f] is None else order[f] for f in features]]
    *effects, start = model.predict(values, pred_contrib=True)[0]
    # the model works with log(days + 1), so each effect multiplies the time
    biggest = sorted(zip(features, effects), key=lambda pair: -abs(pair[1]))[:5]
    return {**overview(order), "typical_prediction_days": round(math.expm1(start), 1),
            "reasons": [{"what": LABELS[f],
                         "value": None if order[f] is None else round(order[f], 1),
                         "effect": f"about {abs(math.expm1(e)) * 100:.0f}% {'longer' if e > 0 else 'shorter'}"}
                        for f, e in biggest],
            "note": "These are patterns the model learned, not proven causes."}


@mcp.tool(annotations=READ)
@friendly
def find_risky_orders(limit: int = 10, month: str = "") -> dict[str, Any]:
    """List the orders most at risk of arriving late, riskiest first. Month: 2018-07, 2018-08 or empty."""
    if month not in ("", "2018-07", "2018-08"):
        raise ValueError("month must be 2018-07, 2018-08 or empty")
    found = rows("SELECT * FROM predictions WHERE purchased LIKE ? ORDER BY spare_days, order_id LIMIT ?",
                 (month + "%", max(1, min(limit, 50))))
    riskiest = rows("SELECT AVG(late) * 100 AS percent FROM (SELECT late FROM predictions ORDER BY "
                    "spare_days, order_id LIMIT (SELECT MAX(COUNT(*) / 10, 1) FROM predictions))")
    overall = rows("SELECT AVG(late) * 100 AS percent FROM predictions")
    return {"rule": "fewest spare days between the usual time for the route and the promised date",
            "how_reliable": f"{riskiest[0]['percent']:.0f}% of the riskiest tenth of orders were late, "
                            f"against {overall[0]['percent']:.0f}% of all orders. Most risky orders still "
                            "arrive on time, so this is a list to check, not a prediction for each order.",
            "orders": [{**overview(o), "usual_route_days": round(o["route_days"], 1),
                        "spare_days": round(o["spare_days"], 1), "was_late": bool(o["late"])}
                       for o in found]}


@mcp.tool(annotations=READ)
@friendly
def model_performance() -> dict[str, Any]:
    """How accurate the delivery model is on orders it was not trained on, compared with simpler methods."""
    results = json.loads((config.ROOT / "results" / "model.json").read_text(encoding="utf-8"))
    test = results["test"]
    return {
        "tested_on": f"{test['orders']} orders from July and August 2018",
        "average_miss_days": {name: test[name]["mae_days"]
                              for name in ("route_baseline", "linear_regression", "lightgbm")},
        "error_cut_percent_vs_route_baseline": test["error_cut_percent"],
        "range_holds_percent": test["range_holds_percent"],
        "late_orders_found_in_riskiest_10_percent": {
            "simple_rule_used_here": test["late_rule"]["late_orders_found_in_riskiest_10_percent"],
            "ml_model_not_used": test["late_model"]["late_orders_found_in_riskiest_10_percent"]},
        "most_used_features": [LABELS[f] for f in results["top_features"][:5]]}


if __name__ == "__main__":
    mcp.run()
